#!/usr/bin/env python
"""P2: audit semantic coverage of stage5 fixed 100-candidate evaluation sets.

Reads the existing validation/test candidate pickles without modifying them.
Does NOT recompute or change negatives, and does NOT compute ranking metrics.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import pickle
import sys
from pathlib import Path

import numpy as np


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def summarize(counts: list[int], total_slots: int, lt20: int, target_sem: int, n_users: int) -> dict:
    arr = np.asarray(counts, dtype=np.int64)
    buckets = {
        "0_9": int(((arr >= 0) & (arr <= 9)).sum()),
        "10_19": int(((arr >= 10) & (arr <= 19)).sum()),
        "20_29": int(((arr >= 20) & (arr <= 29)).sum()),
        "30_39": int(((arr >= 30) & (arr <= 39)).sum()),
        "40_plus": int((arr >= 40).sum()),
    }
    return {
        "users": n_users,
        "candidate_slots": int(total_slots),
        "semantic_candidate_slots": int(arr.sum()),
        "semantic_candidate_slot_coverage_rate": round(float(arr.sum()) / total_slots, 6) if total_slots else None,
        "semantic_candidates_per_user_min": int(arr.min()) if len(arr) else None,
        "semantic_candidates_per_user_median": float(np.median(arr)) if len(arr) else None,
        "semantic_candidates_per_user_mean": round(float(arr.mean()), 4) if len(arr) else None,
        "semantic_candidates_per_user_max": int(arr.max()) if len(arr) else None,
        "users_with_less_than_20_semantic_candidates": int(lt20),
        "users_with_less_than_20_rate": round(lt20 / n_users, 6) if n_users else None,
        "target_positive_has_semantic_vector": int(target_sem),
        "target_positive_semantic_rate": round(target_sem / n_users, 6) if n_users else None,
        "semantic_candidate_count_histogram": buckets,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--p1-mapping", required=True)
    ap.add_argument("--book-id-map", required=True)
    ap.add_argument("--user-id-map", required=True)
    ap.add_argument("--user-mapping", required=True)
    ap.add_argument("--train-positive", required=True)
    ap.add_argument("--interactions-train", required=True)
    ap.add_argument("--cand-validation", required=True)
    ap.add_argument("--cand-test", required=True)
    ap.add_argument("--output-json", required=True)
    ap.add_argument("--output-csv", required=True)
    args = ap.parse_args()

    out_json = Path(args.output_json).resolve()
    out_csv = Path(args.output_csv).resolve()
    for p in (out_json, out_csv):
        if p.exists():
            print("OUTPUT_EXISTS", p, file=sys.stderr)
            return 2
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_csv.parent.mkdir(parents=True, exist_ok=True)

    # P1 semantic book set.
    bx_to_emb: dict[str, int] = {}
    with open(args.p1_mapping, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            bx_to_emb[row["bx_book_id"]] = int(row["embedding_index"])
    if len(bx_to_emb) != 36044:
        print("P1_SEMANTIC_BOOK_COUNT", len(bx_to_emb), file=sys.stderr)
        return 1

    book_map = json.loads(Path(args.book_id_map).read_text(encoding="utf-8"))
    user_map = json.loads(Path(args.user_id_map).read_text(encoding="utf-8"))
    idx_to_bx = {int(v["model_book_index"]): str(k) for k, v in book_map.items()}
    user_idx_to_bx_user = {int(v): str(k) for k, v in user_map.items()}
    semantic_in_stage4 = len(set(book_map) & set(bx_to_emb))

    # User status/profile mapping.
    user_status: dict[int, str] = {}
    has_profile: dict[int, bool] = {}
    with open(args.user_mapping, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            u = int(row["user_index"])
            user_status[u] = row["status"]
            has_profile[u] = row["status"] == "has_semantic_profile"
    if len(user_status) != 68160:
        print("USER_MAPPING_COUNT", len(user_status), file=sys.stderr)
        return 1

    # Warm users: training positive count > 0 (equivalently status != no_train_positive).
    warm_users: set[int] = set()
    with open(args.train_positive, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            warm_users.add(int(row["user_index"]))
    if len(warm_users) != 47020:
        print("WARM_USER_COUNT", len(warm_users), file=sys.stderr)
        return 1

    # Full semantic catalog availability after excluding all training interactions.
    excluded_count: dict[int, int] = {}
    with open(args.interactions_train, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = int(row["user_index"])
            b = int(row["book_index"])
            bx = idx_to_bx.get(b)
            if bx in bx_to_emb:
                excluded_count[u] = excluded_count.get(u, 0) + 1
    profile_users = [u for u in range(len(user_map)) if has_profile.get(u)]
    full_avail = [36044 - excluded_count.get(u, 0) for u in profile_users]

    split_stats = {}
    per_user_rows = []
    for split, path in [("validation", args.cand_validation), ("test", args.cand_test)]:
        with open(path, "rb") as f:
            cand = pickle.load(f)
        expected_users = 5197 if split == "validation" else 5200
        if len(cand) != expected_users:
            print("CAND_USER_COUNT_MISMATCH", split, len(cand), expected_users, file=sys.stderr)
            return 1

        counts_all: list[int] = []
        counts_warm: list[int] = []
        counts_cold: list[int] = []
        target_sem_all = target_sem_warm = target_sem_cold = 0
        lt20_all = lt20_warm = lt20_cold = 0
        profile_all = profile_warm = 0
        total_slots = 0
        warm_n = cold_n = 0
        for u in sorted(cand):
            pos, neg = cand[u]
            if len(pos) != 1 or len(neg) != 99:
                print("CAND_STRUCTURE_MISMATCH", split, u, len(pos), len(neg), file=sys.stderr)
                return 1
            arr = np.concatenate([pos, neg])
            if len(set(arr.tolist())) != 100:
                print("CAND_DUPLICATE_BOOKS", split, u, file=sys.stderr)
                return 1
            num_sem = 0
            for b in arr:
                bx = idx_to_bx.get(int(b))
                if bx is None:
                    print("CAND_BOOK_UNKNOWN", split, u, int(b), file=sys.stderr)
                    return 1
                if bx in bx_to_emb:
                    num_sem += 1
            target_sem = int(any(idx_to_bx.get(int(b)) in bx_to_emb for b in pos))
            is_warm = u in warm_users
            is_profile = has_profile.get(u, False)
            total_slots += len(arr)
            counts_all.append(num_sem)
            if num_sem < 20:
                lt20_all += 1
            target_sem_all += target_sem
            if is_profile:
                profile_all += 1
            if is_warm:
                warm_n += 1
                counts_warm.append(num_sem)
                if num_sem < 20:
                    lt20_warm += 1
                target_sem_warm += target_sem
                if is_profile:
                    profile_warm += 1
            else:
                cold_n += 1
                counts_cold.append(num_sem)
                if num_sem < 20:
                    lt20_cold += 1
                target_sem_cold += target_sem
            per_user_rows.append({
                "split": split,
                "user_index": u,
                "bx_user_id": user_idx_to_bx_user.get(u, ""),
                "is_warm": int(is_warm),
                "has_semantic_profile": int(is_profile),
                "semantic_profile_status": user_status.get(u, ""),
                "num_candidates": len(arr),
                "num_semantic_candidates": num_sem,
                "semantic_candidate_coverage_rate": round(num_sem / len(arr), 6),
                "target_has_semantic_vector": target_sem,
                "insufficient_semantic_candidates_lt20": int(num_sem < 20),
            })

        split_stats[split] = {
            "candidate_file": str(Path(path).resolve()),
            "candidate_file_sha256": sha256_file(Path(path)),
            "candidate_protocol": "1 target positive + 99 negatives = 100 candidates; unchanged from stage5",
            "all_users": summarize(counts_all, total_slots, lt20_all, target_sem_all, len(counts_all)),
            "warm_users": summarize(counts_warm, warm_n * 100, lt20_warm, target_sem_warm, warm_n),
            "cold_users": summarize(counts_cold, cold_n * 100, lt20_cold, target_sem_cold, cold_n),
            "users_with_semantic_profile": profile_all,
            "warm_users_with_semantic_profile": profile_warm,
            "cold_users_with_semantic_profile": 0,
        }

    coverage = {
        "semantic_universe": {
            "p1_semantic_books": 36044,
            "in_stage4_rated_book_universe": semantic_in_stage4,
            "outside_stage4_rated_book_universe": 36044 - semantic_in_stage4,
            "full_semantic_catalog": {
                "profile_users": len(profile_users),
                "available_semantic_candidates_after_train_exclusion_min": min(full_avail),
                "available_semantic_candidates_after_train_exclusion_median": float(np.median(full_avail)),
                "available_semantic_candidates_after_train_exclusion_max": max(full_avail),
                "users_with_less_than_20_available": int(sum(1 for x in full_avail if x < 20)),
            },
            "note": "语义候选集仅含 36,044 本 P1 有简介图书；不等于全库 270,997 本，也不等于阶段四 149,734 本完整候选空间。",
        },
        "fixed_stage5_candidate_sets": split_stats,
        "metrics_computed": False,
        "note": "P2 仅统计语义候选覆盖；未重抽负样本、未删除无语义候选、未计算 Recall/NDCG；最终公平评估留 P3。",
    }
    with out_json.open("x", encoding="utf-8") as f:
        json.dump(coverage, f, ensure_ascii=False, indent=2)

    with out_csv.open("x", encoding="utf-8", newline="") as f:
        fields = [
            "split", "user_index", "bx_user_id", "is_warm", "has_semantic_profile",
            "semantic_profile_status", "num_candidates", "num_semantic_candidates",
            "semantic_candidate_coverage_rate", "target_has_semantic_vector",
            "insufficient_semantic_candidates_lt20",
        ]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(per_user_rows)
    print("CANDIDATE_COVERAGE_OK", "rows", len(per_user_rows),
          "val_lt20", split_stats["validation"]["all_users"]["users_with_less_than_20_semantic_candidates"],
          "test_lt20", split_stats["test"]["all_users"]["users_with_less_than_20_semantic_candidates"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
