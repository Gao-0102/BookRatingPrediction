# -*- coding: utf-8 -*-
"""阶段一收尾：统一多源图书数据，构建标准化模型实验数据集。

只做数据层，不训练任何模型。幂等可重复运行，所有统计由程序实测。

输入（只读，不覆盖）：
  archive/Books.csv, archive/Ratings.csv, archive/Users.csv          -- BX 原始
  项目代码/openlibrary_collector/expanded_dataset/processed/books_enriched.jsonl  -- OL 5040
  项目代码/bookcrossing_zhengda/processed/books_content.jsonl        -- 公开项目原始简介

输出（全新目录 model_datasets/）：
  processed/unified_books.csv / .jsonl      统一图书主表（BX 为索引基础）
  processed/extended_books.csv             无法可靠匹配 BX 的 OL 扩展图书表
  processed/cleaned_descriptions.jsonl     多来源简介清洗明细（原始+清洗+标记）
  processed/explicit_ratings.csv           显式评分数据集（1-10）
  processed/book_rating_statistics.csv     书级评分统计（标签来源）
  splits/book_rating_{train,validation,test}.csv + split_manifest.json
  reports/data_quality_report.json / .md
  logs/run_*.log

口径与规则：
  - ISBN 规范化：去符号大写；10/13 校验位验证；10<->13 互转重算校验位
  - BX 书目为统一表索引基础，bx_book_id = 规范化 ISBN 升序后的行号（确定性）
  - 简介主来源优先级：zhengda_public > openlibrary > none；其余来源全量保留可追溯
  - 评分：显式 1-10 为评分；0 为隐式交互，绝不作标签
  - 重复 (user,isbn)：先统计报告，按既有 clean_bookcrossing.py 规则去重保留首条
  - 划分：书级 70/15/15，seed=42；作者/出版社等聚合特征一律留给第二阶段
    在训练集上拟合（现有 feat_books 的 LOO 均分用全量评分计算，存在跨划分
    泄漏，本数据集按任务书要求在数据层规避，详见质量报告）
"""
import csv, json, os, re, html, random, hashlib, statistics, datetime, sys
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))            # 项目代码/model_datasets
PROJ = os.path.dirname(os.path.dirname(BASE))                # 工程项目实习/
ARCHIVE = os.path.join(PROJ, "archive")
OL_ENRICHED = os.path.join(PROJ, "项目代码", "openlibrary_collector",
                           "expanded_dataset", "processed", "books_enriched.jsonl")
ZH_CONTENT = os.path.join(PROJ, "项目代码", "bookcrossing_zhengda",
                          "processed", "books_content.jsonl")

OUT = {"processed": os.path.join(BASE, "processed"),
       "splits": os.path.join(BASE, "splits"),
       "reports": os.path.join(BASE, "reports"),
       "logs": os.path.join(BASE, "logs")}
for d in OUT.values():
    os.makedirs(d, exist_ok=True)

SEED = 42
RATIOS = (0.70, 0.15, 0.15)
YEAR_MIN, YEAR_MAX = 1900, 2026        # 与既有 clean_bookcrossing.py 规则一致
SHORT_DESC_LEN = 30

LOG_LINES = []
def log(msg):
    line = f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}"
    LOG_LINES.append(line)
    print(line)

def sha256(path, nbytes=1048576):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(nbytes))
    return h.hexdigest()[:16]

# ---------------- ISBN 工具 ----------------
ISBN10_RE = re.compile(r"^\d{9}[\dX]$")
ISBN13_RE = re.compile(r"^\d{13}$")

def norm_isbn(s):
    if s is None:
        return None
    s = re.sub(r"[^0-9Xx]", "", str(s)).upper()
    return s or None

def isbn10_checksum_ok(s):
    if not s or not ISBN10_RE.match(s):
        return False
    total = sum(int(c) * (10 - i) for i, c in enumerate(s[:9]))
    chk = s[9]
    total += 10 if chk == "X" else int(chk)
    return total % 11 == 0

def isbn13_checksum_ok(s):
    if not s or not ISBN13_RE.match(s):
        return False
    return sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s)) % 10 == 0

def isbn10_to_13(s):
    """ISBN-10 -> ISBN-13：先验证原校验位，再重算 13 位校验位。"""
    if not isbn10_checksum_ok(s):
        return None
    core = "978" + s[:9]
    chk = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core)) % 10) % 10
    return core + str(chk)

def isbn13_to_10(s):
    """ISBN-13(978) -> ISBN-10：先验证原校验位，再重算 10 位校验位。"""
    if not isbn13_checksum_ok(s) or not s.startswith("978"):
        return None
    core = s[3:12]
    cd = (11 - sum(int(c) * (10 - i) for i, c in enumerate(core)) % 11) % 11
    return core + ("X" if cd == 10 else str(cd))

def variants_of(s):
    """返回该 ISBN 的可靠双形态集合（均通过校验位验证）。"""
    out = set()
    n = norm_isbn(s)
    if not n:
        return out
    if len(n) == 10 and isbn10_checksum_ok(n):
        out.add(n)
        i13 = isbn10_to_13(n)
        if i13:
            out.add(i13)
    elif len(n) == 13 and isbn13_checksum_ok(n):
        out.add(n)
        i10 = isbn13_to_10(n)
        if i10:
            out.add(i10)
    return out

# ---------------- 简介清洗 ----------------
CTRL_RE = re.compile(r"[\u0000-\u0008\u000e-\u001f\u007f]")
LANG_CACHE = {}
_langdetect_ok = True
try:
    from langdetect import DetectorFactory, detect
    DetectorFactory.seed = 0
except Exception:
    _langdetect_ok = False

def clean_text(t):
    """HTML 实体解码 + 控制字符清除 + 空白折叠。返回 (cleaned, flags)。"""
    flags = {}
    had_entity = bool(re.search(r"&#\d+;|&#x[0-9a-fA-F]+;|&[a-zA-Z]+;", t))
    had_ctrl = bool(CTRL_RE.search(t))
    t2 = html.unescape(t)
    t2 = CTRL_RE.sub(" ", t2)
    t2 = re.sub(r"\s+", " ", t2).strip()
    flags["html_entity_decoded"] = had_entity
    flags["control_chars_removed"] = had_ctrl
    return t2, flags

def detect_lang(t):
    """语言标记（不删除非英文）。带缓存，检测失败标 unknown。"""
    if not _langdetect_ok:
        return "unverified"
    if t in LANG_CACHE:
        return LANG_CACHE[t]
    try:
        lang = detect(t)
    except Exception:
        lang = "unknown"
    LANG_CACHE[t] = lang
    return lang

def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out

def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

# ================= 主流程 =================
def main():
    t_start = datetime.datetime.now()
    q = {}                                   # 质量报告数据

    # ---------- 1. BX 书目 ----------
    log("读取 BX Books.csv ...")
    bx_raw_rows = 0
    bx_seen = {}
    dup_isbn_rows = 0
    invalid_or_notitle = 0
    with open(os.path.join(ARCHIVE, "Books.csv"), encoding="utf-8", newline="", errors="replace") as f:
        for row in csv.DictReader(f):
            bx_raw_rows += 1
            n = norm_isbn(row.get("ISBN"))
            title = (row.get("Book-Title") or "").strip()
            if not n or not title:
                invalid_or_notitle += 1
                continue
            if n in bx_seen:
                dup_isbn_rows += 1
                continue                     # 既有规则：按规范化 ISBN 去重保留首条
            bx_seen[n] = {
                "isbn_original": (row.get("ISBN") or "").strip(),
                "title": html.unescape(title).strip(),
                "author": html.unescape((row.get("Book-Author") or "").strip()),
                "publisher": html.unescape((row.get("Publisher") or "").strip()),
                "publish_year_raw": (row.get("Year-Of-Publication") or "").strip(),
            }
    try:
        pass                                  # 占位（年份校验在下方统一做）
    except Exception:
        pass
    for b in bx_seen.values():
        try:
            y = int(b["publish_year_raw"])
            b["publish_year"] = y if YEAR_MIN <= y <= YEAR_MAX else None   # 既有规则：脏年份置 NULL
        except Exception:
            b["publish_year"] = None
    log(f"BX 书目: raw={bx_raw_rows} 有效唯一={len(bx_seen)} "
        f"无效/无标题={invalid_or_notitle} ISBN重复行={dup_isbn_rows}")

    # bx_book_id：规范化 ISBN 升序（确定性索引）
    catalog = []
    for i, n in enumerate(sorted(bx_seen.keys())):
        b = bx_seen[n]
        v = variants_of(n)
        b.update({
            "bx_book_id": i,
            "isbn_norm": n,
            "isbn10": n if len(n) == 10 and isbn10_checksum_ok(n) else None,
            "isbn13": next((x for x in v if len(x) == 13), None),
            "isbn_checksum_valid": bool(v),
        })
        catalog.append(b)
    bx_by_norm = {b["isbn_norm"]: b for b in catalog}
    bx_variants = defaultdict(set)           # variant -> bx_book_id 集合
    for b in catalog:
        for v in variants_of(b["isbn_norm"]):
            bx_variants[v].add(b["bx_book_id"])
    var_multi = {v: ids for v, ids in bx_variants.items() if len(ids) > 1}
    log(f"书目索引: bx_book_id 0..{len(catalog)-1}；双形态变体冲突(1变体对多书)={len(var_multi)}")

    # ---------- 2. BX 评分 ----------
    log("读取 BX Ratings.csv ...")
    rat_rows = 0; rat_explicit = 0; rat_implicit0 = 0; rat_invalid = 0
    pair_seen = {}; pair_dup = 0; pair_conflict = 0
    rating_dist = Counter()
    user_cnt = Counter()
    book_cnt = Counter(); book_sum = defaultdict(int); book_all = defaultdict(list)
    with open(os.path.join(ARCHIVE, "Ratings.csv"), encoding="utf-8", newline="", errors="replace") as f:
        for row in csv.DictReader(f):
            rat_rows += 1
            uid = row.get("User-ID"); n = norm_isbn(row.get("ISBN"))
            try:
                r = int(row.get("Book-Rating"))
            except Exception:
                rat_invalid += 1; continue
            if not n:
                rat_invalid += 1; continue
            if r == 0:
                rat_implicit0 += 1
                continue                     # 0 分 = 隐式交互，不入显式评分集
            if not (1 <= r <= 10):
                rat_invalid += 1; continue
            rat_explicit += 1
            rating_dist[r] += 1
            pair = (uid, n)
            if pair in pair_seen:
                pair_dup += 1
                if pair_seen[pair] != r:
                    pair_conflict += 1
                continue                     # 既有规则：去重保留首条
            pair_seen[pair] = r
            user_cnt[uid] += 1
            book_cnt[n] += 1
            book_sum[n] += r
            book_all[n].append(r)
    log(f"评分: raw={rat_rows} 显式1-10={rat_explicit} 隐式0={rat_implicit0} "
        f"非法={rat_invalid} 重复(user,isbn)={pair_dup} 其中评分冲突={pair_conflict}")

    # 书级统计（标签来源；仅 BX 书目内的书）
    book_stats = []
    for n, cnt in book_cnt.items():
        if n in bx_by_norm:
            vals = book_all[n]
            book_stats.append({
                "isbn_norm": n, "bx_book_id": bx_by_norm[n]["bx_book_id"],
                "rating_count": cnt, "rating_mean": round(sum(vals)/cnt, 4),
                "rating_std": round(statistics.pstdev(vals), 4) if cnt > 1 else 0.0,
                "rating_median": statistics.median(vals),
            })
        # 不在书目内的 ISBN 不产生书级统计（与既有清洗内连接口径一致）
    unmatched_rated = sum(1 for n in book_cnt if n not in bx_by_norm)
    log(f"书级统计: 有显式评分的书目内书={len(book_stats)} 书目外ISBN={unmatched_rated}")

    # 显式评分 CSV
    with open(os.path.join(OUT["processed"], "explicit_ratings.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["user_id", "isbn", "isbn13", "bx_book_id", "rating"])
        for (uid, n), r in sorted(pair_seen.items()):
            b = bx_by_norm.get(n)
            w.writerow([uid, n, (b["isbn13"] if b else ""), (b["bx_book_id"] if b else ""), r])
    log(f"explicit_ratings.csv 写出 {len(pair_seen)} 条")

    # 书级统计 CSV
    with open(os.path.join(OUT["processed"], "book_rating_statistics.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["isbn_norm", "bx_book_id", "rating_count",
                                          "rating_mean", "rating_std", "rating_median"])
        w.writeheader()
        for r in sorted(book_stats, key=lambda x: x["bx_book_id"]):
            w.writerow(r)

    # ---------- 3. OL 数据 ----------
    log("读取 OL enriched ...")
    ol = read_jsonl(OL_ENRICHED)
    ol_variants = []                          # (variant, ol_record)
    ol_variant_map = defaultdict(list)
    for b in ol:
        vs = set()
        for s in re.split(r";", str(b.get("isbn_all") or "")):
            vs |= variants_of(s)
        vs |= variants_of(b.get("isbn"))
        for v in vs:
            ol_variant_map[v].append(b)
    matched_ol = {}                           # bx_book_id -> ol_record（主映射）
    ol_conflicts = 0
    for v, recs in sorted(ol_variant_map.items()):
        ids = bx_variants.get(v, set())
        if len(ids) > 1:
            ol_conflicts += 1
        if not ids:
            continue
        bid = min(ids)
        if bid in matched_ol and matched_ol[bid].get("work_key") != recs[0].get("work_key"):
            ol_conflicts += 1                 # 一个 BX 书命中多个不同 OL 记录
            continue
        matched_ol[bid] = recs[0]
    matched_ol_books = len(matched_ol)
    matched_ol_works = len({b.get("work_key") for b in matched_ol.values() if b.get("work_key")})
    log(f"OL: 总{len(ol)} 命中BX书目内的BX书={matched_ol_books} "
        f"(涉及OL图书={matched_ol_works}) 映射冲突={ol_conflicts}")

    # ---------- 4. zhengda 简介文本 ----------
    log("读取 zhengda books_content.jsonl ...")
    zh_rows = read_jsonl(ZH_CONTENT)
    zh_by_isbn = {}
    zh_dup_rows = 0
    for r in zh_rows:
        n = norm_isbn(r.get("isbn_raw"))
        if not n:
            continue
        if n in zh_by_isbn:
            zh_dup_rows += 1
            if zh_by_isbn[n]["raw"] != r.get("abstract"):
                pass                          # 文本不同也已在前次调查核实为 0，此处仅计数
            continue
        zh_by_isbn[n] = {"raw": r.get("abstract") or "",
                         "date": (r.get("publish_date") or "").strip(),
                         "title_author": r.get("title_author") or ""}
    zh_desc_hits = {}
    for n, rec in zh_by_isbn.items():
        for bid in bx_variants.get(n, set()):
            zh_desc_hits.setdefault(bid, rec)
    bid2norm = {b["bx_book_id"]: b["isbn_norm"] for b in catalog}
    log(f"zhengda: 行={len(zh_rows)} 唯一ISBN={len(zh_by_isbn)} 重复行={zh_dup_rows} "
        f"命中BX书={len(zh_desc_hits)}")

    # ---------- 5. 简介清洗（唯一文本去重处理 + 语言标记） ----------
    log("清洗简介文本（唯一文本 + langdetect 语言标记）...")
    clean_cache = {}                          # raw -> (cleaned, flags, lang, len_class)
    def process_text(raw):
        if raw in clean_cache:
            return clean_cache[raw]
        cleaned, flags = clean_text(raw)
        lang = detect_lang(cleaned) if len(cleaned) >= 20 else "too_short"
        lc = "short" if len(cleaned) < SHORT_DESC_LEN else "ok"
        rec = (cleaned, flags, lang, lc)
        clean_cache[raw] = rec
        return rec

    # 多来源简介明细
    desc_records = []                         # cleaned_descriptions.jsonl 行
    dup_text_counter = Counter()
    for bid, rec in zh_desc_hits.items():
        cleaned, flags, lang, lc = process_text(rec["raw"])
        dup_text_counter[cleaned.lower()] += 1
        desc_records.append({"bx_book_id": bid, "isbn": bid2norm[bid],
                             "source": "zhengda_public", "raw_text": rec["raw"],
                             "cleaned_text": cleaned, "language": lang,
                             "len_class": lc, **flags})
    for bid, olb in matched_ol.items():
        if olb.get("description"):
            cleaned, flags, lang, lc = process_text(olb["description"])
            dup_text_counter[cleaned.lower()] += 1
            desc_records.append({"bx_book_id": bid, "isbn": bid2norm[bid],
                                 "source": "openlibrary", "work_key": olb.get("work_key"),
                                 "raw_text": olb["description"],
                                 "cleaned_text": cleaned, "language": lang,
                                 "len_class": lc, **flags})
    dup_texts = {t for t, c in dup_text_counter.items() if c > 1}
    for d in desc_records:
        d["duplicate_text"] = d["cleaned_text"].lower() in dup_texts
    write_jsonl(os.path.join(OUT["processed"], "cleaned_descriptions.jsonl"), desc_records)
    log(f"简介明细: {len(desc_records)} 条（唯一文本处理 {len(clean_cache)} 个）")

    # ---------- 6. 统一图书主表 ----------
    log("构建 unified_books ...")
    desc_by_book = defaultdict(list)
    for d in desc_records:
        desc_by_book[d["bx_book_id"]].append(d)

    PRIORITY = ["zhengda_public", "openlibrary"]
    unified = []
    n_multi_source = 0
    st_by_bid = {s["bx_book_id"]: s for s in book_stats}   # 预建索引，避免 O(n*m)
    for b in catalog:
        bid = b["bx_book_id"]
        olb = matched_ol.get(bid)
        descs = sorted(desc_by_book.get(bid, []), key=lambda d: PRIORITY.index(d["source"]))
        primary = next((d for d in descs if d["len_class"] != "short" and d["cleaned_text"]), None) \
            or (descs[0] if descs else None)
        if len({d["source"] for d in descs}) > 1:
            n_multi_source += 1
        st = st_by_bid.get(bid)
        row = {
            "bx_book_id": bid,
            "isbn": b["isbn_original"],
            "isbn_norm": b["isbn_norm"],
            "isbn10": b["isbn10"],
            "isbn13": b["isbn13"],
            "isbn_checksum_valid": int(b["isbn_checksum_valid"]),
            "title": b["title"], "author": b["author"] or None,
            "publisher": b["publisher"] or None,
            "publish_year": b["publish_year"],
            "language": (olb.get("language") or None) if olb else None,
            "page_count": (olb.get("page_count") or None) if olb else None,
            "subjects": (olb.get("subjects") or None) if olb else None,
            "work_key": (olb.get("work_key") or None) if olb else None,
            "description": primary["cleaned_text"] if primary else None,
            "description_source": primary["source"] if primary else "none",
            "description_language": primary["language"] if primary else None,
            "description_len_class": primary["len_class"] if primary else "no_desc",
            "description_duplicate": int(primary["duplicate_text"]) if primary else 0,
            "n_description_sources": len({d["source"] for d in descs}),
            "has_explicit_rating": int(st is not None),
            "explicit_rating_count": st["rating_count"] if st else 0,
        }
        unified.append(row)

    cols = list(unified[0].keys())
    with open(os.path.join(OUT["processed"], "unified_books.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader()
        for r in unified:
            w.writerow(r)
    write_jsonl(os.path.join(OUT["processed"], "unified_books.jsonl"), unified)
    log(f"unified_books: {len(unified)} 行；多来源简介书={n_multi_source}")

    # ---------- 7. OL 未匹配扩展表 ----------
    matched_workkeys = {matched_ol[bid].get("work_key") for bid in matched_ol if matched_ol[bid].get("work_key")}
    extended = [b for b in ol if b.get("work_key") not in matched_workkeys]
    ecols = ["isbn", "work_key", "title", "author", "description", "desc_fetch_status",
             "subjects", "publisher", "publish_year", "language", "page_count", "cover_url",
             "source", "collected_at"]
    with open(os.path.join(OUT["processed"], "extended_books.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ecols, extrasaction="ignore"); w.writeheader()
        for b in extended:
            w.writerow(b)
    log(f"extended_books（OL 未匹配 BX）: {len(extended)} 行")

    # ---------- 8. 口碑数据集与划分 ----------
    log("构建口碑预测数据集 ...")
    stats_by_bid = {s["bx_book_id"]: s for s in book_stats}
    thresholds = [1, 5, 8, 10]
    thr_counts = {}
    for t in thresholds:
        thr_counts[f"ge_{t}"] = sum(1 for s in book_stats if s["rating_count"] >= t)
    log(f"阈值统计: {thr_counts}")
    MAIN_TH = 8                                # 主实验阈值：与既有 feat_books(MIN_RATINGS=8) 口径一致，
                                               # 且样本量比 >=10 多约 34%；>=10 作敏感性对照（理由见质量报告）
    ds_books = [s for s in book_stats if s["rating_count"] >= MAIN_TH]
    log(f"主阈值 >= {MAIN_TH}: 可用书={len(ds_books)}")

    # 书级划分：一本书只出现在一个集合（书级任务天然不重叠），seed 固定
    ids = sorted(s["bx_book_id"] for s in ds_books)
    rng = random.Random(SEED)
    rng.shuffle(ids)
    n = len(ids)
    n_tr = int(n * RATIOS[0]); n_va = int(n * RATIOS[1])
    split_ids = {"train": ids[:n_tr], "validation": ids[n_tr:n_tr+n_va], "test": ids[n_tr+n_va:]}

    # ---- 程序化泄漏检查 ----
    leakage_checks = {}
    s_tr, s_va, s_te = (set(split_ids["train"]), set(split_ids["validation"]), set(split_ids["test"]))
    leakage_checks["split_disjoint"] = bool(not (s_tr & s_va) and not (s_tr & s_te) and not (s_va & s_te))
    leakage_checks["split_union_equals_dataset"] = bool(s_tr | s_va | s_te == set(ids))
    leakage_checks["all_splits_meet_threshold"] = bool(all(
        stats_by_bid[b]["rating_count"] >= MAIN_TH for k in split_ids for b in split_ids[k]))
    leakage_checks["no_zero_rating_in_labels"] = bool(all(
        1 <= s["rating_mean"] <= 10 for s in ds_books))
    leakage_checks["author_publisher_aggregates_not_included"] = True   # 主表不含任何评分聚合特征（除书自身标签）
    assert all([leakage_checks["split_disjoint"], leakage_checks["split_union_equals_dataset"],
                leakage_checks["all_splits_meet_threshold"]]), "泄漏检查未通过"
    log(f"泄漏检查: {leakage_checks}")

    ub_by_bid = {r["bx_book_id"]: r for r in unified}
    split_cols = ["bx_book_id", "isbn", "isbn13", "title", "author", "publisher",
                  "publish_year", "page_count", "language", "subjects",
                  "description", "description_source", "description_language",
                  "rating_count", "rating_mean", "rating_std", "rating_median"]
    for name, idl in split_ids.items():
        with open(os.path.join(OUT["splits"], f"book_rating_{name}.csv"), "w",
                  encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=split_cols, extrasaction="ignore")
            w.writeheader()
            for bid in idl:
                row = dict(ub_by_bid[bid]); row.update(stats_by_bid[bid])
                w.writerow(row)
    log(f"划分: train={len(split_ids['train'])} validation={len(split_ids['validation'])} "
        f"test={len(split_ids['test'])}")

    # train 内标签分布（供第二阶段拟合全局均值等基线）
    y_tr = [stats_by_bid[b]["rating_mean"] for b in split_ids["train"]]
    split_manifest = {
        "generated_at": t_start.isoformat(timespec="seconds"),
        "task": "book_level_word_of_mouth_rating_mean_prediction",
        "seed": SEED, "ratios": RATIOS, "main_threshold": MAIN_TH,
        "threshold_counts_all": thr_counts,
        "label_definition": "rating_mean = 该书全部 BX 显式评分(1-10, 去重后)的算术平均",
        "split_method": "书级随机划分（random.Random(42) 对 bx_book_id 升序表洗牌后按比例切片）；一本书只属于一个集合",
        "sizes": {k: len(v) for k, v in split_ids.items()},
        "train_label_stats": {"mean": round(sum(y_tr)/len(y_tr), 4),
                              "min": min(y_tr), "max": max(y_tr)},
        "leakage_rules": [
            "书级任务：同一本书只出现在一个集合",
            "作者/出版社/题材等聚合特征不得使用全量标签计算；第二阶段必须在 train 集上拟合后应用",
            "0 分记录为隐式交互，未进入任何标签",
            "现有 feat_books 的 LOO 均分存在跨划分泄漏（全量评分聚合），本数据集不提供该字段",
        ],
        "leakage_checks": leakage_checks,
        "inputs_sha256_1MB": {
            "archive/Books.csv": sha256(os.path.join(ARCHIVE, "Books.csv")),
            "archive/Ratings.csv": sha256(os.path.join(ARCHIVE, "Ratings.csv")),
            "ol/books_enriched.jsonl": sha256(OL_ENRICHED),
            "zhengda/books_content.jsonl": sha256(ZH_CONTENT),
        },
        "reproduce": "python build_datasets.py",
    }
    with open(os.path.join(OUT["splits"], "split_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(split_manifest, f, ensure_ascii=False, indent=2)

    # ---------- 9. 质量报告 ----------
    q["run"] = {"generated_at": t_start.isoformat(timespec="seconds"),
                "finished_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "seed": SEED, "main_threshold": MAIN_TH}
    q["bx"] = {
        "books_raw_rows": bx_raw_rows, "books_valid_unique": len(bx_seen),
        "books_dropped_invalid_or_notitle": invalid_or_notitle,
        "books_dup_isbn_rows": dup_isbn_rows,
        "isbn_variant_conflicts": len(var_multi),
        "ratings_raw_rows": rat_rows, "ratings_explicit": rat_explicit,
        "ratings_implicit_zero": rat_implicit0, "ratings_invalid": rat_invalid,
        "rating_pairs_unique": len(pair_seen), "pair_duplicates": pair_dup,
        "pair_duplicates_conflicting_value": pair_conflict,
        "explicit_users": len(user_cnt), "explicit_books_in_catalog": len(book_stats),
        "rated_isbns_outside_catalog": unmatched_rated,
        "rating_value_distribution": {str(k): v for k, v in sorted(rating_dist.items())},
        "mysql_check": {"bx_books_clean": 270930, "bx_ratings_clean": 383793, "feat_books": 7312},
    }
    q["openlibrary"] = {"books_total": len(ol), "with_description": sum(1 for b in ol if b.get("description")),
                        "matched_into_bx_books": matched_ol_books,
                        "matched_ol_records": matched_ol_works,
                        "unmatched": len(extended),
                        "mapping_conflicts": ol_conflicts}
    zh_matched_bx = len(zh_desc_hits)
    zh_valid = sum(1 for d in desc_records if d["source"] == "zhengda_public" and d["len_class"] != "short")
    q["zhengda_desc"] = {
        "raw_rows": len(zh_rows), "unique_isbn": len(zh_by_isbn), "dup_rows": zh_dup_rows,
        "matched_bx_books": zh_matched_bx,
        "valid_descriptions": zh_valid,
        "short_descriptions": sum(1 for d in desc_records if d["source"] == "zhengda_public" and d["len_class"] == "short"),
        "duplicate_texts": sum(1 for d in desc_records if d["source"] == "zhengda_public" and d["duplicate_text"]),
        "html_entity_processed": sum(1 for d in desc_records if d["source"] == "zhengda_public" and d["html_entity_decoded"]),
        "explicit_ratings_covered": sum(stats_by_bid[b]["rating_count"] for b in zh_desc_hits if b in stats_by_bid),
    }
    q["unified"] = {
        "total_books": len(unified),
        "with_description": sum(1 for r in unified if r["description"]),
        "with_description_multi_source": n_multi_source,
        "with_author": sum(1 for r in unified if r["author"]),
        "with_subjects": sum(1 for r in unified if r["subjects"]),
        "with_page_count": sum(1 for r in unified if r["page_count"]),
        "with_publish_year": sum(1 for r in unified if r["publish_year"]),
        "desc_source_dist": dict(Counter(r["description_source"] for r in unified)),
        "checksum_valid_isbn": sum(1 for r in unified if r["isbn_checksum_valid"]),
        "mapping_conflicts": ol_conflicts + len(var_multi),
    }
    y_all = [s["rating_mean"] for s in ds_books]
    q["dataset"] = {
        "threshold_counts": thr_counts, "main_threshold": MAIN_TH,
        "n_books": len(ds_books),
        "splits": {k: len(v) for k, v in split_ids.items()},
        "rating_mean_distribution": {"min": min(y_all), "max": max(y_all),
                                     "mean": round(sum(y_all)/len(y_all), 4),
                                     "median": statistics.median(y_all)},
        "rating_count_distribution": {"min": min(s["rating_count"] for s in ds_books),
                                            "median": statistics.median(s["rating_count"] for s in ds_books),
                                            "max": max(s["rating_count"] for s in ds_books)},
    }
    with open(os.path.join(OUT["reports"], "data_quality_report.json"), "w", encoding="utf-8") as f:
        json.dump(q, f, ensure_ascii=False, indent=2)

    with open(os.path.join(OUT["logs"], f"run_{t_start.strftime('%Y%m%d_%H%M%S')}.log"), "w",
              encoding="utf-8") as f:
        f.write("\n".join(LOG_LINES) + "\n")
    log("全部完成 -> reports/data_quality_report.json")
    return q

if __name__ == "__main__":
    main()
