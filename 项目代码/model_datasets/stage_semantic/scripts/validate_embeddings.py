#!/usr/bin/env python
"""Independent consistency checks and coverage statistics for P1 embeddings."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def add_check(checks: list[dict], name: str, passed: bool, expected=None, actual=None, detail=None):
    item = {"name": name, "passed": bool(passed), "expected": expected, "actual": actual}
    if detail:
        item["detail"] = detail
    checks.append(item)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embeddings", required=True)
    ap.add_argument("--mapping", required=True)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--metadata", required=True)
    ap.add_argument("--model-manifest", required=True)
    ap.add_argument("--unified-books", required=True)
    ap.add_argument("--stage4-book-map", required=True)
    ap.add_argument("--stage5-train-positive", required=True)
    ap.add_argument("--stage5-test-positive", required=True)
    ap.add_argument("--output-validation", required=True)
    ap.add_argument("--output-coverage", required=True)
    args = ap.parse_args()

    emb_path = Path(args.embeddings)
    map_path = Path(args.mapping)
    corpus_path = Path(args.corpus)
    meta_path = Path(args.metadata)
    out_val = Path(args.output_validation)
    out_cov = Path(args.output_coverage)
    for p in (out_val, out_cov):
        if p.exists():
            print("OUTPUT_EXISTS", p, file=sys.stderr)
            return 2

    checks: list[dict] = []
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    model_manifest = json.loads(Path(args.model_manifest).read_text(encoding="utf-8"))

    # Embedding array.
    arr = np.load(emb_path, mmap_mode="r")
    add_check(checks, "embeddings_ndim_2", arr.ndim == 2, 2, arr.ndim)
    add_check(checks, "embedding_dim_384", arr.shape[1] == 384, 384, int(arr.shape[1]))
    add_check(checks, "embedding_rows_36044", arr.shape[0] == 36044, 36044, int(arr.shape[0]))
    add_check(checks, "embedding_dtype_float32", str(arr.dtype) == "float32", "float32", str(arr.dtype))
    add_check(checks, "metadata_encoded_books", meta.get("dataset", {}).get("encoded_books") == 36044,
              36044, meta.get("dataset", {}).get("encoded_books"))
    add_check(checks, "metadata_commit_matches_manifest",
              meta.get("model", {}).get("resolved_commit") == model_manifest.get("resolved_commit"),
              model_manifest.get("resolved_commit"), meta.get("model", {}).get("resolved_commit"))

    # Mapping rows.
    mapping_rows: list[dict] = []
    with map_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        expected_fields = [
            "embedding_index", "bx_book_id", "title_chars", "author_chars",
            "cleaned_text_chars", "has_title", "has_author", "description_sha256",
        ]
        add_check(checks, "mapping_header", reader.fieldnames == expected_fields,
                  expected_fields, reader.fieldnames)
        for row in reader:
            mapping_rows.append(row)
    add_check(checks, "mapping_rows_36044", len(mapping_rows) == 36044, 36044, len(mapping_rows))
    add_check(checks, "mapping_rows_equal_embedding_rows", len(mapping_rows) == int(arr.shape[0]),
              int(arr.shape[0]), len(mapping_rows))

    indices = [int(r["embedding_index"]) for r in mapping_rows]
    bids = [r["bx_book_id"] for r in mapping_rows]
    add_check(checks, "embedding_index_contiguous_0_to_n_minus_1",
              indices == list(range(len(mapping_rows))), "0..36043",
              {"min": min(indices), "max": max(indices), "unique": len(set(indices))})
    add_check(checks, "bx_book_id_unique", len(set(bids)) == len(bids), len(bids), len(set(bids)))
    add_check(checks, "bx_book_id_all_numeric", all(b.isdigit() for b in bids), True,
              sum(1 for b in bids if not b.isdigit()))
    add_check(checks, "bx_book_id_order_ascending_numeric",
              [int(b) for b in bids] == sorted(int(b) for b in bids), "ascending numeric",
              {"first": bids[0], "last": bids[-1]})

    # Corpus order/content alignment.
    corpus_n = 0
    corpus_order_ok = True
    corpus_hash_ok = True
    corpus_examples = []
    with corpus_path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            if corpus_n >= len(mapping_rows):
                corpus_order_ok = False
                break
            m = mapping_rows[corpus_n]
            if int(rec["embedding_index"]) != corpus_n or str(rec["bx_book_id"]) != m["bx_book_id"]:
                corpus_order_ok = False
                if len(corpus_examples) < 5:
                    corpus_examples.append({
                        "line": corpus_n,
                        "corpus": [rec["embedding_index"], rec["bx_book_id"]],
                        "mapping": [m["embedding_index"], m["bx_book_id"]],
                    })
            if rec.get("description_sha256") != m.get("description_sha256"):
                corpus_hash_ok = False
            corpus_n += 1
    add_check(checks, "corpus_rows_36044", corpus_n == 36044, 36044, corpus_n)
    add_check(checks, "corpus_mapping_order_identical", corpus_order_ok, True, corpus_order_ok,
              corpus_examples)
    add_check(checks, "corpus_mapping_description_hash_identical", corpus_hash_ok, True, corpus_hash_ok)

    # Vector quality in chunks (avoid loading all rows into RAM at once).
    finite_all = True
    zero_vectors = 0
    norm_min = float("inf")
    norm_max = 0.0
    norm_sum = 0.0
    norm_outliers = 0
    max_abs_dev = 0.0
    chunk = 2048
    for start in range(0, arr.shape[0], chunk):
        block = np.asarray(arr[start:start + chunk], dtype=np.float32)
        if not np.isfinite(block).all():
            finite_all = False
        norms = np.linalg.norm(block, axis=1)
        zero_vectors += int((norms == 0).sum())
        norm_min = min(norm_min, float(norms.min()))
        norm_max = max(norm_max, float(norms.max()))
        norm_sum += float(norms.sum())
        dev = np.abs(norms - 1.0)
        max_abs_dev = max(max_abs_dev, float(dev.max()))
        norm_outliers += int((dev > 1e-4).sum())
    n_rows = int(arr.shape[0])
    add_check(checks, "no_nan_or_inf", finite_all, True, finite_all)
    add_check(checks, "no_zero_vectors", zero_vectors == 0, 0, zero_vectors)
    add_check(checks, "l2_norm_within_1e-4_of_1", norm_outliers == 0, 0, norm_outliers,
              {"min": round(norm_min, 8), "max": round(norm_max, 8),
               "mean": round(norm_sum / n_rows, 8), "max_abs_deviation": round(max_abs_dev, 8)})

    # Lookup checks: bx_book_id -> embedding index -> vector.
    id_to_idx = {b: i for i, b in enumerate(bids)}
    sample_positions = sorted(set([0, 1, 2, n_rows - 3, n_rows - 2, n_rows - 1] +
                                  [int(x) for x in np.linspace(0, n_rows - 1, 200)]))
    lookup_ok = True
    lookup_details = []
    for pos in sample_positions:
        bid = bids[pos]
        idx = id_to_idx.get(bid)
        if idx != pos:
            lookup_ok = False
            lookup_details.append({"bx_book_id": bid, "mapping_index": idx, "expected": pos})
            continue
        vec = np.asarray(arr[idx], dtype=np.float32)
        if not np.isfinite(vec).all() or abs(float(np.linalg.norm(vec)) - 1.0) > 1e-4:
            lookup_ok = False
            lookup_details.append({"bx_book_id": bid, "index": idx, "reason": "bad_vector"})
    add_check(checks, "bx_book_id_lookup_sample", lookup_ok, True, lookup_ok,
              {"samples": len(sample_positions), "failures": lookup_details[:5]})

    # Unified books coverage.
    unified_total = 0
    unified_desc = 0
    unified_desc_ids: set[str] = set()
    with open(args.unified_books, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            unified_total += 1
            if (row.get("description") or "").strip():
                unified_desc += 1
                unified_desc_ids.add(str(row["bx_book_id"]))
    add_check(checks, "unified_description_count", unified_desc == 36044, 36044, unified_desc)
    add_check(checks, "embedding_ids_equal_unified_description_ids",
              set(bids) == unified_desc_ids, 36044, len(set(bids) & unified_desc_ids))

    # Stage 4/5 book mapping and training coverage.
    book_map = json.loads(Path(args.stage4_book_map).read_text(encoding="utf-8"))
    rated_books = len(book_map)
    rated_with_desc = len(set(book_map) & set(bids))
    idx_to_bid = {int(v["model_book_index"]): str(k) for k, v in book_map.items()}

    train_positive_total = 0
    train_unique_books: set[int] = set()
    train_positive_with_desc = 0
    with open(args.stage5_train_positive, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            train_positive_total += 1
            bidx = int(row["book_index"])
            train_unique_books.add(bidx)
            bx = idx_to_bid.get(bidx)
            if bx is not None and bx in unified_desc_ids:
                train_positive_with_desc += 1
    train_books_with_desc = 0
    train_books_with_desc_matched = 0
    for bidx in train_unique_books:
        bx = idx_to_bid.get(bidx)
        if bx is not None and bx in unified_desc_ids:
            train_books_with_desc += 1
            if bx in id_to_idx:
                train_books_with_desc_matched += 1
    add_check(checks, "stage5_train_unique_books_95591", len(train_unique_books) == 95591,
              95591, len(train_unique_books))
    add_check(checks, "stage5_train_books_with_desc_28384", train_books_with_desc == 28384,
              28384, train_books_with_desc)
    add_check(checks, "stage5_train_books_with_desc_all_matched_to_embedding",
              train_books_with_desc_matched == train_books_with_desc == 28384,
              28384, train_books_with_desc_matched)

    test_positive_total = 0
    test_positive_with_desc = 0
    with open(args.stage5_test_positive, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            test_positive_total += 1
            bx = idx_to_bid.get(int(row["book_index"]))
            if bx is not None and bx in unified_desc_ids:
                test_positive_with_desc += 1

    coverage = {
        "embedding_space": {
            "books": n_rows,
            "dimension": int(arr.shape[1]),
            "dtype": str(arr.dtype),
            "file_bytes": emb_path.stat().st_size,
            "file_sha256": sha256_file(emb_path),
        },
        "source_universe": {
            "unified_books_total": unified_total,
            "books_with_valid_description": unified_desc,
            "description_coverage_rate": round(unified_desc / unified_total, 6),
        },
        "rated_universe": {
            "stage4_rated_books": rated_books,
            "rated_books_with_description": rated_with_desc,
            "description_coverage_rate": round(rated_with_desc / rated_books, 6),
        },
        "stage5_training": {
            "unique_train_books": len(train_unique_books),
            "train_books_with_description": train_books_with_desc,
            "train_books_with_description_matched_to_embedding": train_books_with_desc_matched,
            "description_coverage_rate": round(train_books_with_desc / len(train_unique_books), 6),
        },
        "stage5_interactions": {
            "train_positive_total": train_positive_total,
            "train_positive_with_description": train_positive_with_desc,
            "description_coverage_rate": round(train_positive_with_desc / train_positive_total, 6),
            "test_positive_total": test_positive_total,
            "test_positive_with_description": test_positive_with_desc,
            "test_description_coverage_rate": round(test_positive_with_desc / test_positive_total, 6)
            if test_positive_total else None,
        },
    }
    add_check(checks, "rated_books_with_description_33535", rated_with_desc == 33535, 33535, rated_with_desc)
    add_check(checks, "train_positive_with_description_134664",
              train_positive_with_desc == 134664, 134664, train_positive_with_desc)
    add_check(checks, "test_positive_with_description_3517",
              test_positive_with_desc == 3517, 3517, test_positive_with_desc)

    passed = all(c["passed"] for c in checks)
    validation = {
        "status": "passed" if passed else "failed",
        "created_at_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_failed": sum(1 for c in checks if not c["passed"]),
        "checks": checks,
        "coverage": coverage,
    }
    out_val.parent.mkdir(parents=True, exist_ok=True)
    out_cov.parent.mkdir(parents=True, exist_ok=True)
    with out_val.open("x", encoding="utf-8") as f:
        json.dump(validation, f, ensure_ascii=False, indent=2)
    with out_cov.open("x", encoding="utf-8") as f:
        json.dump(coverage, f, ensure_ascii=False, indent=2)
    print("VALIDATION", validation["status"], "passed", validation["checks_passed"], "/", len(checks))
    if not passed:
        for c in checks:
            if not c["passed"]:
                print("FAILED_CHECK", json.dumps(c, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
