#!/usr/bin/env python
"""Build the deterministic 36,044-book corpus for E1 semantic encoding.

Rules:
- Book scope: every row in unified_books.csv with a non-empty description.
- Text: cleaned_text from cleaned_descriptions.jsonl, verified against the
  unified_books.csv description by SHA256, aligned strictly by bx_book_id.
- Duplicate cleaned rows for one bx_book_id are resolved by selecting the row
  whose cleaned_text SHA256 equals the unified description SHA256.
- Order: ascending numeric bx_book_id; embedding_index is contiguous from 0.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--unified-books", required=True)
    ap.add_argument("--cleaned-descriptions", required=True)
    ap.add_argument("--output-corpus", required=True)
    ap.add_argument("--output-audit", required=True)
    args = ap.parse_args()

    out_corpus = Path(args.output_corpus)
    out_audit = Path(args.output_audit)
    if out_corpus.exists() or out_audit.exists():
        print("OUTPUT_EXISTS", out_corpus, out_audit, file=sys.stderr)
        return 2

    # 1) Read unified book metadata for rows with a non-empty description.
    meta: dict[str, dict] = {}
    unified_rows = 0
    unified_desc_nonempty = 0
    unified_duplicate_ids = 0
    seen_unified: set[str] = set()
    with open(args.unified_books, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"bx_book_id", "title", "author", "description"}
        if not required.issubset(set(reader.fieldnames or [])):
            print("MISSING_UNIFIED_FIELDS", sorted(required - set(reader.fieldnames or [])), file=sys.stderr)
            return 1
        for row in reader:
            unified_rows += 1
            bid = str(row["bx_book_id"]).strip()
            if bid in seen_unified:
                unified_duplicate_ids += 1
                continue
            seen_unified.add(bid)
            desc = row.get("description") or ""
            if desc.strip():
                unified_desc_nonempty += 1
                meta[bid] = {
                    "bx_book_id": bid,
                    "title": (row.get("title") or "").strip(),
                    "author": (row.get("author") or "").strip(),
                    "description_sha256": sha256_text(desc),
                }

    # 2) Read cleaned descriptions and match by bx_book_id + exact description hash.
    cleaned_lines = 0
    cleaned_nonempty = 0
    cleaned_empty = 0
    cleaned_duplicate_rows = 0
    duplicate_ids_with_variants: set[str] = set()
    unmatched_hashes: list[str] = []
    matched: dict[str, dict] = {}
    seen_clean_ids: set[str] = set()
    seen_clean_pairs: set[tuple[str, str]] = set()

    with open(args.cleaned_descriptions, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            cleaned_lines += 1
            obj = json.loads(line)
            bid = str(obj.get("bx_book_id", "")).strip()
            text = obj.get("cleaned_text")
            if not (isinstance(text, str) and text.strip()):
                cleaned_empty += 1
                continue
            cleaned_nonempty += 1
            if bid in seen_clean_ids:
                cleaned_duplicate_rows += 1
                duplicate_ids_with_variants.add(bid)
            seen_clean_ids.add(bid)
            if bid not in meta:
                continue
            digest = sha256_text(text)
            if digest != meta[bid]["description_sha256"]:
                continue
            pair = (bid, digest)
            if pair in seen_clean_pairs:
                continue
            seen_clean_pairs.add(pair)
            if bid not in matched:
                matched[bid] = {
                    "bx_book_id": bid,
                    "title": meta[bid]["title"],
                    "author": meta[bid]["author"],
                    "cleaned_text": text,
                    "description_sha256": digest,
                }

    missing = sorted(set(meta) - set(matched), key=lambda x: int(x))
    extra = sorted(set(matched) - set(meta), key=lambda x: int(x))
    if missing or extra:
        print("ALIGNMENT_MISMATCH", "missing", len(missing), "extra", len(extra),
              "examples", missing[:5], extra[:5], file=sys.stderr)
        return 1
    if len(matched) != 36044:
        print("UNEXPECTED_COUNT", len(matched), "expected 36044", file=sys.stderr)
        return 1

    ordered_ids = sorted(matched, key=lambda x: int(x))
    out_corpus.parent.mkdir(parents=True, exist_ok=True)
    out_audit.parent.mkdir(parents=True, exist_ok=True)
    with out_corpus.open("x", encoding="utf-8") as f:
        for idx, bid in enumerate(ordered_ids):
            rec = matched[bid]
            row = {
                "embedding_index": idx,
                "bx_book_id": bid,
                "title": rec["title"],
                "author": rec["author"],
                "cleaned_text": rec["cleaned_text"],
                "description_sha256": rec["description_sha256"],
                "has_title": bool(rec["title"]),
                "has_author": bool(rec["author"]),
                "title_chars": len(rec["title"]),
                "author_chars": len(rec["author"]),
                "cleaned_text_chars": len(rec["cleaned_text"]),
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    lengths = [len(matched[b]["cleaned_text"]) for b in ordered_ids]
    lengths_sorted = sorted(lengths)
    audit = {
        "unified_rows_total": unified_rows,
        "unified_duplicate_ids": unified_duplicate_ids,
        "unified_description_nonempty": unified_desc_nonempty,
        "cleaned_lines_total": cleaned_lines,
        "cleaned_empty_text_rows": cleaned_empty,
        "cleaned_nonempty_rows": cleaned_nonempty,
        "cleaned_unique_nonempty_ids": len(seen_clean_ids),
        "cleaned_duplicate_nonempty_rows": cleaned_duplicate_rows,
        "cleaned_ids_with_duplicate_variants": len(duplicate_ids_with_variants),
        "duplicate_resolution": "select cleaned_text whose SHA256 equals unified_books.description SHA256",
        "matched_books": len(matched),
        "missing_after_hash_match": len(missing),
        "extra_after_hash_match": len(extra),
        "hash_mismatch_ids_count": len(set(seen_clean_ids & set(meta)) - set(matched)),
        "order_rule": "ascending numeric bx_book_id",
        "embedding_index_range": [0, len(ordered_ids) - 1],
        "books_with_title": sum(1 for b in ordered_ids if matched[b]["title"]),
        "books_with_author": sum(1 for b in ordered_ids if matched[b]["author"]),
        "cleaned_text_chars_min": lengths_sorted[0],
        "cleaned_text_chars_median": lengths_sorted[len(lengths_sorted) // 2],
        "cleaned_text_chars_max": lengths_sorted[-1],
        "output_corpus": str(out_corpus.resolve()),
        "output_corpus_bytes": out_corpus.stat().st_size,
        "output_corpus_sha256": sha256_file(out_corpus),
    }
    with out_audit.open("x", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    print("CORPUS_OK", len(ordered_ids), "bytes", audit["output_corpus_bytes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
