# -*- coding: utf-8 -*-
"""
Open Library 图书目录采集程序（09 号选题：开放图书目录采集与图书评分预测系统）

依据《第一阶段项目任务书》3.2 采集规格：
  - 接口: https://openlibrary.org/search.json （公开 API，无需密钥）
  - 去重键: ISBN（规范化后唯一主键）
  - 限速: 默认 1 秒/请求；429/5xx 指数退避重试
  - 日志: 全程 JSONL 事件日志 + 采集摘要
  - 预跑/正式分离: --sample 写入 output_sample/，正式运行写入 output/
  - 合规: 请求头声明教育用途 User-Agent；仅采集公开元数据；原始响应留样

用法:
  python collect.py --sample            # 预跑（小样本，不计入正式数量）
  python collect.py                     # 正式采集，目标默认 1200 条（去重后须 >= 1000）
  python collect.py --target 1500 --sleep 1.5
"""
import argparse
import csv
import json
import ssl
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
import requests.adapters
import urllib3.util.ssl_

API_URL = "https://openlibrary.org/search.json"


class TLS12Adapter(requests.adapters.HTTPAdapter):
    """强制 TLS 1.2 的传输适配器。

    本机代理软件会中断 TLS 1.3 握手（SSLError: UNEXPECTED_EOF），
    强制降级到 TLS 1.2 后连接正常。Open Library 完整支持 TLS 1.2。
    """

    def init_poolmanager(self, *args, **kwargs):
        ctx = urllib3.util.ssl_.create_urllib3_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)
# 兼顾题材多样性的默认查询词（每个查询翻页采集，直至达成目标总量）
DEFAULT_QUERIES = [
    "science fiction", "fantasy", "history", "mystery", "romance",
    "children", "philosophy", "computer science", "poetry", "economics",
    "psychology", "biography",
]
# 只要采集口径需要的字段，减小响应体
FIELDS = (
    "key,title,author_name,first_publish_year,publisher,subject,"
    "language,isbn,number_of_pages_median,ratings_count,average_rating"
)
UA = "bdprac-20261206-collector/1.0 (educational practicum project; Open Library data)"

MAX_PAGE_PER_QUERY = 12      # 单查询最多翻页数（安全上限，100 条/页 -> 单查询最多约 1200 条）
MAX_RETRY = 4                # 单请求最大重试次数
RAW_KEEP_PER_QUERY = 1       # 每个查询保留的原始响应样本数（第 1 页）


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_isbn(isbn_list):
    """从 ISBN 数组中选取规范化主键：优先 13 位（978/979 开头），否则取 10 位。"""
    if not isbn_list:
        return None, []
    cleaned = [str(x).replace("-", "").strip() for x in isbn_list if str(x).strip()]
    isbn13 = [x for x in cleaned if len(x) == 13 and x.isdigit()]
    isbn10 = [x for x in cleaned if len(x) == 10 and x.isdigit()]
    if isbn13:
        return isbn13[0], cleaned
    if isbn10:
        return isbn10[0], cleaned
    return None, cleaned


def normalize_doc(doc):
    """把 API 文档转成统一结构；无 ISBN 的记录返回 None（由调用方计数跳过）。"""
    isbn_primary, isbn_all = normalize_isbn(doc.get("isbn"))
    if not isbn_primary:
        return None
    return {
        "isbn": isbn_primary,
        "work_key": doc.get("key", ""),                      # Open Library 作品 ID（辅助键）
        "title": (doc.get("title") or "").strip(),
        "authors": "; ".join(doc.get("author_name") or []),
        "first_publish_year": doc.get("first_publish_year"),
        "publishers": "; ".join((doc.get("publisher") or [])[:3]),
        "subjects": "; ".join((doc.get("subject") or [])[:5]),
        "languages": "; ".join(doc.get("language") or []),
        "pages_median": doc.get("number_of_pages_median"),
        "ratings_count": doc.get("ratings_count"),           # Open Library 平台评分人数
        "average_rating": doc.get("average_rating"),         # Open Library 平台均分（画像补充特征）
        "isbn_all": "; ".join(isbn_all[:5]),
        "source_url": API_URL,
        "license_note": "Open Library metadata (Open License, CC0-like); fetched for education",
        "collected_at": now_iso(),
    }


class Collector:
    def __init__(self, out_dir: Path, target: int, limit: int, sleep: float,
                 proxy: str | None = None, per_query_target: int | None = None):
        self.out_dir = out_dir
        self.target = target
        self.limit = limit
        self.sleep = sleep
        self.proxy = proxy
        self.raw_dir = out_dir / "raw"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.records: dict[str, dict] = {}      # isbn -> record（内存去重，正式结果）
        self._query_counts: dict[str, int] = {} # 每题材已收条数（配额控制）
        self.per_query_target = per_query_target
        self.log_path = out_dir / "collect_log.jsonl"
        self.stats = {
            "run_id": uuid.uuid4().hex[:12],
            "mode": "sample" if "output_sample" in str(out_dir) else "formal",
            "started_at": now_iso(),
            "requests_ok": 0, "requests_fail": 0,
            "docs_seen": 0, "docs_no_isbn": 0, "docs_dup": 0,
            "queries_used": [],
        }
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept": "application/json"})
        self.session.mount("https://", TLS12Adapter())
        self.session.trust_env = False          # 忽略环境变量代理，只用显式 --proxy
        if proxy:
            self.session.proxies = {"http": proxy, "https": proxy}

    def log(self, event: str, **kw):
        entry = {"ts": now_iso(), "run_id": self.stats["run_id"], "event": event, **kw}
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(f"[{entry['ts']}] {event} " + " ".join(f"{k}={v}" for k, v in kw.items()))

    def fetch_page(self, query: str, page: int) -> dict | None:
        """请求一页；429/5xx/网络错误按指数退避重试；最终失败返回 None。"""
        params = {"q": query, "page": page, "limit": self.limit, "fields": FIELDS}
        for attempt in range(1, MAX_RETRY + 1):
            try:
                t0 = time.monotonic()
                resp = self.session.get(API_URL, params=params, timeout=30)
                elapsed = int((time.monotonic() - t0) * 1000)
                if resp.status_code == 429 or resp.status_code >= 500:
                    wait = self.sleep * (2 ** attempt)
                    self.log("http_retryable", query=query, page=page,
                             status=resp.status_code, attempt=attempt, wait_s=round(wait, 1))
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                self.stats["requests_ok"] += 1
                self.log("http_ok", query=query, page=page, status=resp.status_code,
                         elapsed_ms=elapsed, bytes=len(resp.content))
                return resp.json()
            except (requests.RequestException, ValueError) as e:
                wait = self.sleep * (2 ** attempt)
                self.stats["requests_fail"] += 1
                self.log("http_error", query=query, page=page, attempt=attempt,
                         error=str(e)[:120], wait_s=round(wait, 1))
                time.sleep(wait)
        return None

    def run(self, queries: list[str]) -> bool:
        self.log("run_start", mode=self.stats["mode"], target=self.target,
                 limit=self.limit, sleep_s=self.sleep, queries=len(queries),
                 per_query_target=self.per_query_target or "until-overall-target",
                 proxy=self.proxy or "direct")
        for query in queries:
            if len(self.records) >= self.target:
                break
            self.stats["queries_used"].append(query)
            kept_raw = 0
            for page in range(1, MAX_PAGE_PER_QUERY + 1):
                if len(self.records) >= self.target:
                    break
                if self.per_query_target and \
                        self._query_counts.get(query, 0) >= self.per_query_target:
                    break                                   # 本题材配额已满，轮到下一个题材
                data = self.fetch_page(query, page)
                if data is None:
                    self.log("query_giveup", query=query, page=page)
                    break
                docs = data.get("docs") or []
                if kept_raw < RAW_KEEP_PER_QUERY:
                    raw_file = self.raw_dir / f"raw_{query.replace(' ', '_')}_p{page}.json"
                    raw_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    kept_raw += 1
                for doc in docs:
                    self.stats["docs_seen"] += 1
                    rec = normalize_doc(doc)
                    if rec is None:
                        self.stats["docs_no_isbn"] += 1
                        continue
                    if rec["isbn"] in self.records:
                        self.stats["docs_dup"] += 1
                        continue
                    self.records[rec["isbn"]] = rec
                    self._query_counts[query] = self._query_counts.get(query, 0) + 1
                self.log("page_done", query=query, page=page, got=len(docs),
                         unique_total=len(self.records))
                if len(docs) < self.limit:      # 本查询已翻到底
                    break
                time.sleep(self.sleep)          # 限速：请求间隔
        return self.finish(queries)

    def finish(self, queries: list[str]) -> bool:
        records = sorted(self.records.values(), key=lambda r: r["isbn"])
        ok = len(records) >= self.target and len(records) >= 1000
        # 结构化结果：JSONL（主） + CSV（供 Spark/Excel）
        jsonl_path = self.out_dir / "openlibrary_books.jsonl"
        with jsonl_path.open("w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        csv_path = self.out_dir / "openlibrary_books.csv"
        if records:
            with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(records[0].keys()))
                writer.writeheader()
                writer.writerows(records)
        # 采集摘要（正式采集的验收依据）
        self.stats["finished_at"] = now_iso()
        self.stats["unique_records"] = len(records)
        self.stats["target"] = self.target
        self.stats["meets_requirement"] = bool(ok)
        summary_path = self.out_dir / "collect_summary.json"
        summary_path.write_text(json.dumps(
            {**self.stats, "queries_planned": queries}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        self.log("run_end", unique=len(records), target=self.target,
                 meets_1000=ok, docs_seen=self.stats["docs_seen"],
                 no_isbn=self.stats["docs_no_isbn"], dup=self.stats["docs_dup"],
                 req_ok=self.stats["requests_ok"], req_fail=self.stats["requests_fail"])
        return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="Open Library book metadata collector")
    ap.add_argument("--target", type=int, default=1200, help="目标去重后记录数（默认 1200）")
    ap.add_argument("--limit", type=int, default=100, help="每页条数（默认 100）")
    ap.add_argument("--sleep", type=float, default=1.0, help="请求间隔秒数（默认 1.0）")
    ap.add_argument("--sample", action="store_true", help="预跑模式：输出到 output_sample/，不计入正式数量")
    ap.add_argument("--proxy", default=None,
                    help="HTTP 代理地址（如 http://127.0.0.1:7897）；不指定则直连")
    ap.add_argument("--per-query", type=int, default=None,
                    help="单题材采集配额（如 200），用于均衡各题材样本量")
    ap.add_argument("--queries", nargs="*", default=DEFAULT_QUERIES, help="覆盖默认查询词")
    args = ap.parse_args()

    base = Path(__file__).resolve().parent
    out_dir = base / ("output_sample" if args.sample else "output")
    collector = Collector(out_dir, args.target, args.limit, args.sleep,
                          proxy=args.proxy, per_query_target=args.per_query)
    try:
        ok = collector.run(args.queries)
    except Exception as e:                      # 兜底：任何异常都先落盘已完成的结果与日志
        collector.log("fatal", error=str(e)[:200])
        collector.records = collector.records   # 保留已有记录
        collector.finish(args.queries)
        raise
    print(f"\nRESULT: {'PASS' if ok else 'FAIL'} — 去重后 {len(collector.records)} 条 "
          f"(要求 >= 1000)，输出目录: {out_dir}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
