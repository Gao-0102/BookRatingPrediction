# -*- coding: utf-8 -*-
"""最终汇总（仅标准库）：合并新旧数据、补简介、BX 关联统计、质量报告、可行性评估
可重复运行；输出 expanded_dataset/processed/books_enriched.* 与 expanded_dataset/reports/*
"""
import csv, json, os, re, datetime
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.join(BASE, "expanded_dataset")
OLD_JSONL = os.path.join(BASE, "output", "openlibrary_books.jsonl")
NEW_JSONL = os.path.join(EXP, "processed", "new_books_dedup.jsonl")
DESC_OLD = os.path.join(EXP, "processed", "descriptions.jsonl")
DESC_NEW = os.path.join(EXP, "processed", "descriptions_new.jsonl")
BX_BOOKS = os.path.join(os.path.dirname(os.path.dirname(BASE)), "archive", "Books.csv")
BX_RATINGS = os.path.join(os.path.dirname(os.path.dirname(BASE)), "archive", "Ratings.csv")
PROC = os.path.join(EXP, "processed")
REPORTS = os.path.join(EXP, "reports")
os.makedirs(REPORTS, exist_ok=True)

ISBN_RE = re.compile(r"^(97[89]\d{10}|\d{9}[\dXx])$")
TAG_RE = re.compile(r"</?[a-z][^>]*>|&#\d+;|\[\[|\]\]|\*\*|__")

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

def read_jsonl(path):
    out = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except Exception:
                        pass
    return out

def main():
    old = read_jsonl(OLD_JSONL)
    new = read_jsonl(NEW_JSONL)
    raw_new = {r["work_key"]: r.get("doc", {}) for r in read_jsonl(os.path.join(EXP, "raw", "new_books_raw.jsonl")) if r.get("work_key")}
    desc_old = {r["work_key"]: r for r in read_jsonl(DESC_OLD) if r.get("work_key")}
    desc_new = {r["work_key"]: r for r in read_jsonl(DESC_NEW) if r.get("work_key")}

    # ---------- 合并统一结构 ----------
    books = []
    for r in old:
        d = desc_old.get(r.get("work_key"), {})
        books.append({
            "isbn": r.get("isbn"), "work_key": r.get("work_key"), "edition_key": None,
            "title": r.get("title"), "author": r.get("authors"),
            "description": d.get("description"),
            "desc_fetch_status": d.get("fetch_status", "not_collected"),
            "subjects": r.get("subjects"), "publisher": r.get("publishers"),
            "publish_year": r.get("first_publish_year"), "language": r.get("languages"),
            "page_count": r.get("pages_median"),
            "cover_url": f"https://covers.openlibrary.org/b/isbn/{r.get('isbn')}-M.jpg" if r.get("isbn") else None,
            "source": "openlibrary_search_api(run_2026-12-07)",
            "source_url": r.get("source_url"),
            "collected_at": r.get("collected_at"),
            "isbn_all": r.get("isbn_all"),
        })
    for r in new:
        d = desc_new.get(r.get("work_key"), {})
        r2 = dict(r)
        src_doc = raw_new.get(r.get("work_key"), {})
        r2["isbn_all"] = "; ".join(src_doc.get("isbn") or [])
        r2["description"] = d.get("description")
        r2["desc_fetch_status"] = d.get("fetch_status", "not_collected")
        books.append(r2)

    # ISBN 双形态映射表（关联依据）
    mapping = []
    for b in books:
        cands = set()
        ni = norm_isbn(b.get("isbn"))
        if ni:
            cands.add(ni)
            i13 = isbn10_to_13(ni)
            if i13:
                cands.add(i13)
        for s in re.split(r";", str(b.get("isbn_all") or "")):
            m2 = norm_isbn(s)
            if m2:
                cands.add(m2)
        b["_cands"] = cands
        for c in sorted(cands):
            mapping.append({"work_key": b["work_key"], "isbn_record": b.get("isbn"), "isbn_variant": c,
                            "form": "isbn13" if len(c) == 13 else "isbn10"})

    # ---------- BX 关联 ----------
    bx_isbn = set()
    with open(BX_BOOKS, "r", encoding="utf-8", newline="", errors="replace") as f:
        for row in csv.DictReader(f, delimiter=","):
            ni = norm_isbn(row.get("ISBN"))
            if ni:
                bx_isbn.add(ni)
                i13 = isbn10_to_13(ni)
                if i13:
                    bx_isbn.add(i13)
    rc = Counter()
    with open(BX_RATINGS, "r", encoding="utf-8", newline="", errors="replace") as f:
        for row in csv.DictReader(f, delimiter=","):
            ni = norm_isbn(row.get("ISBN"))
            if ni:
                rc[ni] += 1
                i13 = isbn10_to_13(ni)
                if i13:
                    rc[i13] += 1

    for b in books:
        best = 0
        for c in b["_cands"]:
            best = max(best, rc.get(c, 0))
        b["bx_rating_rows"] = best
        b["bx_matched"] = best > 0 or any(c in bx_isbn for c in b["_cands"])

    matched = [b for b in books if b["bx_matched"]]
    join_stats = {
        "ol_total_dedup_books": len(books),
        "with_valid_isbn": sum(1 for b in books if norm_isbn(b.get("isbn"))),
        "with_work_key": sum(1 for b in books if str(b.get("work_key", "")).startswith("/works/")),
        "matched_into_bx_books": len(matched),
        "matched_with_at_least_1_rating": sum(1 for b in matched if b["bx_rating_rows"] >= 1),
        "matched_with_at_least_5_ratings": sum(1 for b in matched if b["bx_rating_rows"] >= 5),
        "matched_with_at_least_10_ratings": sum(1 for b in matched if b["bx_rating_rows"] >= 10),
        "matched_without_any_bx_rating": sum(1 for b in matched if b["bx_rating_rows"] == 0),
        "unmatched_into_bx": len(books) - len(matched),
    }

    # ---------- 简介统计 ----------
    descs = [b["description"] for b in books if b.get("description")]
    lengths = [len(d) for d in descs]
    seen_text = Counter(d.strip().lower() for d in descs)
    dup_texts = sum(c - 1 for c in seen_text.values() if c > 1)
    non_english = sum(1 for d in descs
                      if sum(1 for ch in d if ord(ch) > 127) / max(len(d), 1) > 0.30)
    html_residue = sum(1 for d in descs if TAG_RE.search(d))
    quality = {
        "books_with_description": len(descs),
        "description_coverage_pct": round(100 * len(descs) / max(len(books), 1), 1),
        "desc_fetch_ok": sum(1 for b in books if b.get("desc_fetch_status") == "ok"),
        "desc_fetch_no_description": sum(1 for b in books if b.get("desc_fetch_status") == "no_description"),
        "desc_fetch_http_error": sum(1 for b in books if b.get("desc_fetch_status") == "http_error"),
        "desc_fetch_not_collected": sum(1 for b in books if b.get("desc_fetch_status") == "not_collected"),
        "avg_desc_length": round(sum(lengths) / max(len(lengths), 1), 1),
        "desc_len_lt_30": sum(1 for L in lengths if L < 30),
        "desc_len_lt_100": sum(1 for L in lengths if L < 100),
        "duplicate_description_texts": dup_texts,
        "likely_non_english": non_english,
        "html_markdown_residue": html_residue,
    }

    # ---------- 可行性评估 ----------
    cold_start = [b for b in books if b.get("description") and b["bx_rating_rows"] == 0]
    feasible = {
        "with_desc_total": len(descs),
        "with_desc_and_bx_ratings": sum(1 for b in books if b.get("description") and b["bx_rating_rows"] > 0),
        "with_desc_and_ge5_ratings": sum(1 for b in books if b.get("description") and b["bx_rating_rows"] >= 5),
        "with_desc_no_bx_rating_cold_start": len(cold_start),
    }

    # ---------- 落盘 ----------
    enriched_path = os.path.join(PROC, "books_enriched.jsonl")
    with open(enriched_path, "w", encoding="utf-8") as f:
        for b in books:
            b2 = {k: v for k, v in b.items() if k != "_cands"}
            f.write(json.dumps(b2, ensure_ascii=False) + "\n")
    csv_path = os.path.join(PROC, "books_enriched.csv")
    cols = ["isbn", "work_key", "edition_key", "title", "author", "description", "desc_fetch_status",
            "subjects", "publisher", "publish_year", "language", "page_count", "cover_url",
            "source", "source_url", "collected_at", "bx_rating_rows", "bx_matched"]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for b in books:
            w.writerow(b)
    map_path = os.path.join(PROC, "book_isbn_mapping.csv")
    with open(map_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["work_key", "isbn_record", "isbn_variant", "form"])
        w.writeheader()
        for m in mapping:
            w.writerow(m)

    report = {"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
              "A_expansion": {
                  "original_books": len(old),
                  "new_books_added": len(new),
                  "total_dedup_books": len(books),
                  "descriptions_ok": quality["desc_fetch_ok"],
                  "descriptions_coverage_pct": quality["description_coverage_pct"],
              },
              "B_join": join_stats,
              "C_quality": quality,
              "E_feasibility": feasible}
    with open(os.path.join(REPORTS, "collection_summary.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    with open(os.path.join(REPORTS, "data_quality_report.json"), "w", encoding="utf-8") as f:
        json.dump(quality, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
