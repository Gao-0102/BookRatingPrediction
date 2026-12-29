# -*- coding: utf-8 -*-
"""现有数据本地统计（第一步检查，不做任何假定）
只读操作；标准库实现，不安装依赖。
输出: expanded_dataset/reports/existing_data_stats.json
"""
import csv, json, re, os, sys
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))          # openlibrary_collector/
ROOT = os.path.dirname(os.path.dirname(BASE))              # 工程项目实习/
OL_JSONL = os.path.join(BASE, "output", "openlibrary_books.jsonl")
BX_BOOKS = os.path.join(ROOT, "archive", "Books.csv")
BX_RATINGS = os.path.join(ROOT, "archive", "Ratings.csv")
OUT_DIR = os.path.join(BASE, "expanded_dataset", "reports")
os.makedirs(OUT_DIR, exist_ok=True)

ISBN_RE = re.compile(r"^(97[89]\d{10}|\d{9}[\dXx])$")

def norm_isbn(s):
    if not s:
        return None
    s = re.sub(r"[-\s]", "", str(s)).upper()
    return s if ISBN_RE.match(s) else None


def isbn10_to_13(s):
    if not s or len(s) != 10:
        return None
    core = "978" + s[:9]
    chk = (10 - sum((1 if i % 2 == 0 else 3) * int(d) for i, d in enumerate(core)) % 10) % 10
    return core + str(chk)

def main():
    # ---- OL 数据 ----
    records = []
    with open(OL_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    n_raw = len(records)
    isbn_norm = [norm_isbn(r.get("isbn")) for r in records]
    n_valid_isbn = sum(1 for i in isbn_norm if i)
    n_valid_work = sum(1 for r in records if str(r.get("work_key", "")).startswith("/works/"))
    n_has_desc = sum(1 for r in records if (r.get("description") or "").strip())
    isbn_counter = Counter(i for i in isbn_norm if i)
    work_counter = Counter(r.get("work_key") for r in records if r.get("work_key"))
    stats_ol = {
        "raw_records": n_raw,
        "unique_by_isbn": len(isbn_counter),
        "duplicate_isbn_records": n_raw - len(isbn_counter),
        "valid_isbn": n_valid_isbn,
        "valid_work_key": n_valid_work,
        "has_description_field": n_has_desc,
        "fields_present": sorted(records[0].keys()) if records else [],
    }

    # ---- BX 数据 ----
    bx_isbn_set = set()
    with open(BX_BOOKS, "r", encoding="utf-8", newline="", errors="replace") as f:
        rd = csv.DictReader(f, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        for row in rd:
            ni = norm_isbn(row.get("ISBN"))
            if ni:
                bx_isbn_set.add(ni)
    rating_count = Counter()
    with open(BX_RATINGS, "r", encoding="utf-8", newline="", errors="replace") as f:
        rd = csv.DictReader(f, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        for row in rd:
            ni = norm_isbn(row.get("ISBN"))
            if ni:
                rating_count[ni] += 1
    n_explicit = sum(1 for _, c in rating_count.items())  # 占位，下面按行统计
    stats_bx = {
        "books_rows_with_valid_isbn": len(bx_isbn_set),
        "ratings_rows_total": sum(rating_count.values()),
        "isbn_with_at_least_1_rating": sum(1 for c in rating_count.values() if c >= 1),
        "isbn_with_at_least_5_ratings": sum(1 for c in rating_count.values() if c >= 5),
        "isbn_with_at_least_10_ratings": sum(1 for c in rating_count.values() if c >= 10),
    }

    # ---- OL 与 BX 关联 ----
    matched_primary = 0
    matched_any_edition = 0
    ge1 = ge5 = ge10 = 0
    for r, ni in zip(records, isbn_norm):
        cands = {ni} if ni else set()
        for s in re.split(r";", str(r.get("isbn_all") or "")):
            m = norm_isbn(s)
            if m:
                cands.add(m)
        hit_primary = ni in bx_isbn_set if ni else False
        hit_any = False
        for c in cands:
            if c in bx_isbn_set or isbn10_to_13(c) in bx_isbn_set:
                hit_any = True
                break
        matched_primary += hit_primary
        matched_any_edition += hit_any
        if hit_any:
            best = 0
            for c in cands:
                if c in rating_count:
                    best = max(best, rating_count[c])
            ge1 += best >= 1
            ge5 += best >= 5
            ge10 += best >= 10
    stats_join = {
        "ol_matched_by_primary_isbn": matched_primary,
        "ol_matched_by_any_edition_isbn": matched_any_edition,
        "matched_with_at_least_1_rating": ge1,
        "matched_with_at_least_5_ratings": ge5,
        "matched_with_at_least_10_ratings": ge10,
        "matched_no_ratings_in_bx": matched_any_edition - ge1,
    }

    out = {"ol": stats_ol, "bx": stats_bx, "join": stats_join}
    out_path = os.path.join(OUT_DIR, "existing_data_stats.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
