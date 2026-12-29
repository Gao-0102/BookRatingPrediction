#!/usr/bin/env python
"""Independent P2 validation: profiles, Top-20 output, coverage, P1 immutability."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage-dir", required=True)
    ap.add_argument("--p1-manifest", required=True)
    ap.add_argument("--p1-embeddings", required=True)
    ap.add_argument("--p1-mapping", required=True)
    ap.add_argument("--p1-metadata", required=True)
    ap.add_argument("--p2-profile-audit", required=True)
    ap.add_argument("--book-id-map", required=True)
    ap.add_argument("--user-id-map", required=True)
    ap.add_argument("--train-positive", required=True)
    ap.add_argument("--interactions-train", required=True)
    ap.add_argument("--user-embeddings", required=True)
    ap.add_argument("--user-mapping", required=True)
    ap.add_argument("--user-coverage", required=True)
    ap.add_argument("--top20-csv", required=True)
    ap.add_argument("--top20-stats", required=True)
    ap.add_argument("--candidate-coverage-json", required=True)
    ap.add_argument("--candidate-coverage-csv", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    out = Path(args.output).resolve()
    if out.exists():
        print("OUTPUT_EXISTS", out, file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)

    checks: list[dict] = []

    def add(name: str, passed: bool, expected=None, actual=None, detail=None):
        item = {"name": name, "passed": bool(passed), "expected": expected, "actual": actual}
        if detail is not None:
            item["detail"] = detail
        checks.append(item)

    # ---------------- P1 immutability ----------------
    p1m = json.loads(Path(args.p1_manifest).read_text(encoding="utf-8"))
    p1_root = Path(args.stage_dir).resolve()
    p1_bad = []
    for entry in p1m["files"]:
        p = p1_root / entry["path"]
        if not p.is_file():
            p1_bad.append({"path": entry["path"], "reason": "missing"})
            continue
        if p.stat().st_size != entry["size_bytes"]:
            p1_bad.append({"path": entry["path"], "reason": "size", "expected": entry["size_bytes"], "actual": p.stat().st_size})
            continue
        if sha256_file(p) != entry["sha256"]:
            p1_bad.append({"path": entry["path"], "reason": "sha256"})
    add("p1_manifest_all_files_unchanged", len(p1_bad) == 0, 0, len(p1_bad), {"checked": len(p1m["files"]), "bad": p1_bad[:5]})

    p1_arr = np.load(args.p1_embeddings, mmap_mode="r")
    add("p1_embedding_dim_384", p1_arr.ndim == 2 and p1_arr.shape == (36044, 384), [36044, 384], list(p1_arr.shape))
    add("p1_embedding_dtype_float32", str(p1_arr.dtype) == "float32", "float32", str(p1_arr.dtype))

    # ---------------- ID maps ----------------
    bx_to_emb: dict[str, int] = {}
    emb_to_bx: list[str] = []
    with open(args.p1_mapping, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            idx = int(row["embedding_index"])
            bx = row["bx_book_id"]
            if idx != len(emb_to_bx) or bx in bx_to_emb:
                raise RuntimeError(f"P1 mapping invalid at {idx}/{bx}")
            bx_to_emb[bx] = idx
            emb_to_bx.append(bx)
    add("p1_semantic_books_36044", len(emb_to_bx) == 36044, 36044, len(emb_to_bx))

    book_map = json.loads(Path(args.book_id_map).read_text(encoding="utf-8"))
    user_map = json.loads(Path(args.user_id_map).read_text(encoding="utf-8"))
    idx_to_bx = {int(v["model_book_index"]): str(k) for k, v in book_map.items()}
    user_idx_to_bx_user = {int(v): str(k) for k, v in user_map.items()}
    add("stage4_maps_sizes", len(book_map) == 149734 and len(user_map) == 68160,
        [149734, 68160], [len(book_map), len(user_map)])

    # ---------------- User mapping ----------------
    mapping_rows = 0
    mapping_users = []
    mapping_bx_users = []
    mapping_status = []
    mapping_pidx = []
    mapping_tp = []
    mapping_sp = []
    profile_user_by_idx: dict[int, int] = {}
    status_counts = {"has_semantic_profile": 0, "no_semantic_profile": 0, "no_train_positive": 0}
    header_ok = False
    with open(args.user_mapping, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header_ok = reader.fieldnames == [
            "user_index", "bx_user_id", "semantic_profile_index", "status",
            "num_train_positive", "num_semantic_positive_books", "semantic_positive_ratio",
        ]
        for row in reader:
            mapping_rows += 1
            u = int(row["user_index"])
            st = row["status"]
            status_counts[st] = status_counts.get(st, 0) + 1
            mapping_users.append(u)
            mapping_bx_users.append(row["bx_user_id"])
            mapping_status.append(st)
            mapping_tp.append(int(row["num_train_positive"]))
            mapping_sp.append(int(row["num_semantic_positive_books"]))
            if st == "has_semantic_profile":
                pidx = int(row["semantic_profile_index"])
                mapping_pidx.append(pidx)
                if pidx in profile_user_by_idx:
                    raise RuntimeError(f"Duplicate profile index {pidx}")
                profile_user_by_idx[pidx] = u
            else:
                mapping_pidx.append(-1)
                if row["semantic_profile_index"] != "":
                    raise RuntimeError("Non-profile user has semantic_profile_index")
    add("user_mapping_header", header_ok, True, header_ok)
    add("user_mapping_rows_68160", mapping_rows == 68160, 68160, mapping_rows)
    add("user_mapping_user_index_0_to_68159", mapping_users == list(range(68160)), "0..68159",
        {"first": mapping_users[0], "last": mapping_users[-1], "unique": len(set(mapping_users))})
    add("user_mapping_bx_user_id_matches_stage4",
        all(user_idx_to_bx_user[u] == b for u, b in zip(mapping_users, mapping_bx_users)), True, True)
    add("user_mapping_bx_user_id_unique", len(set(mapping_bx_users)) == 68160, 68160, len(set(mapping_bx_users)))
    add("status_counts", status_counts == {"has_semantic_profile": 35306, "no_semantic_profile": 11714, "no_train_positive": 21140},
        {"has_semantic_profile": 35306, "no_semantic_profile": 11714, "no_train_positive": 21140}, status_counts)
    add("profile_index_contiguous_0_to_35305",
        sorted(profile_user_by_idx) == list(range(35306)), "0..35305",
        {"count": len(profile_user_by_idx), "min": min(profile_user_by_idx), "max": max(profile_user_by_idx)})
    profile_users = [profile_user_by_idx[i] for i in range(35306)]
    add("profile_users_ascending_by_index", profile_users == sorted(profile_users), True, True)
    add("no_semantic_profile_rows_have_no_index",
        all(st != "no_semantic_profile" or pidx == -1 for st, pidx in zip(mapping_status, mapping_pidx)), True, True)
    add("no_train_positive_rows_have_no_index",
        all(st != "no_train_positive" or pidx == -1 for st, pidx in zip(mapping_status, mapping_pidx)), True, True)

    # ---------------- Recompute train-positive counts ----------------
    train_pos_count = np.zeros(68160, dtype=np.int32)
    sem_pos_count = np.zeros(68160, dtype=np.int32)
    sem_idx_by_user: dict[int, list[int]] = {}
    tp_rows = 0
    with open(args.train_positive, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            tp_rows += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            r = int(row["rating"])
            if r < 8:
                raise RuntimeError(f"Non-positive train row: {r}")
            train_pos_count[u] += 1
            bx = idx_to_bx.get(b)
            if bx is None:
                raise RuntimeError(f"Unknown book_index {b}")
            ei = bx_to_emb.get(bx)
            if ei is not None:
                sem_pos_count[u] += 1
                sem_idx_by_user.setdefault(u, []).append(ei)
    add("train_positive_rows_213559", tp_rows == 213559, 213559, tp_rows)
    add("train_positive_users_47020", int((train_pos_count > 0).sum()) == 47020, 47020, int((train_pos_count > 0).sum()))
    add("train_positive_semantic_users_35306", int((sem_pos_count > 0).sum()) == 35306, 35306, int((sem_pos_count > 0).sum()))
    add("mapping_num_train_positive_matches_recompute",
        np.array_equal(np.asarray(mapping_tp, dtype=np.int32), train_pos_count), True, True)
    add("mapping_num_semantic_positive_matches_recompute",
        np.array_equal(np.asarray(mapping_sp, dtype=np.int32), sem_pos_count), True, True)
    recomputed_profile_users = sorted(int(u) for u in np.nonzero(sem_pos_count > 0)[0])
    add("profile_users_match_recomputed", profile_users == recomputed_profile_users, True, True)

    # ---------------- User embeddings quality ----------------
    uarr = np.load(args.user_embeddings, mmap_mode="r")
    add("user_embeddings_shape_35306x384", uarr.shape == (35306, 384), [35306, 384], list(uarr.shape))
    add("user_embeddings_dtype_float32", str(uarr.dtype) == "float32", "float32", str(uarr.dtype))
    finite_all = True
    zero = 0
    norm_min = float("inf")
    norm_max = 0.0
    norm_sum = 0.0
    max_dev = 0.0
    for start in range(0, 35306, 2048):
        block = np.asarray(uarr[start:start + 2048], dtype=np.float32)
        if not np.isfinite(block).all():
            finite_all = False
        norms = np.linalg.norm(block, axis=1)
        zero += int((norms == 0).sum())
        norm_min = min(norm_min, float(norms.min()))
        norm_max = max(norm_max, float(norms.max()))
        norm_sum += float(norms.sum())
        max_dev = max(max_dev, float(np.abs(norms - 1.0).max()))
    add("user_embeddings_no_nan_inf", finite_all, True, finite_all)
    add("user_embeddings_no_zero", zero == 0, 0, zero)
    add("user_embeddings_l2_norm", max_dev <= 1e-4, "max_abs_dev<=1e-4",
        {"min": round(norm_min, 8), "max": round(norm_max, 8), "mean": round(norm_sum / 35306, 8), "max_abs_dev": round(max_dev, 8)})

    # Sample recomputation of profile vectors from train positive only.
    sample_pidx = sorted(set([0, 1, 2, 35303, 35304, 35305] + [int(x) for x in np.linspace(0, 35305, 100)]))
    max_diff = 0.0
    profile_sample_failures = []
    for pidx in sample_pidx:
        u = profile_user_by_idx[pidx]
        idxs = sem_idx_by_user[u]
        acc = np.zeros(384, dtype=np.float64)
        for start in range(0, len(idxs), 1024):
            block = np.asarray(p1_arr[np.asarray(idxs[start:start + 1024], dtype=np.int64)], dtype=np.float32)
            acc += block.sum(axis=0, dtype=np.float64)
        mean = acc / len(idxs)
        norm = float(np.linalg.norm(mean))
        vec = (mean / norm).astype(np.float32)
        vec = vec / np.float32(np.linalg.norm(vec))
        stored = np.asarray(uarr[pidx], dtype=np.float32)
        diff = float(np.abs(vec - stored).max())
        max_diff = max(max_diff, diff)
        if diff > 1e-6:
            profile_sample_failures.append({"profile_index": pidx, "user_index": u, "max_diff": diff})
    add("profile_vectors_recomputed_from_train_positive_sample",
        len(profile_sample_failures) == 0, True, len(profile_sample_failures),
        {"samples": len(sample_pidx), "max_abs_diff": max_diff, "failures": profile_sample_failures[:5]})

    # ---------------- Top-20 checks ----------------
    top_stats = json.loads(Path(args.top20_stats).read_text(encoding="utf-8"))
    # Training exclusion sets.
    excluded_by_user: dict[int, set[int]] = {}
    train_rows = 0
    sem_train_rows = 0
    with open(args.interactions_train, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            train_rows += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            bx = idx_to_bx.get(b)
            if bx is None:
                raise RuntimeError(f"Unknown train book {b}")
            ei = bx_to_emb.get(bx)
            if ei is not None:
                sem_train_rows += 1
                excluded_by_user.setdefault(u, set()).add(ei)
    add("train_interactions_exclusion_counts", train_rows == 365398 and sem_train_rows == 224183,
        [365398, 224183], [train_rows, sem_train_rows])

    sample_user_set = {profile_user_by_idx[p] for p in sample_pidx}
    sample_stored: dict[int, list[tuple[int, float]]] = {}
    top_rows = 0
    seen_users: list[int] = []
    short_users = []
    duplicate_book_rows = 0
    excluded_violations = 0
    rank_violations = 0
    order_violations = 0
    tie_violations = 0
    score_nonfinite = 0
    score_out_of_range = 0
    stage4_flag_mismatch = 0
    bx_map_mismatch = 0
    header_top_ok = False

    def finalize_user(u: int, cnt: int, first_rank: int, seen_emb: set[int]):
        nonlocal duplicate_book_rows, rank_violations
        if first_rank != 1 or cnt == 0:
            rank_violations += 1
        expected_k = min(20, 36044 - len(excluded_by_user.get(u, ())))
        if cnt != expected_k:
            rank_violations += 1
        if cnt < 20:
            short_users.append({"user_index": u, "generated_count": cnt, "expected_count": expected_k})
        if len(seen_emb) != cnt:
            duplicate_book_rows += cnt - len(seen_emb)

    with open(args.top20_csv, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header_top_ok = reader.fieldnames == [
            "user_index", "bx_user_id", "rank", "bx_book_id", "embedding_index",
            "cosine_similarity", "in_stage4_book_universe",
        ]
        current_user = None
        current_count = 0
        current_ranks: list[int] = []
        current_emb: set[int] = set()
        prev_score = None
        prev_bx = None
        first_rank = 0
        for row in reader:
            top_rows += 1
            u = int(row["user_index"])
            bxu = row["bx_user_id"]
            rank = int(row["rank"])
            bx = row["bx_book_id"]
            ei = int(row["embedding_index"])
            score = float(row["cosine_similarity"])
            in_stage4 = int(row["in_stage4_book_universe"])
            if current_user is None:
                current_user = u
                seen_users.append(u)
            elif u != current_user:
                finalize_user(current_user, current_count, first_rank, current_emb)
                current_user = u
                seen_users.append(u)
                current_count = 0
                current_ranks = []
                current_emb = set()
                prev_score = None
                prev_bx = None
                first_rank = 0
            if current_count == 0:
                first_rank = rank
            current_count += 1
            current_ranks.append(rank)
            if rank != current_count:
                rank_violations += 1
            if bx_to_emb.get(bx) != ei or emb_to_bx[ei] != bx:
                bx_map_mismatch += 1
            current_emb.add(ei)
            if ei in excluded_by_user.get(u, ()):
                excluded_violations += 1
            if int(bx in book_map) != in_stage4:
                stage4_flag_mismatch += 1
            if not np.isfinite(score):
                score_nonfinite += 1
            if score < -1.0001 or score > 1.0001:
                score_out_of_range += 1
            if prev_score is not None:
                if score > prev_score:
                    order_violations += 1
                elif score == prev_score and int(bx) <= int(prev_bx):
                    tie_violations += 1
            prev_score = score
            prev_bx = bx
            if u in sample_user_set:
                sample_stored.setdefault(u, []).append((ei, score))
            if user_idx_to_bx_user.get(u) != bxu:
                bx_map_mismatch += 1
        if current_user is not None:
            finalize_user(current_user, current_count, first_rank, current_emb)

    add("top20_header", header_top_ok, True, header_top_ok)
    add("top20_rows_706120", top_rows == 706120, 706120, top_rows)
    add("top20_unique_users_35306", len(seen_users) == 35306, 35306, len(seen_users))
    add("top20_user_set_equals_profile_users", set(seen_users) == set(profile_users), True, True)
    add("top20_users_sorted_ascending", seen_users == sorted(seen_users), True, True)
    add("top20_short_users_0", len(short_users) == 0, 0, len(short_users), short_users[:5])
    add("top20_no_duplicate_books_per_user", duplicate_book_rows == 0, 0, duplicate_book_rows)
    add("top20_no_train_interacted_books", excluded_violations == 0, 0, excluded_violations)
    add("top20_ranks_contiguous_1_to_k", rank_violations == 0, 0, rank_violations)
    add("top20_scores_descending", order_violations == 0, 0, order_violations)
    add("top20_tie_break_bx_book_id_ascending", tie_violations == 0, 0, tie_violations)
    add("top20_scores_finite", score_nonfinite == 0, 0, score_nonfinite)
    add("top20_scores_in_cosine_range", score_out_of_range == 0, 0, score_out_of_range)
    add("top20_bx_embedding_mapping_consistent", bx_map_mismatch == 0, 0, bx_map_mismatch)
    add("top20_in_stage4_flag_consistent", stage4_flag_mismatch == 0, 0, stage4_flag_mismatch)

    # Deterministic GPU recomputation for sample users, twice.
    try:
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA unavailable")
        E = torch.from_numpy(np.array(p1_arr, dtype=np.float32)).cuda()
        sample_u = torch.from_numpy(np.array([np.asarray(uarr[p], dtype=np.float32) for p in sample_pidx], dtype=np.float32)).cuda()
        def compute_top():
            with torch.inference_mode():
                sc = sample_u @ E.T
                for li, pidx in enumerate(sample_pidx):
                    u = profile_user_by_idx[pidx]
                    ex = excluded_by_user.get(u)
                    if ex:
                        sc[li, torch.tensor(list(ex), dtype=torch.long, device="cuda")] = float("-inf")
                vals, idxs = torch.sort(sc, dim=1, descending=True, stable=True)
                return idxs[:, :20].cpu().numpy(), vals[:, :20].cpu().numpy()
        idx1, val1 = compute_top()
        idx2, val2 = compute_top()
        deterministic = bool(np.array_equal(idx1, idx2) and np.array_equal(val1, val2))
        sample_match = True
        sample_max_score_diff = 0.0
        sample_fail = []
        for li, pidx in enumerate(sample_pidx):
            u = profile_user_by_idx[pidx]
            stored = sample_stored.get(u, [])
            if [int(x[0]) for x in stored] != idx1[li].tolist():
                sample_match = False
                sample_fail.append({"user_index": u, "stored": [x[0] for x in stored], "recomputed": idx1[li].tolist()})
            for (ei_s, sc_s), sc_r in zip(stored, val1[li].tolist()):
                sample_max_score_diff = max(sample_max_score_diff, abs(sc_s - float(sc_r)))
        add("top20_sample_gpu_recompute_matches_stored", sample_match, True, sample_match,
            {"samples": len(sample_pidx), "failures": sample_fail[:3], "max_score_abs_diff": sample_max_score_diff})
        add("top20_gpu_recompute_deterministic_twice", deterministic, True, deterministic)
        # Synthetic stable-sort tie test.
        s = torch.tensor([[0.5, 0.5, 0.5, 0.9, 0.5]], device="cuda")
        _, ti = torch.sort(s, dim=1, descending=True, stable=True)
        add("gpu_stable_sort_synthetic_tie_rule", ti.cpu().tolist() == [[3, 0, 1, 2, 4]], [[3, 0, 1, 2, 4]], ti.cpu().tolist())
    except Exception as exc:  # noqa: BLE001
        add("top20_sample_gpu_recompute_matches_stored", False, True, f"{type(exc).__name__}: {exc}")
        add("top20_gpu_recompute_deterministic_twice", False, True, False)

    add("top20_stats_rows_match", top_stats["recommendations"]["rows_written"] == top_rows, top_rows, top_stats["recommendations"]["rows_written"])
    add("top20_stats_success_rate", abs(top_stats["users"]["top20_success_rate"] - 1.0) < 1e-12, 1.0, top_stats["users"]["top20_success_rate"])

    # ---------------- Candidate coverage ----------------
    cov = json.loads(Path(args.candidate_coverage_json).read_text(encoding="utf-8"))
    add("candidate_coverage_metrics_not_computed", cov.get("metrics_computed") is False, False, cov.get("metrics_computed"))
    val = cov["fixed_stage5_candidate_sets"]["validation"]
    test = cov["fixed_stage5_candidate_sets"]["test"]
    add("candidate_protocol_val_100", val["all_users"]["candidate_slots"] == 519700 and val["all_users"]["users"] == 5197,
        [5197, 519700], [val["all_users"]["users"], val["all_users"]["candidate_slots"]])
    add("candidate_protocol_test_100", test["all_users"]["candidate_slots"] == 520000 and test["all_users"]["users"] == 5200,
        [5200, 520000], [test["all_users"]["users"], test["all_users"]["candidate_slots"]])
    add("candidate_coverage_val_118906", val["all_users"]["semantic_candidate_slots"] == 118906, 118906, val["all_users"]["semantic_candidate_slots"])
    add("candidate_coverage_test_118653", test["all_users"]["semantic_candidate_slots"] == 118653, 118653, test["all_users"]["semantic_candidate_slots"])
    add("candidate_lt20_val_1056", val["all_users"]["users_with_less_than_20_semantic_candidates"] == 1056, 1056, val["all_users"]["users_with_less_than_20_semantic_candidates"])
    add("candidate_lt20_test_1122", test["all_users"]["users_with_less_than_20_semantic_candidates"] == 1122, 1122, test["all_users"]["users_with_less_than_20_semantic_candidates"])
    add("candidate_target_sem_val_3513", val["all_users"]["target_positive_has_semantic_vector"] == 3513, 3513, val["all_users"]["target_positive_has_semantic_vector"])
    add("candidate_target_sem_test_3517", test["all_users"]["target_positive_has_semantic_vector"] == 3517, 3517, test["all_users"]["target_positive_has_semantic_vector"])
    add("candidate_val_file_hash", val["candidate_file_sha256"] == sha256_file(Path(val["candidate_file"])), True, True)
    add("candidate_test_file_hash", test["candidate_file_sha256"] == sha256_file(Path(test["candidate_file"])), True, True)

    cov_rows = 0
    cov_bad = 0
    with open(args.candidate_coverage_csv, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cov_rows += 1
            n = int(row["num_candidates"])
            ns = int(row["num_semantic_candidates"])
            if n != 100 or ns < 0 or ns > n:
                cov_bad += 1
            if int(row["insufficient_semantic_candidates_lt20"]) != int(ns < 20):
                cov_bad += 1
    add("candidate_coverage_csv_rows_10397", cov_rows == 10397, 10397, cov_rows)
    add("candidate_coverage_csv_consistent", cov_bad == 0, 0, cov_bad)

    # ---------------- Old stage5 inputs unchanged vs P2 profile audit ----------------
    audit = json.loads(Path(args.p2_profile_audit).read_text(encoding="utf-8"))
    old_ok = True
    old_bad = []
    for key, rec in audit["inputs"].items():
        p = Path(rec["path"])
        if not p.is_file() or sha256_file(p) != rec["sha256"]:
            old_ok = False
            old_bad.append(key)
    add("stage4_stage5_p1_inputs_unchanged_vs_p2_audit", old_ok, True, old_ok, {"bad": old_bad})

    passed = all(c["passed"] for c in checks)
    report = {
        "status": "passed" if passed else "failed",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_failed": sum(1 for c in checks if not c["passed"]),
        "checks": checks,
        "top20_summary": {
            "rows": top_rows,
            "users": len(seen_users),
            "short_users": len(short_users),
            "duplicate_book_rows": duplicate_book_rows,
            "excluded_violations": excluded_violations,
            "order_violations": order_violations,
            "tie_violations": tie_violations,
        },
    }
    with out.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("P2_VALIDATION", report["status"], "passed", report["checks_passed"], "/", len(checks))
    if not passed:
        for c in checks:
            if not c["passed"]:
                print("FAILED", json.dumps(c, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
