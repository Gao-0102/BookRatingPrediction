#!/usr/bin/env python
"""P2: generate Top-20 semantic recommendations over the full P1 semantic catalog.

Candidate universe: all 36,044 books with P1 vectors.
Exclusion: all books in the user's stage4 TRAIN interactions (any rating).
Similarity: dot product of L2-normalized user and book vectors (cosine).
Tie-break: stable sort preserves embedding_index ascending, which equals
numeric bx_book_id ascending in P1 mapping.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil
import torch


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def gpu_state() -> dict:
    free, total = torch.cuda.mem_get_info()
    return {
        "free_bytes": int(free), "total_bytes": int(total),
        "free_gb": round(free / 1024**3, 3), "total_gb": round(total / 1024**3, 3),
        "allocated_bytes": int(torch.cuda.memory_allocated()),
        "reserved_bytes": int(torch.cuda.memory_reserved()),
        "allocated_gb": round(torch.cuda.memory_allocated() / 1024**3, 3),
        "reserved_gb": round(torch.cuda.memory_reserved() / 1024**3, 3),
    }


def host_ram() -> dict:
    vm = psutil.virtual_memory()
    return {
        "total_gb": round(vm.total / 1024**3, 3),
        "available_gb": round(vm.available / 1024**3, 3),
        "used_gb": round((vm.total - vm.available) / 1024**3, 3),
        "process_rss_gb": round(psutil.Process(os.getpid()).memory_info().rss / 1024**3, 3),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--p1-embeddings", required=True)
    ap.add_argument("--p1-mapping", required=True)
    ap.add_argument("--book-id-map", required=True)
    ap.add_argument("--user-id-map", required=True)
    ap.add_argument("--user-embeddings", required=True)
    ap.add_argument("--user-mapping", required=True)
    ap.add_argument("--interactions-train", required=True)
    ap.add_argument("--output-csv", required=True)
    ap.add_argument("--output-stats", required=True)
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--top-k", type=int, default=20)
    args = ap.parse_args()

    if not torch.cuda.is_available():
        print("CUDA_NOT_AVAILABLE", file=sys.stderr)
        return 1
    if args.top_k != 20:
        print("P2_TOP_K_MUST_BE_20", args.top_k, file=sys.stderr)
        return 2
    if args.batch_size < 1 or args.batch_size > 512:
        print("BAD_BATCH_SIZE", args.batch_size, file=sys.stderr)
        return 2

    out_csv = Path(args.output_csv).resolve()
    out_stats = Path(args.output_stats).resolve()
    if out_csv.exists() or out_stats.exists():
        print("OUTPUT_EXISTS", out_csv, out_stats, file=sys.stderr)
        return 2
    tmp_csv = out_csv.with_name(out_csv.name + ".tmp")
    if tmp_csv.exists():
        print("TEMP_EXISTS", tmp_csv, file=sys.stderr)
        return 2
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_stats.parent.mkdir(parents=True, exist_ok=True)

    run_start = time.perf_counter()
    gpu_before = gpu_state()
    ram_before = host_ram()

    # P1 book mapping.
    bx_to_emb: dict[str, int] = {}
    emb_to_bx: list[str] = []
    with open(args.p1_mapping, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            idx = int(row["embedding_index"])
            bid = row["bx_book_id"]
            if idx != len(emb_to_bx) or bid in bx_to_emb:
                raise RuntimeError(f"Bad P1 mapping at index={idx}, bid={bid}")
            bx_to_emb[bid] = idx
            emb_to_bx.append(bid)
    n_books = len(emb_to_bx)
    if n_books != 36044:
        print("P1_BOOK_COUNT_MISMATCH", n_books, file=sys.stderr)
        return 1

    # Stage 4 maps.
    book_map = json.loads(Path(args.book_id_map).read_text(encoding="utf-8"))
    user_map = json.loads(Path(args.user_id_map).read_text(encoding="utf-8"))
    idx_to_bx = {int(v["model_book_index"]): str(k) for k, v in book_map.items()}
    user_idx_to_bx_user = {int(v): str(k) for k, v in user_map.items()}
    stage4_bx_set = set(book_map.keys())

    # User mapping: only profile rows carry semantic_profile_index.
    profile_pairs: list[tuple[int, str]] = []
    mapping_rows = 0
    status_counts = {"has_semantic_profile": 0, "no_semantic_profile": 0, "no_train_positive": 0}
    with open(args.user_mapping, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        expected_header = [
            "user_index", "bx_user_id", "semantic_profile_index", "status",
            "num_train_positive", "num_semantic_positive_books", "semantic_positive_ratio",
        ]
        if reader.fieldnames != expected_header:
            print("USER_MAPPING_HEADER_MISMATCH", reader.fieldnames, file=sys.stderr)
            return 1
        for row in reader:
            mapping_rows += 1
            u = int(row["user_index"])
            status = row["status"]
            status_counts[status] = status_counts.get(status, 0) + 1
            if status == "has_semantic_profile":
                pidx = int(row["semantic_profile_index"])
                bxu = row["bx_user_id"]
                if user_idx_to_bx_user.get(u) != bxu:
                    raise RuntimeError(f"bx_user_id mismatch for user_index={u}: {bxu}")
                if pidx != len(profile_pairs):
                    raise RuntimeError(f"Profile index not contiguous: {pidx} != {len(profile_pairs)}")
                profile_pairs.append((u, bxu))
            else:
                if row["semantic_profile_index"] != "":
                    raise RuntimeError(f"Non-profile user has index: {row}")
    if mapping_rows != 68160 or len(profile_pairs) != 35306:
        print("USER_MAPPING_COUNT_MISMATCH", mapping_rows, len(profile_pairs), file=sys.stderr)
        return 1
    if status_counts != {"has_semantic_profile": 35306, "no_semantic_profile": 11714, "no_train_positive": 21140}:
        print("STATUS_COUNTS_MISMATCH", status_counts, file=sys.stderr)
        return 1
    profile_users = [u for u, _ in profile_pairs]
    profile_bx_users = [b for _, b in profile_pairs]
    if profile_users != sorted(profile_users):
        print("PROFILE_USERS_NOT_SORTED", file=sys.stderr)
        return 1

    # Load vectors.
    book_mem = np.load(args.p1_embeddings, mmap_mode="r")
    user_mem = np.load(args.user_embeddings, mmap_mode="r")
    if book_mem.shape != (36044, 384) or str(book_mem.dtype) != "float32":
        print("P1_EMBEDDING_SHAPE_OR_DTYPE_BAD", book_mem.shape, book_mem.dtype, file=sys.stderr)
        return 1
    if user_mem.shape != (35306, 384) or str(user_mem.dtype) != "float32":
        print("USER_EMBEDDING_SHAPE_OR_DTYPE_BAD", user_mem.shape, user_mem.dtype, file=sys.stderr)
        return 1

    # Training interactions (any rating) -> semantic embedding indices to exclude.
    excluded_by_user: dict[int, set[int]] = {}
    train_rows = 0
    semantic_train_rows = 0
    with open(args.interactions_train, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            train_rows += 1
            u = int(row["user_index"])
            b = int(row["book_index"])
            bx = idx_to_bx.get(b)
            if bx is None:
                raise RuntimeError(f"Unknown book_index in interactions_train: {b}")
            emb_idx = bx_to_emb.get(bx)
            if emb_idx is not None:
                semantic_train_rows += 1
                excluded_by_user.setdefault(u, set()).add(emb_idx)
    if train_rows != 365398 or semantic_train_rows != 224183:
        print("TRAIN_INTERACTION_COUNT_MISMATCH", train_rows, semantic_train_rows, file=sys.stderr)
        return 1

    # GPU similarity + stable Top-20.
    device = torch.device("cuda")
    E = torch.from_numpy(np.asarray(book_mem)).to(device=device, dtype=torch.float32)
    torch.cuda.synchronize()
    gpu_after_load = gpu_state()
    ram_after_load = host_ram()
    torch.cuda.reset_peak_memory_stats()

    n_profiles = len(profile_users)
    rows_written = 0
    users_written = 0
    users_top20 = 0
    short_users: list[dict] = []
    available_counts: list[int] = []
    score_min = float("inf")
    score_max = float("-inf")
    score_sum = 0.0
    score_count = 0
    ram_min = ram_after_load["available_gb"]
    rss_peak = ram_after_load["process_rss_gb"]
    batches = 0
    nonfinite_scores = 0

    csv_f = tmp_csv.open("x", encoding="utf-8", newline="")
    writer = csv.writer(csv_f, lineterminator="\n")
    writer.writerow([
        "user_index", "bx_user_id", "rank", "bx_book_id", "embedding_index",
        "cosine_similarity", "in_stage4_book_universe",
    ])

    enc_start = time.perf_counter()
    with torch.inference_mode():
        for start in range(0, n_profiles, args.batch_size):
            end = min(start + args.batch_size, n_profiles)
            batch_users = profile_users[start:end]
            U = torch.from_numpy(np.asarray(user_mem[start:end], dtype=np.float32)).to(device=device)
            scores = U @ E.T  # (B, N)
            for local_i, u in enumerate(batch_users):
                excl = excluded_by_user.get(u)
                if excl:
                    idx_t = torch.tensor(list(excl), dtype=torch.long, device=device)
                    scores[local_i, idx_t] = float("-inf")
            # Stable descending sort: equal scores keep original embedding_index ascending.
            sorted_scores, sorted_idx = torch.sort(scores, dim=1, descending=True, stable=True)
            # Move only Top-K to CPU.
            k_per_user = []
            for local_i, u in enumerate(batch_users):
                excl_n = len(excluded_by_user.get(u, ()))
                avail = n_books - excl_n
                available_counts.append(avail)
                k = min(args.top_k, avail)
                k_per_user.append(k)
            max_k = max(k_per_user) if k_per_user else 0
            top_scores_cpu = sorted_scores[:, :max_k].detach().cpu().numpy()
            top_idx_cpu = sorted_idx[:, :max_k].detach().cpu().numpy()
            for local_i, u in enumerate(batch_users):
                k = k_per_user[local_i]
                if k < args.top_k:
                    short_users.append({
                        "user_index": u,
                        "bx_user_id": profile_bx_users[start + local_i],
                        "available_semantic_candidates": int(n_books - len(excluded_by_user.get(u, ()))),
                        "generated_count": int(k),
                    })
                else:
                    users_top20 += 1
                if k == 0:
                    continue
                users_written += 1
                scs = top_scores_cpu[local_i, :k]
                idxs = top_idx_cpu[local_i, :k]
                if not np.isfinite(scs).all():
                    nonfinite_scores += int((~np.isfinite(scs)).sum())
                    raise RuntimeError(f"Non-finite score in Top-20 for user {u}")
                for rank, (emb_idx, score) in enumerate(zip(idxs.tolist(), scs.tolist()), 1):
                    bid = emb_to_bx[int(emb_idx)]
                    writer.writerow([
                        u, profile_bx_users[start + local_i], rank, bid, int(emb_idx),
                        float(score), int(bid in stage4_bx_set),
                    ])
                    score_min = min(score_min, float(score))
                    score_max = max(score_max, float(score))
                    score_sum += float(score)
                    score_count += 1
                    rows_written += 1
            batches += 1
            if batches % 25 == 0:
                torch.cuda.synchronize()
                ram_now = host_ram()
                ram_min = min(ram_min, ram_now["available_gb"])
                rss_peak = max(rss_peak, ram_now["process_rss_gb"])
                print(
                    f"PROGRESS batches={batches} users={end}/{n_profiles} rows={rows_written} "
                    f"elapsed={time.perf_counter()-enc_start:.1f}s "
                    f"gpu_alloc={torch.cuda.memory_allocated()/1024**3:.3f}GB "
                    f"gpu_reserved={torch.cuda.memory_reserved()/1024**3:.3f}GB "
                    f"ram_avail={ram_now['available_gb']:.3f}GB",
                    flush=True,
                )
                if ram_now["available_gb"] < 0.08:
                    print("LOW_HOST_RAM_ABORT", ram_now, file=sys.stderr)
                    raise RuntimeError("Host available memory below 0.08 GB")
            del U, scores, sorted_scores, sorted_idx

    torch.cuda.synchronize()
    enc_sec = time.perf_counter() - enc_start
    gpu_peak_alloc = int(torch.cuda.max_memory_allocated())
    gpu_peak_reserved = int(torch.cuda.max_memory_reserved())
    gpu_after = gpu_state()
    ram_after = host_ram()
    ram_min = min(ram_min, ram_after["available_gb"])
    rss_peak = max(rss_peak, ram_after["process_rss_gb"])
    csv_f.flush()
    csv_f.close()
    tmp_csv.replace(out_csv)

    stats = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_mode": "full",
        "candidate_universe": {
            "name": "all_p1_semantic_books",
            "size": n_books,
            "in_stage4_book_universe": len(stage4_bx_set & set(emb_to_bx)),
            "outside_stage4_book_universe": n_books - len(stage4_bx_set & set(emb_to_bx)),
            "note": "无语义图书不进入语义候选集；未声称覆盖全库 270,997 或阶段四 149,734 完整候选空间",
        },
        "exclusion": {
            "source": "stage4_ncf/data/interactions_train.csv",
            "train_interactions_total": train_rows,
            "semantic_train_interactions": semantic_train_rows,
            "rule": "exclude all training interactions (any rating) that have a P1 semantic vector",
        },
        "users": {
            "profile_users": n_profiles,
            "top20_users": users_top20,
            "users_with_less_than_20": len(short_users),
            "short_users": short_users[:100],
            "available_semantic_candidates_min": min(available_counts),
            "available_semantic_candidates_median": float(np.median(available_counts)),
            "available_semantic_candidates_mean": round(float(np.mean(available_counts)), 3),
            "available_semantic_candidates_max": max(available_counts),
            "top20_success_rate": round(users_top20 / n_profiles, 6),
        },
        "recommendations": {
            "top_k": args.top_k,
            "rows_written": rows_written,
            "unique_users_in_csv": users_written,
            "score_min": round(score_min, 8) if score_count else None,
            "score_max": round(score_max, 8) if score_count else None,
            "score_mean": round(score_sum / score_count, 8) if score_count else None,
            "nonfinite_scores": nonfinite_scores,
            "tie_break": "torch.sort(stable=True, descending=True) keeps embedding_index ascending; P1 embedding_index order equals numeric bx_book_id ascending",
        },
        "timing": {
            "setup_before_encoding_sec": round(enc_start - run_start, 3),
            "encoding_sec": round(enc_sec, 3),
            "total_run_sec": round(time.perf_counter() - run_start, 3),
            "avg_ms_per_user": round(enc_sec * 1000.0 / n_profiles, 3),
        },
        "memory": {
            "gpu_before_load": gpu_before,
            "gpu_after_load": gpu_after_load,
            "gpu_peak_allocated_bytes": gpu_peak_alloc,
            "gpu_peak_reserved_bytes": gpu_peak_reserved,
            "gpu_peak_allocated_gb": round(gpu_peak_alloc / 1024**3, 3),
            "gpu_peak_reserved_gb": round(gpu_peak_reserved / 1024**3, 3),
            "gpu_after": gpu_after,
            "host_ram_before": ram_before,
            "host_ram_after_load": ram_after_load,
            "host_ram_after": ram_after,
            "host_ram_available_min_sampled_gb": round(ram_min, 3),
            "process_rss_peak_sampled_gb": round(rss_peak, 3),
        },
        "config": {
            "batch_size": args.batch_size,
            "device": "cuda",
            "similarity": "cosine (dot product of L2-normalized vectors)",
            "top_k": args.top_k,
        },
        "output": {
            "path": str(out_csv),
            "size_bytes": out_csv.stat().st_size,
            "sha256": sha256_file(out_csv),
        },
    }
    with out_stats.open("x", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print("TOP20_OK", "users", n_profiles, "rows", rows_written,
          "short_users", len(short_users), "gpu_peak_alloc_gb", stats["memory"]["gpu_peak_allocated_gb"],
          "gpu_peak_reserved_gb", stats["memory"]["gpu_peak_reserved_gb"],
          "host_ram_min_gb", stats["memory"]["host_ram_available_min_sampled_gb"],
          "elapsed_sec", stats["timing"]["encoding_sec"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
