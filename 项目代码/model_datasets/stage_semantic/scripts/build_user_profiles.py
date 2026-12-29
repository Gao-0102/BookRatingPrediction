#!/usr/bin/env python
"""P2: build user semantic interest vectors from TRAIN positive interactions only.

Input alignment:
  stage5 user_index/book_index -> stage4 maps -> bx_user_id/bx_book_id
  bx_book_id -> P1 book_embedding_mapping.csv -> P1 embedding row
No validation/test interactions are used for profile construction.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

DIM = 384


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--p1-embeddings", required=True)
    ap.add_argument("--p1-mapping", required=True)
    ap.add_argument("--p1-metadata", required=True)
    ap.add_argument("--p1-manifest", required=True)
    ap.add_argument("--book-id-map", required=True)
    ap.add_argument("--user-id-map", required=True)
    ap.add_argument("--train-positive", required=True)
    ap.add_argument("--interactions-train", required=True)
    ap.add_argument("--output-embeddings", required=True)
    ap.add_argument("--output-mapping", required=True)
    ap.add_argument("--output-coverage", required=True)
    ap.add_argument("--output-audit", required=True)
    args = ap.parse_args()

    t0 = time.perf_counter()
    out_emb = Path(args.output_embeddings).resolve()
    out_map = Path(args.output_mapping).resolve()
    out_cov = Path(args.output_coverage).resolve()
    out_audit = Path(args.output_audit).resolve()
    for p in (out_emb, out_map, out_cov, out_audit):
        if p.exists():
            print("OUTPUT_EXISTS", p, file=sys.stderr)
            return 2
    for p in (out_emb, out_map):
        if p.with_name(p.name + ".tmp").exists():
            print("TEMP_EXISTS", p.with_name(p.name + ".tmp"), file=sys.stderr)
            return 2
    out_emb.parent.mkdir(parents=True, exist_ok=True)
    out_map.parent.mkdir(parents=True, exist_ok=True)
    out_cov.parent.mkdir(parents=True, exist_ok=True)
    out_audit.parent.mkdir(parents=True, exist_ok=True)

    checks: list[dict] = []

    def check(name: str, passed: bool, expected=None, actual=None, detail=None):
        item = {"name": name, "passed": bool(passed), "expected": expected, "actual": actual}
        if detail:
            item["detail"] = detail
        checks.append(item)

    p1_meta = json.loads(Path(args.p1_metadata).read_text(encoding="utf-8"))
    p1_manifest = json.loads(Path(args.p1_manifest).read_text(encoding="utf-8"))
    manifest_by_path = {x["path"]: x for x in p1_manifest["files"]}

    p1_emb_sha = sha256_file(Path(args.p1_embeddings))
    p1_map_sha = sha256_file(Path(args.p1_mapping))
    check("p1_embedding_sha_matches_p1_manifest",
          p1_emb_sha == manifest_by_path["embeddings/book_embeddings.npy"]["sha256"],
          manifest_by_path["embeddings/book_embeddings.npy"]["sha256"], p1_emb_sha)
    check("p1_mapping_sha_matches_p1_manifest",
          p1_map_sha == manifest_by_path["mappings/book_embedding_mapping.csv"]["sha256"],
          manifest_by_path["mappings/book_embedding_mapping.csv"]["sha256"], p1_map_sha)
    check("p1_metadata_shape_36044x384",
          p1_meta["outputs"]["embeddings"]["shape"] == [36044, 384],
          [36044, 384], p1_meta["outputs"]["embeddings"]["shape"])

    # P1 mapping: embedding_index <-> bx_book_id.
    bx_to_emb: dict[str, int] = {}
    emb_to_bx: list[str] = []
    with open(args.p1_mapping, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        expected_header = [
            "embedding_index", "bx_book_id", "title_chars", "author_chars",
            "cleaned_text_chars", "has_title", "has_author", "description_sha256",
        ]
        check("p1_mapping_header", reader.fieldnames == expected_header, expected_header, reader.fieldnames)
        for row in reader:
            idx = int(row["embedding_index"])
            bid = row["bx_book_id"]
            if idx != len(emb_to_bx):
                raise RuntimeError(f"P1 mapping index not contiguous at {idx}")
            if bid in bx_to_emb:
                raise RuntimeError(f"Duplicate bx_book_id in P1 mapping: {bid}")
            bx_to_emb[bid] = idx
            emb_to_bx.append(bid)
    check("p1_semantic_books_36044", len(emb_to_bx) == 36044, 36044, len(emb_to_bx))
    check("p1_embedding_index_contiguous", len(bx_to_emb) == len(emb_to_bx), True, True)

    # Stage 4 maps.
    book_map = json.loads(Path(args.book_id_map).read_text(encoding="utf-8"))
    user_map = json.loads(Path(args.user_id_map).read_text(encoding="utf-8"))
    idx_to_bx = {int(v["model_book_index"]): str(k) for k, v in book_map.items()}
    user_idx_to_bx_user = {int(v): str(k) for k, v in user_map.items()}
    check("stage4_book_map_149734", len(book_map) == 149734, 149734, len(book_map))
    check("stage4_book_index_bijective", len(idx_to_bx) == len(book_map), len(book_map), len(idx_to_bx))
    check("stage4_user_map_68160", len(user_map) == 68160, 68160, len(user_map))
    check("stage4_user_index_bijective", len(user_idx_to_bx_user) == len(user_map), len(user_map), len(user_idx_to_bx_user))

    n_users = len(user_map)
    train_pos_count = np.zeros(n_users, dtype=np.int32)
    semantic_pos_count = np.zeros(n_users, dtype=np.int32)
    semantic_indices_by_user: dict[int, list[int]] = {}
    semantic_positive_books: set[str] = set()
    positive_rows = 0
    positive_users: set[int] = set()
    positive_books_model: set[int] = set()

    # All train interactions: positive-pair verification + exclusion lists (any rating).
    excluded_by_user: dict[int, set[int]] = {}
    all_train_rows = 0
    semantic_train_interactions = 0
    positive_pairs_from_all: set[tuple[int, int]] = set()
    with open(args.interactions_train, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        check("interactions_train_header",
              reader.fieldnames == ["user_index", "book_index", "rating"], 
              ["user_index", "book_index", "rating"], reader.fieldnames)
        for row in reader:
            all_train_rows += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            r = int(row["rating"])
            if u not in user_idx_to_bx_user or b not in idx_to_bx:
                raise RuntimeError(f"Unknown id in interactions_train: u={u}, b={b}")
            if r >= 8:
                positive_pairs_from_all.add((u, b))
            bx = idx_to_bx[b]
            emb_idx = bx_to_emb.get(bx)
            if emb_idx is not None:
                semantic_train_interactions += 1
                excluded_by_user.setdefault(u, set()).add(emb_idx)
    check("all_train_interactions_365398", all_train_rows == 365398, 365398, all_train_rows)
    check("all_train_positive_pairs_213559", len(positive_pairs_from_all) == 213559, 213559, len(positive_pairs_from_all))
    check("semantic_train_interactions_224183", semantic_train_interactions == 224183, 224183, semantic_train_interactions)

    # Train positive: threshold 8, build user profiles source.
    with open(args.train_positive, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        check("train_positive_header",
              reader.fieldnames == ["user_index", "book_index", "rating"],
              ["user_index", "book_index", "rating"], reader.fieldnames)
        for row in reader:
            positive_rows += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            r = int(row["rating"])
            if r < 8:
                raise RuntimeError(f"Non-positive rating in train_positive: {r}")
            if (u, b) not in positive_pairs_from_all:
                raise RuntimeError(f"train_positive row not in interactions_train rating>=8: {(u, b)}")
            if u not in user_idx_to_bx_user or b not in idx_to_bx:
                raise RuntimeError(f"Unknown id in train_positive: u={u}, b={b}")
            train_pos_count[u] += 1
            positive_users.add(u)
            positive_books_model.add(b)
            bx = idx_to_bx[b]
            emb_idx = bx_to_emb.get(bx)
            if emb_idx is not None:
                semantic_pos_count[u] += 1
                semantic_indices_by_user.setdefault(u, []).append(emb_idx)
                semantic_positive_books.add(bx)
    check("train_positive_rows_213559", positive_rows == 213559, 213559, positive_rows)
    check("train_positive_pairs_equal_interactions_train_ge8",
          positive_rows == len(positive_pairs_from_all), True, True)
    check("train_positive_users_47020", len(positive_users) == 47020, 47020, len(positive_users))
    check("train_positive_books_95591", len(positive_books_model) == 95591, 95591, len(positive_books_model))
    check("train_positive_semantic_rows_134664",
          int(semantic_pos_count.sum()) == 134664, 134664, int(semantic_pos_count.sum()))
    check("train_positive_semantic_users_35306",
          int((semantic_pos_count > 0).sum()) == 35306, 35306, int((semantic_pos_count > 0).sum()))
    check("train_positive_semantic_books_28384",
          len(semantic_positive_books) == 28384, 28384, len(semantic_positive_books))
    # No duplicate semantic book per user (data audit says no duplicate pairs; enforce).
    duplicate_semantic_pairs = 0
    for u, idxs in semantic_indices_by_user.items():
        if len(idxs) != len(set(idxs)):
            duplicate_semantic_pairs += len(idxs) - len(set(idxs))
    check("no_duplicate_semantic_positive_pairs_per_user", duplicate_semantic_pairs == 0, 0, duplicate_semantic_pairs)
    del positive_pairs_from_all

    profile_users = sorted(int(u) for u in np.nonzero(semantic_pos_count > 0)[0])
    n_profiles = len(profile_users)
    check("profile_users_35306", n_profiles == 35306, 35306, n_profiles)
    profile_index_by_user = {u: i for i, u in enumerate(profile_users)}

    # Load P1 embeddings (memmap) and aggregate.
    p1_arr = np.load(args.p1_embeddings, mmap_mode="r")
    check("p1_embedding_array_shape", p1_arr.shape == (36044, 384), [36044, 384], list(p1_arr.shape))
    check("p1_embedding_array_dtype", str(p1_arr.dtype) == "float32", "float32", str(p1_arr.dtype))

    tmp_emb = out_emb.with_name(out_emb.name + ".tmp")
    mm = np.lib.format.open_memmap(tmp_emb, mode="w+", dtype=np.float32, shape=(n_profiles, DIM))
    norm_min = float("inf")
    norm_max = 0.0
    norm_sum = 0.0
    finite_all = True
    zero_count = 0
    max_books = 0
    for i, u in enumerate(profile_users):
        idxs = semantic_indices_by_user[u]
        max_books = max(max_books, len(idxs))
        acc = np.zeros(DIM, dtype=np.float64)
        for start in range(0, len(idxs), 1024):
            block_idx = np.asarray(idxs[start:start + 1024], dtype=np.int64)
            block = np.asarray(p1_arr[block_idx], dtype=np.float32)
            acc += block.sum(axis=0, dtype=np.float64)
        mean = acc / len(idxs)
        norm = float(np.linalg.norm(mean))
        if norm <= 0.0 or not np.isfinite(norm):
            raise RuntimeError(f"Invalid profile norm for user {u}: {norm}")
        vec = (mean / norm).astype(np.float32)
        vec_norm = float(np.linalg.norm(vec))
        if vec_norm <= 0.0:
            vec = vec
        else:
            vec = vec / np.float32(vec_norm)
        if not np.isfinite(vec).all():
            finite_all = False
            raise RuntimeError(f"Non-finite profile vector for user {u}")
        n = float(np.linalg.norm(vec))
        if n == 0.0:
            zero_count += 1
        norm_min = min(norm_min, n)
        norm_max = max(norm_max, n)
        norm_sum += n
        mm[i] = vec
    mm.flush()
    del mm
    tmp_emb.replace(out_emb)
    emb_sha = sha256_file(out_emb)
    emb_size = out_emb.stat().st_size
    check("user_profiles_finite", finite_all, True, finite_all)
    check("user_profiles_no_zero", zero_count == 0, 0, zero_count)
    check("user_profiles_norm_within_1e-4",
          max(abs(norm_min - 1.0), abs(norm_max - 1.0)) <= 1e-4, True,
          {"min": round(norm_min, 8), "max": round(norm_max, 8), "mean": round(norm_sum / n_profiles, 8)})

    # Mapping for ALL users (68,160): profile index or explicit status.
    tmp_map = out_map.with_name(out_map.name + ".tmp")
    status_counts = {"has_semantic_profile": 0, "no_semantic_profile": 0, "no_train_positive": 0}
    with tmp_map.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow([
            "user_index", "bx_user_id", "semantic_profile_index", "status",
            "num_train_positive", "num_semantic_positive_books", "semantic_positive_ratio",
        ])
        for u in range(n_users):
            tp = int(train_pos_count[u])
            sp = int(semantic_pos_count[u])
            if sp > 0:
                status = "has_semantic_profile"
                pidx = profile_index_by_user[u]
            elif tp > 0:
                status = "no_semantic_profile"
                pidx = ""
            else:
                status = "no_train_positive"
                pidx = ""
            status_counts[status] += 1
            ratio = round(sp / tp, 6) if tp > 0 else 0.0
            writer.writerow([
                u, user_idx_to_bx_user[u], pidx, status, tp, sp, ratio,
            ])
    tmp_map.replace(out_map)
    map_sha = sha256_file(out_map)
    map_size = out_map.stat().st_size
    check("mapping_rows_68160", sum(status_counts.values()) == 68160, 68160, sum(status_counts.values()))
    check("status_has_profile_35306", status_counts["has_semantic_profile"] == 35306, 35306, status_counts["has_semantic_profile"])
    check("status_no_semantic_profile_11714", status_counts["no_semantic_profile"] == 11714, 11714, status_counts["no_semantic_profile"])
    check("status_no_train_positive_21140", status_counts["no_train_positive"] == 21140, 21140, status_counts["no_train_positive"])

    coverage = {
        "user_counts": {
            "total_users": n_users,
            "warm_users_train_positive": int((train_pos_count > 0).sum()),
            "cold_users_no_train_positive": int((train_pos_count == 0).sum()),
            "users_with_semantic_profile": n_profiles,
            "warm_users_no_semantic_profile": status_counts["no_semantic_profile"],
            "all_users_no_semantic_profile": n_users - n_profiles,
        },
        "coverage_rates": {
            "semantic_profile_coverage_among_warm_users": round(n_profiles / int((train_pos_count > 0).sum()), 6),
            "semantic_profile_coverage_among_all_users": round(n_profiles / n_users, 6),
            "semantic_positive_interaction_coverage": round(int(semantic_pos_count.sum()) / positive_rows, 6),
            "semantic_positive_book_coverage": round(len(semantic_positive_books) / len(positive_books_model), 6),
        },
        "positive_interaction_counts": {
            "train_positive_interactions": positive_rows,
            "semantic_positive_interactions": int(semantic_pos_count.sum()),
            "train_positive_unique_books": len(positive_books_model),
            "semantic_positive_unique_books": len(semantic_positive_books),
        },
        "profile_book_count_distribution": {
            "min": int(semantic_pos_count[semantic_pos_count > 0].min()),
            "median": float(np.median(semantic_pos_count[semantic_pos_count > 0])),
            "mean": round(float(semantic_pos_count[semantic_pos_count > 0].mean()), 4),
            "max": int(semantic_pos_count.max()),
        },
        "status_counts": status_counts,
        "aggregation": "mean of P1 L2-normalized book vectors, then L2 normalization",
    }
    audit = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "inputs": {
            "p1_embeddings": {"path": str(Path(args.p1_embeddings).resolve()), "sha256": p1_emb_sha},
            "p1_mapping": {"path": str(Path(args.p1_mapping).resolve()), "sha256": p1_map_sha},
            "p1_metadata": {"path": str(Path(args.p1_metadata).resolve()), "sha256": sha256_file(Path(args.p1_metadata))},
            "p1_manifest": {"path": str(Path(args.p1_manifest).resolve()), "sha256": sha256_file(Path(args.p1_manifest))},
            "book_id_map": {"path": str(Path(args.book_id_map).resolve()), "sha256": sha256_file(Path(args.book_id_map))},
            "user_id_map": {"path": str(Path(args.user_id_map).resolve()), "sha256": sha256_file(Path(args.user_id_map))},
            "train_positive": {"path": str(Path(args.train_positive).resolve()), "sha256": sha256_file(Path(args.train_positive))},
            "interactions_train": {"path": str(Path(args.interactions_train).resolve()), "sha256": sha256_file(Path(args.interactions_train))},
        },
        "outputs": {
            "user_embeddings": {
                "path": str(out_emb), "size_bytes": emb_size, "sha256": emb_sha,
                "shape": [n_profiles, DIM], "dtype": "float32",
            },
            "user_mapping": {"path": str(out_map), "size_bytes": map_size, "sha256": map_sha},
        },
        "checks": checks,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_failed": sum(1 for c in checks if not c["passed"]),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "max_semantic_books_for_one_user": max_books,
    }
    with out_cov.open("x", encoding="utf-8") as f:
        json.dump(coverage, f, ensure_ascii=False, indent=2)
    with out_audit.open("x", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    passed = all(c["passed"] for c in checks)
    print("PROFILE_BUILD", "PASS" if passed else "FAIL",
          "profiles", n_profiles, "users", n_users,
          "checks", audit["checks_passed"], "/", len(checks),
          "elapsed_sec", audit["elapsed_sec"],
          "emb_bytes", emb_size, "map_bytes", map_size)
    if not passed:
        for c in checks:
            if not c["passed"]:
                print("FAILED", c, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
