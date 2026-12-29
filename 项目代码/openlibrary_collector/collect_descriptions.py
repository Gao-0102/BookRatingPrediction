# -*- coding: utf-8 -*-
"""Description 补采程序（仅标准库，无第三方依赖）
- 数据源: output/openlibrary_books.jsonl 的 work_key
- 接口: https://openlibrary.org/works/{work_id}.json
- 串行、1.1 秒/请求、HTTP 429 按 Retry-After 等待
- 断点续采: 已成功(ok)或确认无简介(no_description)的记录不重试；http_error 可重跑重试
- 输出全部写入 expanded_dataset/，不触碰原有文件
"""
import json, os, time, urllib.request, urllib.error, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.join(BASE, "expanded_dataset")
SRC = os.path.join(BASE, "output", "openlibrary_books.jsonl")
RAW_OUT = os.path.join(EXP, "raw", "description_raw.jsonl")
DESC_OUT = os.path.join(EXP, "processed", "descriptions.jsonl")
LOG = os.path.join(EXP, "logs", "collection.log")
ERR = os.path.join(EXP, "logs", "errors.jsonl")
for p in (os.path.dirname(RAW_OUT), os.path.dirname(DESC_OUT), os.path.dirname(LOG)):
    os.makedirs(p, exist_ok=True)

PROXY = os.environ.get("OL_PROXY", "http://127.0.0.1:7897")
UA = os.environ.get("OL_UA", "BigDataPracticum-Education/1.0 (serial low-rate fetching for coursework)")
SLEEP = 1.1

def log(msg):
    line = f"[{datetime.datetime.now().isoformat(timespec='seconds')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def extract_description(work_json):
    d = work_json.get("description")
    if d is None:
        return None
    if isinstance(d, dict):
        return (d.get("value") or "").strip() or None
    if isinstance(d, list):
        parts = []
        for item in d:
            if isinstance(item, dict):
                parts.append(item.get("value") or "")
            elif isinstance(item, str):
                parts.append(item)
        text = " ".join(p for p in parts if p).strip()
        return text or None
    if isinstance(d, str):
        return d.strip() or None
    return None

def load_done():
    done = {}
    if os.path.exists(DESC_OUT):
        with open(DESC_OUT, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                    done[r["work_key"]] = r["fetch_status"]
                except Exception:
                    continue
    return done

def fetch(url):
    handler = urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
    opener = urllib.request.build_opener(handler)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with opener.open(req, timeout=30) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")

def main():
    records = []
    with open(SRC, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    done = load_done()
    log(f"source_records={len(records)} done={len(done)} (ok/no_description skip, http_error retry)")
    ok = no_desc = err_cnt = skipped = 0
    for idx, r in enumerate(records, 1):
        wk = r.get("work_key")
        if not wk or not wk.startswith("/works/"):
            continue
        prev = done.get(wk)
        if prev in ("ok", "no_description"):
            skipped += 1
            continue
        url = f"https://openlibrary.org{wk}.json"
        status = None
        raw_body = None
        for attempt in (1, 2, 3):
            try:
                status, raw_body = fetch(url)
                break
            except urllib.error.HTTPError as e:
                status = e.code
                if status == 429:
                    wait = int(e.headers.get("Retry-After", "30") or 30)
                    log(f"429 rate-limited at {idx}, waiting {wait}s (Retry-After)")
                    time.sleep(wait)
                    continue
                if status in (500, 502, 503, 504) and attempt < 3:
                    time.sleep(3 * attempt)
                    continue
                break
            except Exception as e:
                if attempt < 3:
                    time.sleep(3 * attempt)
                    continue
                status = f"exception:{type(e).__name__}"
                break
        now = datetime.datetime.now().isoformat(timespec="seconds")
        if status == 200 and raw_body:
            try:
                work_json = json.loads(raw_body)
            except Exception:
                work_json = None
            desc = extract_description(work_json) if work_json else None
            rec = {
                "isbn": r.get("isbn"), "work_key": wk, "fetch_status": "ok" if desc else "no_description",
                "http_code": 200, "source_url": url, "collected_at": now,
                "description": desc,
                "work_title": work_json.get("title") if work_json else None,
                "work_subjects": (work_json.get("subjects") or [])[:20] if work_json else None,
            }
            with open(DESC_OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            with open(RAW_OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps({"work_key": wk, "isbn": r.get("isbn"), "http_code": 200,
                                    "fetched_at": now, "response": work_json}, ensure_ascii=False) + "\n")
            if desc:
                ok += 1
            else:
                no_desc += 1
            done[wk] = rec["fetch_status"]
        else:
            rec = {"work_key": wk, "isbn": r.get("isbn"), "fetch_status": "http_error",
                   "http_code": status, "source_url": url, "collected_at": now}
            with open(DESC_OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            with open(ERR, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            err_cnt += 1
            done[wk] = "http_error"
        if idx % 50 == 0:
            log(f"progress {idx}/{len(records)} ok={ok} no_desc={no_desc} err={err_cnt} skipped={skipped}")
        time.sleep(SLEEP)
    log(f"FINISHED ok={ok} no_desc={no_desc} err={err_cnt} skipped={skipped}")

if __name__ == "__main__":
    main()
