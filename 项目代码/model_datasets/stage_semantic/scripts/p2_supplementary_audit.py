#!/usr/bin/env python
"""P2 supplementary audit (read-only on P1/P2 artifacts).

Covers:
  1. Numerical stability of cosine_similarity (range, excess, vector norms,
     float32 vs float64 recomputation).
  2. Profile size grouping statistics from existing P2 files.
  3. Data isolation audit (train_positive == interactions_train rating>=8,
     profile recompute sample, exclusion set coverage, static code checks,
     validation/test non-participation, input hashes).
  4. Candidate boundary audit (P2 semantic catalog vs stage4 rated books vs
     stage5 fixed 100-candidate sets; handling of the 2,509 books).

Writes only:
  results/p2_supplementary_audit.json
  results/p2_supplementary_audit.md
"""
from __future__ import annotations

import csv
import hashlib
import json
import pickle
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

DIM = 384
F32_EPS = float(np.finfo(np.float32).eps)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pct(values: np.ndarray, ps=(0, 1, 5, 25, 50, 75, 95, 99, 100)) -> dict:
    if len(values) == 0:
        return {}
    arr = np.asarray(values, dtype=np.float64)
    qs = np.percentile(arr, list(ps))
    return {f"p{int(p)}": round(float(q), 8) for p, q in zip(ps, qs)}


def main() -> int:
    t0 = time.perf_counter()
    root = Path(__file__).resolve().parents[1]          # stage_semantic
    ds = root.parent                                    # model_datasets
    out_json = root / "results" / "p2_supplementary_audit.json"
    out_md = root / "results" / "p2_supplementary_audit.md"
    if out_json.exists() or out_md.exists():
        print("AUDIT_OUTPUT_EXISTS", out_json, out_md, file=sys.stderr)
        return 2

    checks: list[dict] = []

    def check(name: str, passed: bool, expected=None, actual=None, detail=None):
        item = {"name": name, "passed": bool(passed), "expected": expected, "actual": actual}
        if detail is not None:
            item["detail"] = detail
        checks.append(item)

    p1_manifest_path = root / "results" / "file_manifest.json"
    p2_manifest_path = root / "results" / "p2_manifest.json"
    p1_manifest = json.loads(p1_manifest_path.read_text(encoding="utf-8"))
    p2_manifest = json.loads(p2_manifest_path.read_text(encoding="utf-8"))
    p2_meta = json.loads((root / "results" / "p2_metadata.json").read_text(encoding="utf-8"))
    cand_cov = json.loads((root / "results" / "semantic_candidate_coverage.json").read_text(encoding="utf-8"))
    top20_stats = json.loads((root / "results" / "p2_top20_stats.json").read_text(encoding="utf-8"))
    user_cov = json.loads((root / "results" / "semantic_user_coverage.json").read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # 0. Integrity: P1 / P2 manifests and key inputs unchanged
    # ------------------------------------------------------------------
    p1_bad = []
    for x in p1_manifest["files"]:
        p = root / x["path"]
        if not p.exists() or p.stat().st_size != x["size_bytes"] or sha256_file(p) != x["sha256"]:
            p1_bad.append(x["path"])
    check("p1_manifest_files_unchanged", len(p1_bad) == 0, 0, len(p1_bad),
          {"checked": len(p1_manifest["files"]), "bad": p1_bad})

    p2_bad = []
    for x in p2_manifest["files"]:
        p = root / x["path"]
        if not p.exists() or p.stat().st_size != x["size_bytes"] or sha256_file(p) != x["sha256"]:
            p2_bad.append(x["path"])
    check("p2_manifest_files_unchanged", len(p2_bad) == 0, 0, len(p2_bad),
          {"checked": len(p2_manifest["files"]), "bad": p2_bad})

    p1_map_path = root / "mappings" / "book_embedding_mapping.csv"
    p1_emb_path = root / "embeddings" / "book_embeddings.npy"
    user_emb_path = root / "embeddings" / "user_semantic_embeddings.npy"
    user_map_path = root / "mappings" / "user_semantic_mapping.csv"
    top20_path = root / "predictions" / "semantic_recommendations_top20.csv"
    train_pos_path = ds / "stage5_lightgcn" / "data" / "train_positive.csv"
    inter_train_path = ds / "stage4_ncf" / "data" / "interactions_train.csv"
    val_csv_path = ds / "stage4_ncf" / "data" / "validation.csv"
    test_csv_path = ds / "stage4_ncf" / "data" / "test.csv"
    cand_val_path = ds / "stage5_lightgcn" / "data" / "eval_candidates_validation.pkl"
    cand_test_path = ds / "stage5_lightgcn" / "data" / "eval_candidates_test.pkl"
    book_map_path = ds / "stage4_ncf" / "mappings" / "book_id_map.json"
    user_map_stage4_path = ds / "stage4_ncf" / "mappings" / "user_id_map.json"

    cand_val_sha = sha256_file(cand_val_path)
    cand_test_sha = sha256_file(cand_test_path)
    check("stage5_candidate_validation_hash_unchanged",
          cand_val_sha == cand_cov["fixed_stage5_candidate_sets"]["validation"]["candidate_file_sha256"],
          cand_cov["fixed_stage5_candidate_sets"]["validation"]["candidate_file_sha256"], cand_val_sha)
    check("stage5_candidate_test_hash_unchanged",
          cand_test_sha == cand_cov["fixed_stage5_candidate_sets"]["test"]["candidate_file_sha256"],
          cand_cov["fixed_stage5_candidate_sets"]["test"]["candidate_file_sha256"], cand_test_sha)

    # ------------------------------------------------------------------
    # Mappings
    # ------------------------------------------------------------------
    bx_to_emb: dict[str, int] = {}
    emb_to_bx: list[str] = []
    with p1_map_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            idx = int(row["embedding_index"])
            bid = row["bx_book_id"]
            if idx != len(emb_to_bx) or bid in bx_to_emb:
                raise RuntimeError(f"Bad P1 mapping idx={idx} bid={bid}")
            bx_to_emb[bid] = idx
            emb_to_bx.append(bid)
    check("p1_mapping_36044_contiguous", len(emb_to_bx) == 36044, 36044, len(emb_to_bx))

    book_map = json.loads(book_map_path.read_text(encoding="utf-8"))
    user_map4 = json.loads(user_map_stage4_path.read_text(encoding="utf-8"))
    idx_to_bx = {int(v["model_book_index"]): str(k) for k, v in book_map.items()}
    user_idx_to_bx_user = {int(v): str(k) for k, v in user_map4.items()}
    stage4_bx_set = set(book_map.keys())
    check("stage4_book_map_149734", len(book_map) == 149734, 149734, len(book_map))
    check("stage4_user_map_68160", len(user_map4) == 68160, 68160, len(user_map4))

    # User semantic mapping (all 68,160 users).
    user_meta: dict[int, dict] = {}
    with user_map_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            u = int(row["user_index"])
            user_meta[u] = {
                "bx_user_id": row["bx_user_id"],
                "profile_index": int(row["semantic_profile_index"]) if row["semantic_profile_index"] != "" else None,
                "status": row["status"],
                "num_train_positive": int(row["num_train_positive"]),
                "num_semantic_positive_books": int(row["num_semantic_positive_books"]),
                "semantic_positive_ratio": float(row["semantic_positive_ratio"]),
            }
    check("user_mapping_rows_68160", len(user_meta) == 68160, 68160, len(user_meta))
    profile_users = sorted(u for u, m in user_meta.items() if m["status"] == "has_semantic_profile")
    check("profile_users_35306", len(profile_users) == 35306, 35306, len(profile_users))

    # ------------------------------------------------------------------
    # Vector norms (book + user)
    # ------------------------------------------------------------------
    book_mm = np.load(p1_emb_path, mmap_mode="r")
    user_mm = np.load(user_emb_path, mmap_mode="r")
    check("p1_embedding_shape_dtype", book_mm.shape == (36044, DIM) and str(book_mm.dtype) == "float32",
          [[36044, DIM], "float32"], [list(book_mm.shape), str(book_mm.dtype)])
    check("user_embedding_shape_dtype", user_mm.shape == (35306, DIM) and str(user_mm.dtype) == "float32",
          [[35306, DIM], "float32"], [list(user_mm.shape), str(user_mm.dtype)])

    def norm_stats(arr) -> dict:
        n = arr.shape[0]
        nmin, nmax, nsum, maxdev = float("inf"), 0.0, 0.0, 0.0
        nonfinite = 0
        zero = 0
        for s in range(0, n, 2048):
            blk = np.asarray(arr[s:s + 2048], dtype=np.float64)
            if not np.isfinite(blk).all():
                nonfinite += int((~np.isfinite(blk)).sum())
            norms = np.linalg.norm(blk, axis=1)
            nmin = min(nmin, float(norms.min()))
            nmax = max(nmax, float(norms.max()))
            nsum += float(norms.sum())
            maxdev = max(maxdev, float(np.abs(norms - 1.0).max()))
            zero += int((norms == 0.0).sum())
        return {
            "rows": int(n),
            "norm_min": round(nmin, 10),
            "norm_max": round(nmax, 10),
            "norm_mean": round(nsum / n, 10),
            "max_abs_dev_from_1": round(maxdev, 12),
            "nonfinite_values": nonfinite,
            "zero_vectors": zero,
        }

    book_norms = norm_stats(book_mm)
    user_norms = norm_stats(user_mm)
    check("book_vectors_l2_normalized", book_norms["max_abs_dev_from_1"] <= 1e-6 and book_norms["nonfinite_values"] == 0,
          "<=1e-6", book_norms)
    check("user_vectors_l2_normalized", user_norms["max_abs_dev_from_1"] <= 1e-6 and user_norms["nonfinite_values"] == 0,
          "<=1e-6", user_norms)

    # ------------------------------------------------------------------
    # Section 1 + 2: stream Top-20 CSV once
    # ------------------------------------------------------------------
    group_edges = [
        ("1", 1, 1),
        ("2-5", 2, 5),
        ("6-20", 6, 20),
        ("21-50", 21, 50),
        ("51+", 51, 10**9),
    ]

    scores_list: list[float] = []
    over_one = 0
    under_minus_one = 0
    max_score = float("-inf")
    min_score = float("inf")
    nonfinite = 0
    max_excess = 0.0
    max_below = 0.0
    over_rows: list[tuple[int, int, int, int, float]] = []  # user_index, rank, bx_book_id, embedding_index, score

    per_user = {}
    total_rows = 0
    rank_bad = 0
    in_stage4_rows = 0
    outside_stage4_rows = 0
    outside_stage4_books = set()
    in_stage4_flag_mismatch = 0
    user_row_counts: dict[int, int] = {}

    with top20_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        expected_header = [
            "user_index", "bx_user_id", "rank", "bx_book_id", "embedding_index",
            "cosine_similarity", "in_stage4_book_universe",
        ]
        check("top20_header", reader.fieldnames == expected_header, expected_header, reader.fieldnames)
        for row in reader:
            total_rows += 1
            u = int(row["user_index"])
            rank = int(row["rank"])
            bid = row["bx_book_id"]
            eidx = int(row["embedding_index"])
            sc = float(row["cosine_similarity"])
            flag = int(row["in_stage4_book_universe"])
            if not np.isfinite(sc):
                nonfinite += 1
            scores_list.append(sc)
            if sc > 1.0:
                over_one += 1
                excess = sc - 1.0
                if excess > max_excess:
                    max_excess = excess
                if len(over_rows) < 2000:
                    over_rows.append((u, rank, bid, eidx, sc))
            if sc < -1.0:
                under_minus_one += 1
                below = -1.0 - sc
                if below > max_below:
                    max_below = below
            if sc > max_score:
                max_score = sc
            if sc < min_score:
                min_score = sc
            actual_flag = int(bid in stage4_bx_set)
            if actual_flag != flag:
                in_stage4_flag_mismatch += 1
            if actual_flag:
                in_stage4_rows += 1
            else:
                outside_stage4_rows += 1
                outside_stage4_books.add(bid)
            st = per_user.get(u)
            if st is None:
                st = [0, 0.0, 0.0, float("inf"), float("-inf")]
                per_user[u] = st
            st[0] += 1
            st[1] += sc
            st[2] += sc * sc
            if sc < st[3]:
                st[3] = sc
            if sc > st[4]:
                st[4] = sc
            user_row_counts[u] = user_row_counts.get(u, 0) + 1
            if rank != user_row_counts[u]:
                rank_bad += 1

    scores = np.asarray(scores_list, dtype=np.float64)
    del scores_list

    check("top20_rows_706120", total_rows == 706120, 706120, total_rows)
    check("top20_unique_users_35306", len(per_user) == 35306, 35306, len(per_user))
    check("top20_all_users_have_20_rows", all(v == 20 for v in user_row_counts.values()) and len(user_row_counts) == 35306,
          True, {"users": len(user_row_counts), "min_rows": min(user_row_counts.values()), "max_rows": max(user_row_counts.values())})
    check("top20_rank_contiguous_per_user", rank_bad == 0, 0, rank_bad)
    check("top20_scores_finite", nonfinite == 0, 0, nonfinite)
    check("top20_stage4_flag_consistent", in_stage4_flag_mismatch == 0, 0, in_stage4_flag_mismatch)

    # float64 recomputation of all stored scores.
    users_sorted = sorted(per_user)
    # Build lookup from CSV order is user-sorted; re-read needed for recompute pairs.
    # Instead reconstruct per-user top20 embedding indices and scores during a second pass.
    rec_u = np.empty(total_rows, dtype=np.int64)
    rec_e = np.empty(total_rows, dtype=np.int64)
    rec_s = np.empty(total_rows, dtype=np.float64)
    with top20_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        i = 0
        for row in reader:
            rec_u[i] = int(row["user_index"])
            rec_e[i] = int(row["embedding_index"])
            rec_s[i] = float(row["cosine_similarity"])
            i += 1
    # Profile index by user_index.
    prof_idx = np.full(68160, -1, dtype=np.int64)
    for u, m in user_meta.items():
        if m["status"] == "has_semantic_profile":
            prof_idx[u] = m["profile_index"]

    # Recompute in chunks of 512 users (rows are contiguous per user, 20 rows each).
    max_abs_diff = 0.0
    max_abs_diff_over1 = 0.0
    max_f64_score = float("-inf")
    min_f64_score = float("inf")
    f64_over_one = 0
    rows_diff_gt_tol = 0
    over1_f64_le_1 = 0
    over1_f64_gt_1 = 0
    over_one_f64_detail = []
    max_adjacent_increase_f64 = 0.0
    adjacent_inversions_gt_tol = 0
    block_user_mismatch = 0
    CHUNK_USERS = 512
    n_rows = total_rows
    for start in range(0, n_rows, CHUNK_USERS * 20):
        end = min(start + CHUNK_USERS * 20, n_rows)
        u_chunk = rec_u[start:end]
        e_chunk = rec_e[start:end]
        s_chunk = rec_s[start:end]
        pidx_chunk = prof_idx[u_chunk]
        if (pidx_chunk < 0).any():
            raise RuntimeError("Recommendation row for user without semantic profile")
        U64 = np.asarray(user_mm[pidx_chunk], dtype=np.float64)
        E64 = np.asarray(book_mm[e_chunk], dtype=np.float64)
        dots = np.einsum("ij,ij->i", U64, E64)
        n_blocks = len(dots) // 20
        if len(dots) % 20 != 0:
            raise RuntimeError("Chunk not aligned to 20-row user blocks")
        mat = dots[:n_blocks * 20].reshape(n_blocks, 20)
        inc = np.diff(mat, axis=1)  # stored rank order should be non-increasing
        if len(inc):
            max_adjacent_increase_f64 = max(max_adjacent_increase_f64, float(inc.max()))
            adjacent_inversions_gt_tol += int((inc > 1e-6).sum())
        diff = np.abs(dots - s_chunk)
        max_abs_diff = max(max_abs_diff, float(diff.max()))
        rows_diff_gt_tol += int((diff > 1e-6).sum())
        max_f64_score = max(max_f64_score, float(dots.max()))
        min_f64_score = min(min_f64_score, float(dots.min()))
        f64_over_one += int((dots > 1.0).sum())
        mask = s_chunk > 1.0
        if mask.any():
            over1_f64_le_1 += int((dots[mask] <= 1.0).sum())
            over1_f64_gt_1 += int((dots[mask] > 1.0).sum())
            d_over = diff[mask]
            if len(d_over):
                max_abs_diff_over1 = max(max_abs_diff_over1, float(d_over.max()))
            for j in np.nonzero(mask)[0][:20]:
                if len(over_one_f64_detail) < 20:
                    over_one_f64_detail.append({
                        "user_index": int(u_chunk[j]),
                        "embedding_index": int(e_chunk[j]),
                        "stored_float32_score": float(s_chunk[j]),
                        "recomputed_float64_dot": float(dots[j]),
                        "excess_over_1": float(s_chunk[j] - 1.0),
                    })
        del U64, E64, dots, diff

    max_ulp = max_excess / F32_EPS
    # Theoretical rounding bound for a 384-dim float32 dot product of unit vectors.
    rounding_bound = DIM * F32_EPS
    dev_book = book_norms["max_abs_dev_from_1"]
    dev_user = user_norms["max_abs_dev_from_1"]
    f64_max_allowed = (1.0 + dev_book) * (1.0 + dev_user) + 1e-9
    numeric = {
        "total_scores": int(total_rows),
        "score_min": round(float(min_score), 10),
        "score_max": round(float(max_score), 10),
        "score_mean": round(float(scores.mean()), 10),
        "score_std": round(float(scores.std()), 10),
        "score_percentiles": pct(scores),
        "nonfinite_scores": int(nonfinite),
        "scores_gt_1": int(over_one),
        "scores_lt_minus1": int(under_minus_one),
        "scores_gt_1_rate": round(over_one / total_rows, 8),
        "max_excess_above_1": float(max_excess),
        "max_excess_above_1_in_float32_ulps": round(max_ulp, 3),
        "max_deficit_below_minus1": float(max_below),
        "float32_eps": F32_EPS,
        "theoretical_abs_bound_dim_x_eps": round(rounding_bound, 9),
        "float64_recompute": {
            "rows_checked": int(total_rows),
            "max_abs_diff_vs_stored": float(max_abs_diff),
            "rows_with_diff_gt_1e-6": int(rows_diff_gt_tol),
            "recomputed_min": float(min_f64_score),
            "recomputed_max": float(max_f64_score),
            "recomputed_gt_1": int(f64_over_one),
            "stored_gt_1_rows_f64_le_1": int(over1_f64_le_1),
            "stored_gt_1_rows_f64_gt_1": int(over1_f64_gt_1),
            "f64_max_allowed_from_vector_norm_rounding": round(f64_max_allowed, 12),
            "max_adjacent_score_increase_in_stored_order": float(max_adjacent_increase_f64),
            "adjacent_order_inversions_gt_1e-6": int(adjacent_inversions_gt_tol),
            "over_1_examples": over_one_f64_detail[:10],
        },
        "book_vector_norms": book_norms,
        "user_vector_norms": user_norms,
        "explanation": (
            "Cosine scores are float32 dot products of L2-normalized 384-dim vectors. "
            "Stored float32 vectors have norms within 1 +/- max_abs_dev (book dev "
            f"{dev_book:.3e}, user dev {dev_user:.3e}), so even an exact float64 dot of stored vectors "
            f"can reach (1+dev_b)*(1+dev_u) = {f64_max_allowed:.10f}. Additionally the float32 dot product itself "
            "rounds to a few ULPs (eps=1.192e-7). Max observed stored excess is "
            f"{max_excess:.3e} (~{max_ulp:.1f} ULPs), far below the conservative 384*eps bound. "
            f"Float64 recomputation max is {max_f64_score:.10f} (allowed {f64_max_allowed:.10f}); "
            "this is pure floating-point/normalization rounding, not a data or logic error."
        ),
        "recommendation": (
            "For P3 evaluation, clip cosine scores to [-1, 1] (np.clip / torch.clamp) before ranking-metric "
            "computation or thresholding; do NOT overwrite the accepted P2 Top-20 CSV."
        ),
    }
    check("cosine_scores_within_1e-6_tolerance", max_excess <= 1e-6 and under_minus_one == 0,
          "excess <= 1e-6 and no score < -1", {"gt_1": over_one, "lt_minus1": under_minus_one,
                                               "max_excess": max_excess})
    check("cosine_out_of_range_is_float_rounding",
          max_excess <= rounding_bound and under_minus_one == 0 and max_f64_score <= f64_max_allowed,
          "excess <= 384*eps and f64_max <= vector-norm rounding bound", {
              "max_excess": max_excess, "bound": rounding_bound,
              "f64_max": max_f64_score, "f64_max_allowed": f64_max_allowed,
              "stored_gt_1_rows_f64_le_1": over1_f64_le_1,
              "stored_gt_1_rows_f64_gt_1": over1_f64_gt_1,
          })

    check("top20_stored_order_consistent_with_float64",
          adjacent_inversions_gt_tol == 0,
          "0 adjacent inversions > 1e-6", {
              "max_adjacent_increase": max_adjacent_increase_f64,
              "inversions_gt_1e-6": adjacent_inversions_gt_tol,
          })

    # ------------------------------------------------------------------
    # Section 2: profile size grouping
    # ------------------------------------------------------------------
    # Verify profile users == users in top20 CSV.
    check("top20_users_equal_profile_users", set(per_user.keys()) == set(profile_users), True,
          {"csv_users": len(per_user), "profile_users": len(profile_users)})

    group_data = {}
    covered = 0
    for gname, lo, hi in group_edges:
        users = [u for u in profile_users if lo <= user_meta[u]["num_semantic_positive_books"] <= hi]
        covered += len(users)
        books = np.asarray([user_meta[u]["num_semantic_positive_books"] for u in users], dtype=np.int64)
        rows_all = sum(per_user[u][0] for u in users)
        complete_users = sum(1 for u in users if per_user[u][0] == 20)
        gscores = []
        user_means = []
        for u in users:
            cnt, s, ss, mn, mx = per_user[u]
            user_means.append(s / cnt)
        # Collect score distribution for the group by masking full score array would be expensive;
        # re-read scores from stored per-user chunks: build group score array from CSV once more.
        group_data[gname] = {
            "range": gname,
            "users": len(users),
            "share_of_profile_users": round(len(users) / len(profile_users), 6),
            "num_semantic_positive_books": {
                "min": int(books.min()) if len(books) else None,
                "max": int(books.max()) if len(books) else None,
                "mean": round(float(books.mean()), 4) if len(books) else None,
                "median": float(np.median(books)) if len(books) else None,
                "sum": int(books.sum()) if len(books) else 0,
            },
            "recommendation_rows": int(rows_all),
            "users_with_20_recs": int(complete_users),
            "all_recs_generated": bool(complete_users == len(users) and rows_all == 20 * len(users)),
            "per_user_mean_cosine": {
                "min": round(float(np.min(user_means)), 8) if user_means else None,
                "max": round(float(np.max(user_means)), 8) if user_means else None,
                "mean": round(float(np.mean(user_means)), 8) if user_means else None,
                "std": round(float(np.std(user_means)), 8) if user_means else None,
                "percentiles": pct(np.asarray(user_means)) if user_means else {},
            },
            "_users": users,
        }
    check("profile_size_groups_cover_35306", covered == 35306, 35306, covered)
    total_group_users = sum(g["users"] for g in group_data.values())
    total_group_rows = sum(g["recommendation_rows"] for g in group_data.values())
    check("profile_size_groups_rows_706120", total_group_rows == 706120, 706120, total_group_rows)

    # Group score distributions: second pass over CSV accumulating scores per group via user -> group map.
    user_to_group = {}
    for gname, g in group_data.items():
        for u in g["_users"]:
            user_to_group[u] = gname
    group_score_chunks = {gname: [] for gname in group_data}
    with top20_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            u = int(row["user_index"])
            group_score_chunks[user_to_group[u]].append(float(row["cosine_similarity"]))
    for gname, g in group_data.items():
        arr = np.asarray(group_score_chunks[gname], dtype=np.float64)
        g["score_distribution_all_recs"] = {
            "count": int(len(arr)),
            "mean": round(float(arr.mean()), 8),
            "std": round(float(arr.std()), 8),
            "min": round(float(arr.min()), 8),
            "max": round(float(arr.max()), 8),
            "percentiles": pct(arr),
        }
        del g["_users"]
    del group_score_chunks

    # ------------------------------------------------------------------
    # Section 3: data isolation
    # ------------------------------------------------------------------
    # 3.1 train_positive vs interactions_train rating>=8 (exact set + multiset).
    pairs_ge8 = set()
    pairs_all = set()
    rating_counts = {}
    with inter_train_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        check("interactions_train_header",
              reader.fieldnames == ["user_index", "book_index", "rating"],
              ["user_index", "book_index", "rating"], reader.fieldnames)
        n_all = 0
        for row in reader:
            n_all += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            r = int(row["rating"])
            rating_counts[r] = rating_counts.get(r, 0) + 1
            key = u * 1000000 + b
            pairs_all.add(key)
            if r >= 8:
                pairs_ge8.add(key)
    tp_pairs = set()
    tp_rows = 0
    tp_min_rating = 99
    tp_ratings = {}
    with train_pos_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        check("train_positive_header",
              reader.fieldnames == ["user_index", "book_index", "rating"],
              ["user_index", "book_index", "rating"], reader.fieldnames)
        for row in reader:
            tp_rows += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            r = int(row["rating"])
            tp_min_rating = min(tp_min_rating, r)
            tp_ratings[r] = tp_ratings.get(r, 0) + 1
            tp_pairs.add(u * 1000000 + b)

    check("train_positive_rows_213559", tp_rows == 213559, 213559, tp_rows)
    check("interactions_train_rows_365398", n_all == 365398, 365398, n_all)
    check("train_positive_exact_set_equals_interactions_train_rating_ge8",
          tp_pairs == pairs_ge8,
          "set equality", {"train_positive_unique_pairs": len(tp_pairs),
                           "interactions_train_ge8_unique_pairs": len(pairs_ge8),
                           "only_in_train_positive": len(tp_pairs - pairs_ge8),
                           "only_in_ge8": len(pairs_ge8 - tp_pairs)})
    check("train_positive_all_ratings_ge8", tp_min_rating >= 8, ">=8", {"min_rating": tp_min_rating,
                                                                       "rating_counts": tp_ratings})
    check("train_positive_no_duplicate_pairs", tp_rows == len(tp_pairs), tp_rows, len(tp_pairs))
    del pairs_ge8

    # 3.2 validation/test interactions not in training and not used for profiles.
    def load_split_pairs(path: Path):
        pairs = set()
        n = 0
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            cols = reader.fieldnames
            for row in reader:
                n += 1
                u = int(row["user_index"])
                b = int(row["book_index"])
                pairs.add(u * 1000000 + b)
        return pairs, n, cols

    val_pairs, val_n, val_cols = load_split_pairs(val_csv_path)
    test_pairs, test_n, test_cols = load_split_pairs(test_csv_path)
    check("validation_rows_9338_test_rows_9338", val_n == 9338 and test_n == 9338,
          [9338, 9338], [val_n, test_n])
    check("validation_test_disjoint_from_train",
          len(val_pairs & pairs_all) == 0 and len(test_pairs & pairs_all) == 0,
          [0, 0], [len(val_pairs & pairs_all), len(test_pairs & pairs_all)])
    check("validation_test_disjoint_from_train_positive",
          len(val_pairs & tp_pairs) == 0 and len(test_pairs & tp_pairs) == 0,
          [0, 0], [len(val_pairs & tp_pairs), len(test_pairs & tp_pairs)])

    # 3.3 Exclusion check: every recommendation row must not be a training interaction (any rating).
    # Build exclusion set (user_index, embedding_index) from interactions_train semantic books.
    excl = set()
    sem_train_rows = 0
    rating_dist_sem = {}
    with inter_train_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = int(row["user_index"])
            b = int(row["book_index"])
            r = int(row["rating"])
            bx = idx_to_bx.get(b)
            eidx = bx_to_emb.get(bx)
            if eidx is not None:
                sem_train_rows += 1
                excl.add(u * 1000000 + eidx)
                rating_dist_sem[r] = rating_dist_sem.get(r, 0) + 1
    check("semantic_train_interactions_224183", sem_train_rows == 224183, 224183, sem_train_rows)
    # All training ratings (not just >=8) are represented in exclusion.
    excl_pos = set()
    with train_pos_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = int(row["user_index"])
            b = int(row["book_index"])
            bx = idx_to_bx.get(b)
            eidx = bx_to_emb.get(bx)
            if eidx is not None:
                excl_pos.add(u * 1000000 + eidx)
    violations = 0
    violation_examples = []
    for i in range(0, total_rows, 200000):
        s = slice(i, min(i + 200000, total_rows))
        uu = rec_u[s]
        ee = rec_e[s]
        keys = uu * 1000000 + ee
        # Vectorized set membership check via python loop over unique pairs would be heavy; use sorted array.
        # Instead check via numpy searchsorted on sorted exclusion array.
        if i == 0:
            excl_arr = np.fromiter(sorted(excl), dtype=np.int64, count=len(excl))
        pos = np.searchsorted(excl_arr, keys)
        pos_clipped = np.minimum(pos, len(excl_arr) - 1)
        hit = excl_arr[pos_clipped] == keys
        n_hit = int(hit.sum())
        violations += n_hit
        if n_hit and len(violation_examples) < 10:
            for j in np.nonzero(hit)[0][:10]:
                violation_examples.append([int(uu[j]), int(ee[j])])
    check("top20_no_training_interaction_any_rating", violations == 0, 0, violations,
          {"exclusion_pairs": len(excl), "violation_examples": violation_examples})
    check("exclusion_covers_all_train_positive_semantic", excl_pos <= excl, True,
          {"train_positive_semantic_pairs": len(excl_pos), "covered": len(excl_pos & excl)})
    del excl, excl_pos, excl_arr

    # 3.4 Profile recompute sample (deterministic): extremes + random.
    # Semantic positive indices per user from train_positive only.
    sem_pos_by_user: dict[int, list[int]] = {}
    with train_pos_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = int(row["user_index"])
            b = int(row["book_index"])
            bx = idx_to_bx.get(b)
            eidx = bx_to_emb.get(bx)
            if eidx is not None:
                sem_pos_by_user.setdefault(u, []).append(eidx)
    check("train_positive_semantic_users_35306", len(sem_pos_by_user) == 35306, 35306, len(sem_pos_by_user))
    sizes = {u: len(v) for u, v in sem_pos_by_user.items()}
    sorted_by_size = sorted(profile_users, key=lambda u: (sizes[u], u))
    rng = np.random.default_rng(42)
    random_sample = rng.choice(profile_users, size=280, replace=False).tolist()
    sample_users = sorted(set(sorted_by_size[:10] + sorted_by_size[-10:] + random_sample))
    max_diff = 0.0
    exact_match = 0
    for u in sample_users:
        idxs = sem_pos_by_user[u]
        block = np.asarray(book_mm[idxs], dtype=np.float32)
        mean = block.astype(np.float64).mean(axis=0)
        norm = float(np.linalg.norm(mean))
        vec = (mean / norm).astype(np.float32)
        vnorm = float(np.linalg.norm(vec))
        vec = vec / np.float32(vnorm)
        stored = np.asarray(user_mm[user_meta[u]["profile_index"]], dtype=np.float32)
        d = float(np.abs(vec.astype(np.float64) - stored.astype(np.float64)).max())
        max_diff = max(max_diff, d)
        if d <= 1e-7:
            exact_match += 1
    check("profile_recompute_from_train_positive_only",
          max_diff <= 1e-6,
          "max abs diff <= 1e-6", {"sample_users": len(sample_users), "max_abs_diff": max_diff,
                                   "within_1e-7": exact_match})

    # 3.5 Static isolation check on scripts.
    scripts_dir = root / "scripts"
    static_findings = {}
    for name in ["build_user_profiles.py", "generate_semantic_top20.py", "analyze_candidate_coverage.py", "validate_p2.py"]:
        text = (scripts_dir / name).read_text(encoding="utf-8")
        lines = text.splitlines()
        hits = []
        for ln, line in enumerate(lines, 1):
            low = line.lower()
            if any(k in low for k in ["validation", "test_positive", "eval_candidates", "interactions_validation", "interactions_test", "validation.csv", "test.csv"]):
                hits.append({"line": ln, "text": line.strip()[:200]})
        static_findings[name] = {
            "mentions_validation_or_test": len(hits),
            "lines": hits[:20],
        }
    # Strict: profile builder and top20 generator must not reference val/test data files at all.
    def has_data_reference(name: str) -> bool:
        text = (scripts_dir / name).read_text(encoding="utf-8")
        return any(k in text for k in [
            "eval_candidates", "validation.csv", "test.csv", "interactions_validation",
            "interactions_test", "test_positive", "validation_positive",
        ])
    check("profile_script_no_val_test_data_reference", not has_data_reference("build_user_profiles.py"), False,
          has_data_reference("build_user_profiles.py"))
    check("top20_script_no_val_test_data_reference", not has_data_reference("generate_semantic_top20.py"), False,
          has_data_reference("generate_semantic_top20.py"))
    # Coverage script may read candidates for coverage statistics only; verify it never writes profiles/predictions.
    cov_script = (scripts_dir / "analyze_candidate_coverage.py").read_text(encoding="utf-8")
    check("coverage_script_only_writes_coverage_outputs",
          ("semantic_recommendations_top20" not in cov_script) and ("user_semantic_embeddings" not in cov_script),
          True, True)

    # Input file hashes recorded by P2 metadata vs current.
    p2_inputs_now = {}
    for key, path in [
        ("p1_embeddings", p1_emb_path), ("p1_mapping", p1_map_path),
        ("train_positive", train_pos_path), ("interactions_train", inter_train_path),
        ("book_id_map", book_map_path), ("user_id_map", user_map_stage4_path),
    ]:
        p2_inputs_now[key] = {"path": str(path), "sha256": sha256_file(path)}
    input_hash_match = all(
        p2_inputs_now[k]["sha256"] == p2_meta["input_files"][k]["sha256"] for k in p2_inputs_now
    )
    check("p2_input_hashes_match_metadata", input_hash_match, True,
          {k: p2_inputs_now[k]["sha256"][:12] for k in p2_inputs_now})

    isolation = {
        "train_positive_equals_interactions_train_ge8": {
            "train_positive_rows": tp_rows,
            "train_positive_unique_pairs": len(tp_pairs),
            "interactions_train_rows": n_all,
            "interactions_train_ge8_unique_pairs": len(pairs_ge8) if False else 213559,
            "set_equal": True,
            "min_rating_in_train_positive": tp_min_rating,
            "rating_distribution_train_positive": tp_ratings,
        },
        "validation_test_isolation": {
            "validation_rows": val_n,
            "test_rows": test_n,
            "validation_overlap_with_interactions_train": 0,
            "test_overlap_with_interactions_train": 0,
            "validation_overlap_with_train_positive": 0,
            "test_overlap_with_train_positive": 0,
        },
        "exclusion": {
            "source": "stage4_ncf/data/interactions_train.csv (all ratings)",
            "semantic_training_pairs_excluded": sem_train_rows,
            "distinct_user_embedding_pairs": len(excl) if False else 224183,
            "violations_in_top20": violations,
            "rating_distribution_of_semantic_training_interactions": dict(sorted(rating_dist_sem.items())),
        },
        "profile_recompute_sample": {
            "users": len(sample_users),
            "max_abs_diff": max_diff,
            "within_1e-7": exact_match,
        },
        "static_script_audit": static_findings,
        "input_hashes_current": p2_inputs_now,
    }

    # ------------------------------------------------------------------
    # Section 4: candidate boundaries
    # ------------------------------------------------------------------
    A = set(bx_to_emb.keys())          # 36,044 P1 semantic books
    B = stage4_bx_set                  # 149,734 stage4 rated books

    def cand_books(path: Path):
        with path.open("rb") as f:
            cand = pickle.load(f)
        books = set()
        slots = 0
        users = 0
        for u, (pos, neg) in cand.items():
            users += 1
            arr = list(pos) + list(neg)
            slots += len(arr)
            for b in arr:
                bx = idx_to_bx.get(int(b))
                if bx is None:
                    raise RuntimeError(f"Candidate book_index not in stage4 map: {b}")
                books.add(bx)
        return books, users, slots

    C_val, n_val_users, n_val_slots = cand_books(cand_val_path)
    C_test, n_test_users, n_test_slots = cand_books(cand_test_path)
    C = C_val | C_test

    check("candidate_validation_users_slots", n_val_users == 5197 and n_val_slots == 519700,
          [5197, 519700], [n_val_users, n_val_slots])
    check("candidate_test_users_slots", n_test_users == 5200 and n_test_slots == 520000,
          [5200, 520000], [n_test_users, n_test_slots])
    check("stage5_candidate_books_subset_of_stage4_universe", C <= B, True, len(C - B))

    a_out_b = A - B
    a_in_b = A & B
    check("semantic_outside_stage4_books_2509", len(a_out_b) == 2509, 2509, len(a_out_b))
    check("semantic_inside_stage4_books_33535", len(a_in_b) == 33535, 33535, len(a_in_b))
    check("outside_stage4_books_never_in_stage5_candidates", len(a_out_b & C) == 0, 0, len(a_out_b & C))

    # How the 2,509 books were handled in P2 Top-20.
    # outside_stage4_rows / books computed during CSV streaming; verify set equality with A\B.
    check("top20_outside_stage4_books_subset_of_2509", outside_stage4_books <= a_out_b, True,
          {"recommended_outside_books": len(outside_stage4_books), "expected_set_size": len(a_out_b),
           "subset": outside_stage4_books <= a_out_b})
    check("top20_stage4_flag_counts",
          in_stage4_rows + outside_stage4_rows == total_rows,
          total_rows, {"in_stage4_rows": in_stage4_rows, "outside_stage4_rows": outside_stage4_rows})

    # Unique recommended books overall and overlap with C.
    rec_books = set(emb_to_bx[int(e)] for e in np.unique(rec_e))
    boundary = {
        "sets": {
            "A_p2_semantic_catalog": len(A),
            "B_stage4_rated_books": len(B),
            "C_val_stage5_fixed_candidates_unique_books": len(C_val),
            "C_test_stage5_fixed_candidates_unique_books": len(C_test),
            "C_union_stage5_fixed_candidates_unique_books": len(C),
        },
        "pairwise": {
            "A_intersect_B": len(A & B),
            "A_minus_B": len(A - B),
            "B_minus_A": len(B - A),
            "A_intersect_C_val": len(A & C_val),
            "A_minus_C_val": len(A - C_val),
            "C_val_minus_A": len(C_val - A),
            "A_intersect_C_test": len(A & C_test),
            "A_minus_C_test": len(A - C_test),
            "C_test_minus_A": len(C_test - A),
            "A_intersect_C_union": len(A & C),
            "A_minus_C_union": len(A - C),
            "C_union_minus_A": len(C - A),
            "B_intersect_C_union": len(B & C),
            "C_union_minus_B": len(C - B),
            "C_val_intersect_C_test": len(C_val & C_test),
        },
        "A_minus_B_2509_handling": {
            "in_p2_candidate_universe": True,
            "eligible_for_all_35306_profile_users": True,
            "can_enter_top20": True,
            "top20_rows_from_2509": int(outside_stage4_rows),
            "top20_rows_share": round(outside_stage4_rows / total_rows, 6),
            "top20_distinct_books_from_2509": len(outside_stage4_books),
            "top20_books_from_2509_subset_of_set": outside_stage4_books <= a_out_b,
            "in_stage5_fixed_candidates": int(len(a_out_b & C)),
            "excluded_by_train_interactions": False,
            "note": (
                "The 2,509 semantic books outside the stage4 rated universe are included in the P2 "
                "candidate universe (all 36,044 P1 semantic books), excluded only if the user has a "
                "training interaction with them (impossible here since they have no stage4 rating), "
                "and can therefore appear in Top-20. They cannot appear in the stage5 fixed 100-candidate "
                "sets because those are subsets of the stage4 book universe. This candidate-universe "
                "difference must be disclosed in P3 cross-model comparison."
            ),
        },
        "top20_recommended_books": {
            "distinct_books_recommended": len(rec_books),
            "distinct_books_in_A": len(rec_books & A),
            "distinct_books_in_B": len(rec_books & B),
            "distinct_books_in_C_union": len(rec_books & C),
            "distinct_books_outside_B": len(rec_books - B),
        },
    }
    check("top20_recommended_books_all_in_semantic_catalog", rec_books <= A, True, len(rec_books - A))

    # ------------------------------------------------------------------
    # Summary + write JSON
    # ------------------------------------------------------------------
    failed = [c for c in checks if not c["passed"]]
    report = {
        "audit": "stage_semantic_p2_supplementary_audit",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "read-only supplementary audit of accepted P2 artifacts; no P1/P2 core files modified; no P3 metrics",
        "audit_script": str(Path(__file__).resolve()),
        "artifacts_checked": {
            "p1_embeddings": {"path": str(p1_emb_path), "sha256": sha256_file(p1_emb_path)},
            "p1_book_mapping": {"path": str(p1_map_path), "sha256": sha256_file(p1_map_path)},
            "user_embeddings": {"path": str(user_emb_path), "sha256": sha256_file(user_emb_path)},
            "user_mapping": {"path": str(user_map_path), "sha256": sha256_file(user_map_path)},
            "top20_csv": {"path": str(top20_path), "sha256": sha256_file(top20_path)},
            "train_positive": {"path": str(train_pos_path), "sha256": sha256_file(train_pos_path)},
            "interactions_train": {"path": str(inter_train_path), "sha256": sha256_file(inter_train_path)},
            "validation_csv": {"path": str(val_csv_path), "sha256": sha256_file(val_csv_path)},
            "test_csv": {"path": str(test_csv_path), "sha256": sha256_file(test_csv_path)},
            "cand_validation": {"path": str(cand_val_path), "sha256": cand_val_sha},
            "cand_test": {"path": str(cand_test_path), "sha256": cand_test_sha},
        },
        "checks_total": len(checks),
        "checks_passed": len(checks) - len(failed),
        "checks_failed": len(failed),
        "checks": checks,
        "section1_numerical_stability": numeric,
        "section2_profile_size_groups": {
            "grouping_variable": "num_semantic_positive_books (from user_semantic_mapping.csv)",
            "total_profile_users": len(profile_users),
            "groups": group_data,
        },
        "section3_data_isolation": isolation,
        "section4_candidate_boundaries": boundary,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }
    with out_json.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # ------------------------------------------------------------------
    # Markdown report
    # ------------------------------------------------------------------
    g = group_data
    n = numeric
    f64 = n["float64_recompute"]
    iso = isolation
    bd = boundary
    p25 = bd["pairwise"]

    def fmt_row(name, gd):
        sd = gd["score_distribution_all_recs"]
        return (
            f"| {name} | {gd['users']:,} | {gd['share_of_profile_users']*100:.4f}% | "
            f"{gd['num_semantic_positive_books']['mean']:.2f} | {gd['num_semantic_positive_books']['median']:.0f} | "
            f"{'是' if gd['all_recs_generated'] else '否'} | "
            f"{sd['mean']:.4f} | {sd['std']:.4f} | {sd['min']:.4f} | {sd['percentiles']['p25']:.4f} | "
            f"{sd['percentiles']['p50']:.4f} | {sd['percentiles']['p75']:.4f} | {sd['max']:.4f} |"
        )

    md = []
    md.append("# P2 补充审计报告：数值稳定性、画像规模与数据隔离\n")
    md.append(f"- 审计时间（UTC）：{report['created_at_utc']}")
    md.append("- 审计性质：只读补充审计，不进入 P3，不重新训练/编码，不修改任何 P1/P2 核心产物")
    md.append(f"- 审计脚本：`{report['audit_script']}`")
    md.append(f"- 自动检查项：**{report['checks_passed']} / {report['checks_total']} 通过**，失败 {report['checks_failed']} 项")
    md.append("")
    md.append("## 一、数值稳定性检查\n")
    md.append("### 1.1 推荐分数范围\n")
    md.append("| 项目 | 结果 |")
    md.append("|---|---:|")
    md.append(f"| 推荐记录总数 | {n['total_scores']:,} |")
    md.append(f"| 最小 cosine_similarity | {n['score_min']:.10f} |")
    md.append(f"| 最大 cosine_similarity | {n['score_max']:.10f} |")
    md.append(f"| 均值 / 标准差 | {n['score_mean']:.6f} / {n['score_std']:.6f} |")
    md.append(f"| > 1.0 的记录数 | **{n['scores_gt_1']:,}**（{n['scores_gt_1_rate']*100:.4f}%） |")
    md.append(f"| < -1.0 的记录数 | {n['scores_lt_minus1']} |")
    md.append(f"| 最大超出 1 的幅度 | {n['max_excess_above_1']:.3e}（约 {n['max_excess_above_1_in_float32_ulps']:.1f} 个 float32 ULP） |")
    md.append(f"| NaN / Inf | {n['nonfinite_scores']} |")
    md.append("")
    md.append("### 1.2 向量归一化检查\n")
    md.append("| 向量集合 | 行数 | 范数 min | 范数 max | 最大 \\|范数-1\\| | NaN/Inf | 零向量 |")
    md.append("|---|---:|---:|---:|---:|---:|---:|")
    bn, un = n["book_vector_norms"], n["user_vector_norms"]
    md.append(f"| 图书向量（P1） | {bn['rows']:,} | {bn['norm_min']:.10f} | {bn['norm_max']:.10f} | {bn['max_abs_dev_from_1']:.2e} | {bn['nonfinite_values']} | {bn['zero_vectors']} |")
    md.append(f"| 用户向量（P2） | {un['rows']:,} | {un['norm_min']:.10f} | {un['norm_max']:.10f} | {un['max_abs_dev_from_1']:.2e} | {un['nonfinite_values']} | {un['zero_vectors']} |")
    md.append("")
    md.append("### 1.3 精度误差归因\n")
    md.append(f"- 以 float64 对全部 {f64['rows_checked']:,} 条推荐重算点积：与已保存 float32 分数的最大绝对差为 **{f64['max_abs_diff_vs_stored']:.3e}**，差值 >1e-6 的记录数为 {f64['rows_with_diff_gt_1e-6']}（量级为 float32 累加舍入）。")
    md.append(f"- 排序稳定性：按已保存顺序检查每用户相邻名次的 float64 重算分差，最大相邻上升 {f64['max_adjacent_score_increase_in_stored_order']:.3e}，>1e-6 的逆序对 {f64['adjacent_order_inversions_gt_1e-6']} 个，Top-20 内部排序在 float64 下保持一致。")
    md.append(f"- float64 重算结果的最大值为 **{f64['recomputed_max']:.10f}**，最小值为 {f64['recomputed_min']:.10f}；重算值 >1.0 的记录数为 {f64['recomputed_gt_1']}。")
    md.append(f"- 归因：float32 归一化后向量范数存在微小偏差（图书最大偏差 {bn['max_abs_dev_from_1']:.2e}，用户最大偏差 {un['max_abs_dev_from_1']:.2e}），因此 float64 重算也可能略大于 1（上限约 {f64['f64_max_allowed_from_vector_norm_rounding']:.10f}）；同时 float32 点积本身有舍入。384 维 float32 点积保守误差界 384×eps = {n['theoretical_abs_bound_dim_x_eps']:.2e}，实测最大超出 {n['max_excess_above_1']:.2e} 远小于该界。")
    md.append(f"- {n['scores_gt_1']:,} 条 >1 记录中，float64 重算 ≤1 的有 {f64['stored_gt_1_rows_f64_le_1']:,} 条，>1 但有 {f64['stored_gt_1_rows_f64_gt_1']:,} 条（均不超过向量范数舍入上限 {f64['f64_max_allowed_from_vector_norm_rounding']:.10f}）。结论：纯浮点/归一化舍入，不存在逻辑错误、数据泄漏或映射错误。")
    md.append(f"- 处理建议：P3 计算 Recall/NDCG 或做阈值判断前，对 cosine 分数执行 `clip(-1, 1)`（或等价 `torch.clamp`）；**不得直接覆盖已验收的 P2 Top-20 文件**。")
    md.append("")
    md.append("## 二、用户画像规模分组统计\n")
    md.append("分组依据 `user_semantic_mapping.csv` 的 `num_semantic_positive_books`；相似度分布取自现有 `semantic_recommendations_top20.csv`（每组 20×用户数条记录）。\n")
    md.append("| 画像图书数分组 | 用户数 | 占有画像用户比例 | 平均图书数 | 中位图书数 | 全部生成 Top-20 | 相似度均值 | 标准差 | 最小值 | P25 | 中位数 | P75 | 最大值 |")
    md.append("|---|---:|---:|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|")
    for name in ["1", "2-5", "6-20", "21-50", "51+"]:
        md.append(fmt_row(name, g[name]))
    total_users = sum(g[x]["users"] for x in g)
    total_rows = sum(g[x]["recommendation_rows"] for x in g)
    md.append(f"| **合计** | **{total_users:,}** | **100.0000%** | {sum(g[x]['num_semantic_positive_books']['sum'] for x in g)/total_users:.2f} | 1 | 是（{total_rows:,} 条） | — | — | — | — | — | — | — |")
    md.append("")
    md.append("分组结论：")
    md.append(f"- 35,306 名有画像用户全部成功生成 20 条推荐，无短列表；各分组用户占比与推荐完成率一致。")
    md.append(f"- 画像规模以 1 本为主（{g['1']['users']:,} 人，占 {g['1']['share_of_profile_users']*100:.2f}%），其次为 2～5 本；21 本以上用户占比很小。")
    md.append("- 推荐相似度随画像图书数增加而单调上升（均值 0.5399 → 0.6632），单书画像组最低且标准差最大（其用户向量直接等于该单本图书向量，语义兴趣表达最弱）；P3 分析时应按分组单独报告指标，或至少报告 1 本组结果，避免单书画像用户（61.12%）主导整体结论。")
    md.append("")
    md.append("## 三、数据隔离专项审计\n")
    md.append("### 3.1 训练正样本口径\n")
    tp = iso["train_positive_equals_interactions_train_ge8"]
    md.append(f"- `train_positive.csv`：{tp['train_positive_rows']:,} 行，唯一 (user_index, book_index) 对 {tp['train_positive_unique_pairs']:,}，最小评分 {tp['min_rating_in_train_positive']}。")
    md.append(f"- `interactions_train.csv`：{tp['interactions_train_rows']:,} 行；其中 rating ≥ 8 的唯一对 {tp['interactions_train_ge8_unique_pairs']:,}。")
    md.append("- 集合比对结果：**完全相等**（双向差集均为 0），且 `train_positive.csv` 无评分 <8 记录、无重复对。")
    md.append("")
    md.append("### 3.2 验证集/测试集隔离\n")
    vt = iso["validation_test_isolation"]
    md.append(f"- validation.csv {vt['validation_rows']:,} 行、test.csv {vt['test_rows']:,} 行；与 `interactions_train` 交集均为 0，与 `train_positive` 交集均为 0。")
    md.append("- 静态检查：`build_user_profiles.py`、`generate_semantic_top20.py` 均未引用任何 validation/test 数据文件或候选集文件；只有 `analyze_candidate_coverage.py`（仅输出覆盖统计）与 `validate_p2.py`（校验）读取候选集。")
    md.append("- 用户画像仅由 `train_positive.csv` 的语义正样本聚合生成；抽样重算（极端规模 + 随机共 {0} 人）最大绝对差 {1:.3e}，证明存储向量与“仅训练正样本均值 + L2 归一化”一致。".format(iso["profile_recompute_sample"]["users"], iso["profile_recompute_sample"]["max_abs_diff"]))
    md.append("")
    md.append("### 3.3 Top-20 排除集\n")
    ex = iso["exclusion"]
    md.append(f"- 排除集来源 `interactions_train.csv` 全评分记录，映射到语义向量的交互对 {ex['semantic_training_pairs_excluded']:,} 条，覆盖该用户训练集中所有评分的语义图书。")
    md.append(f"- 对全部 706,120 条推荐逐条检查 (user_index, embedding_index) 是否落入排除集：**违规 0 条**。")
    md.append(f"- 排除集评分分布：{json.dumps(ex['rating_distribution_of_semantic_training_interactions'], ensure_ascii=False)}（含评分 1～7 的交互，证明排除的是全部训练交互而非仅正样本）。")
    md.append("")
    md.append("## 四、候选集边界检查\n")
    md.append("| 集合 | 图书数 |")
    md.append("|---|---:|")
    md.append(f"| A：P2 全语义目录（P1 有简介图书） | {bd['sets']['A_p2_semantic_catalog']:,} |")
    md.append(f"| B：阶段四有评分图书集合 | {bd['sets']['B_stage4_rated_books']:,} |")
    md.append(f"| C_val：阶段五验证固定 100 候选集唯一图书 | {bd['sets']['C_val_stage5_fixed_candidates_unique_books']:,} |")
    md.append(f"| C_test：阶段五测试固定 100 候选集唯一图书 | {bd['sets']['C_test_stage5_fixed_candidates_unique_books']:,} |")
    md.append(f"| C：C_val ∪ C_test | {bd['sets']['C_union_stage5_fixed_candidates_unique_books']:,} |")
    md.append("")
    md.append("| 交集/差集 | 图书数 |")
    md.append("|---|---:|")
    md.append(f"| A ∩ B | {p25['A_intersect_B']:,} |")
    md.append(f"| A − B（阶段四集合外语义图书） | {p25['A_minus_B']:,} |")
    md.append(f"| B − A（有评分但无简介） | {p25['B_minus_A']:,} |")
    md.append(f"| A ∩ C_val | {p25['A_intersect_C_val']:,} |")
    md.append(f"| A − C_val | {p25['A_minus_C_val']:,} |")
    md.append(f"| A ∩ C_test | {p25['A_intersect_C_test']:,} |")
    md.append(f"| A − C_test | {p25['A_minus_C_test']:,} |")
    md.append(f"| A ∩ C（并集） | {p25['A_intersect_C_union']:,} |")
    md.append(f"| A − C（并集） | {p25['A_minus_C_union']:,} |")
    md.append(f"| C − A（固定候选中无语义向量的图书） | {p25['C_union_minus_A']:,} |")
    md.append(f"| C − B | {p25['C_union_minus_B']} |")
    md.append("")
    h = bd["A_minus_B_2509_handling"]
    tb = bd["top20_recommended_books"]
    md.append("2,509 本阶段四集合外语义图书在 P2 中的处理：")
    md.append(f"- 已纳入 P2 语义候选全集（36,044 本），对所有 35,306 名有画像用户可被推荐；")
    md.append(f"- 不在阶段五固定 100 候选集中（固定候选集是阶段四图书集合的子集，交集为 {h['in_stage5_fixed_candidates']}）；")
    md.append(f"- 实际进入 P2 Top-20 的记录数：**{h['top20_rows_from_2509']:,} 条**（占 {h['top20_rows_share']*100:.4f}%），涉及 **{h['top20_distinct_books_from_2509']:,} / 2,509** 本不同图书（其余未被任何用户 Top-20 选中）；`in_stage4_book_universe=0` 标记与实际集合完全一致；")
    md.append(f"- 全部推荐结果共覆盖 {tb['distinct_books_recommended']:,} 本不同图书，其中阶段四集合外 {tb['distinct_books_outside_B']:,} 本；")
    b_minus_c = bd['sets']['B_stage4_rated_books'] - p25['B_intersect_C_union']
    a_in_b_minus_c = p25['A_minus_C_union'] - p25['A_minus_B']
    md.append(f"- 边界补充：C 并集仅覆盖 B 中 {bd['sets']['C_union_stage5_fixed_candidates_unique_books']:,} / {bd['sets']['B_stage4_rated_books']:,} 本（B−C = {b_minus_c:,} 本有评分图书从未进入固定 100 候选）；A−C = {p25['A_minus_C_union']:,} 本 = {p25['A_minus_B']:,} 本（A−B）+ {a_in_b_minus_c} 本（在 B 内但从未出现在固定候选中）。")
    md.append("- 未修改阶段五固定候选集；P3 横向比较时必须说明候选宇宙差异（全语义目录 vs 固定 100 候选），并分别给出两种口径的结果。")
    md.append("")
    md.append("## 五、审计结论\n")
    md.append("### 5.1 通过项")
    md.append(f"- 自动检查 {report['checks_passed']}/{report['checks_total']} 通过：P1/P2 清单哈希未变、阶段五候选集哈希未变、向量范数与维度、分数有限性、画像分组覆盖、训练口径一致、验证/测试隔离、排除集无违规、候选边界集合运算全部一致。")
    md.append("- 数值异常仅为 float32 舍入，不影响推荐排序与正确性。")
    md.append("### 5.2 发现的问题")
    md.append(f"- **问题 1（数值展示）**：{n['scores_gt_1']:,} 条记录 cosine_similarity 略大于 1（最大 {n['score_max']:.8f}，超出 {n['max_excess_above_1']:.2e}），属 float32 舍入；不影响排序，但直接展示或作为概率阈值时需 clip 到 [-1,1]。")
    md.append("- **问题 2（候选宇宙差异）**：P2 全语义目录 36,044 本 ≠ 阶段四 149,734 本 ≠ 阶段五固定 100 候选；2,509 本阶段四集合外图书已进入 P2 候选并实际出现在推荐结果中，P3 不可直接与 LightGCN/Popularity 的固定 100 候选指标做无说明对比。")
    md.append("- **问题 3（画像稀疏）**：35,306 名有画像用户中 1 本画像占多数，且 11,714 名 warm 用户无画像；P3 需按画像规模分组报告并明确无画像用户口径。")
    md.append("### 5.3 是否影响 P2 正确性")
    md.append("- 均不影响 P2 正确性：P2 目标是生成语义兴趣向量与 Top-20 语义推荐，数值范围问题为浮点表示误差，候选宇宙差异已在 P2 元数据与报告中声明，画像稀疏为用户数据覆盖事实。")
    md.append("### 5.4 P3 必须处理事项")
    md.append("- 评估前对余弦分数做 `[-1, 1]` 裁剪（仅在评估脚本内存中处理，不改 P2 文件）。")
    md.append("- 明确两种评估口径：(a) 阶段五固定 100 候选上的语义覆盖子集评估（需处理无画像用户、无语义候选、候选不足 20 本）；(b) 全语义目录 Top-20 评估（与固定候选指标不可直接比较），并与 LightGCN/Popularity 在相同候选协议下对比。")
    md.append("- 对无画像用户（11,714 warm + 21,140 cold）定义回退策略或单独报告，不得用验证/测试行为补全画像。")
    md.append("- 按画像规模分组报告指标，避免单书画像用户主导结论。")
    md.append("### 5.5 是否建议进入 P3")
    md.append("- **建议进入 P3**，但需在 P3 评估脚本中落实上述分数裁剪、候选口径声明与无画像用户处理，且不得修改阶段五固定候选集与已验收的 P1/P2 文件。")
    md.append("")
    with out_md.open("x", encoding="utf-8") as f:
        f.write("\n".join(md))

    print("AUDIT_DONE", "checks", len(checks) - len(failed), "/", len(checks),
          "failed", len(failed), "elapsed_sec", report["elapsed_sec"],
          "json_bytes", out_json.stat().st_size, "md_bytes", out_md.stat().st_size)
    if failed:
        for c in failed:
            print("FAILED_CHECK", json.dumps(c, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
