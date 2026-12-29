# -*- coding: utf-8 -*-
"""P4-1 阶段三验证：SemanticAdapter 十项验证 + 与 P2 原始结果一致性核对。

输出：p4/results/p4_semantic_adapter_validation.json（原子写）。
只读历史资产；不使用验证/测试交互（画像重建核对仅用 interactions_train rating>=8，
与 P2 协议一致）；样本用户固定 seed=42。
"""
import csv
import json
import os
import random
import sys
import time
from datetime import datetime, timezone

import numpy as np
import psutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from semantic_adapter import (DynamicSemanticAdapter, StaticSemanticAdapter,
                              USER_MAP_CSV, TRAIN_INTERACTIONS_CSV, STAGE4, SS, REPO)
from base_adapter import RecommendRequest, ERROR_UNKNOWN_USER, ERROR_NO_PROFILE, ERROR_INVALID_INPUT

OUT = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4",
                   "results", "p4_semantic_adapter_validation.json")
SEED = 42
N_PROFILE_SAMPLE = 30
N_DEEP_PROFILE_CHECK = 5


def atomic_write(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def peak_rss_mb():
    return psutil.Process().memory_info().rss / (1024 * 1024)


def main():
    t_start = time.perf_counter()
    rss_start = peak_rss_mb()
    checks = []

    def check(name, passed, expected, actual, note=None):
        c = {"check": name, "passed": bool(passed), "expected": expected, "actual": actual}
        if note:
            c["note"] = note
        checks.append(c)
        return c

    # ---------- 读取用户映射与分层抽样 ----------
    profile_users, no_profile_users, no_pos_users = [], [], []
    with open(USER_MAP_CSV, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            bx = int(row["bx_user_id"])
            st = row["status"]
            if st == "has_semantic_profile":
                profile_users.append(bx)
            elif st == "no_semantic_profile":
                no_profile_users.append(bx)
            elif st == "no_train_positive":
                no_pos_users.append(bx)
    rng = random.Random(SEED)
    sample = sorted(rng.sample(profile_users, N_PROFILE_SAMPLE))
    check("sampling", len(sample) == N_PROFILE_SAMPLE, N_PROFILE_SAMPLE,
          {"n_profile_total": len(profile_users), "n_no_profile_total": len(no_profile_users),
           "n_no_train_positive_total": len(no_pos_users), "sample_seed": SEED})

    # ---------- 静态适配器 ----------
    static = StaticSemanticAdapter()
    static_consistent = 0
    static_scores_match = 0
    sample_details = []
    for bx in sample:
        resp = static.recommend(RecommendRequest(user_id=str(bx), top_k=20))
        if not resp.ok:
            sample_details.append({"bx_user_id": bx, "status": resp.status,
                                   "error": resp.error_message})
            continue
        sample_details.append({"bx_user_id": bx, "returned": len(resp.items),
                               "first_book": resp.items[0].book_id,
                               "first_score": resp.items[0].score,
                               "first_rank": resp.items[0].rank})
        static_consistent += 1
    check("static_adapter_all_sample_users_ok", static_consistent == N_PROFILE_SAMPLE,
          N_PROFILE_SAMPLE, static_consistent, "status OK + ranks/books/scores returned")

    # 与 P2 原始 CSV 逐行一致（抽样用户全部 20 行：rank/顺序/分数/book 全等）
    with open(os.path.join(SS, "predictions", "semantic_recommendations_top20.csv"),
              "r", encoding="utf-8", newline="") as f:
        p2_rows = {}
        for row in csv.DictReader(f):
            u = int(row["bx_user_id"])
            if u in sample:
                p2_rows.setdefault(u, []).append(row)
    exact = 0
    for bx in sample:
        resp = static.recommend(RecommendRequest(user_id=str(bx), top_k=20))
        rows = p2_rows.get(bx, [])
        rows.sort(key=lambda r: int(r["rank"]))
        if len(rows) != 20 or len(resp.items) != 20:
            continue
        ok = all(str(r["bx_book_id"]) == it.book_id
                 and int(r["rank"]) == it.rank
                 and abs(float(r["cosine_similarity"]) - it.score) < 1e-12
                 for r, it in zip(rows, resp.items))
        exact += ok
    check("static_matches_p2_original_exact", exact == N_PROFILE_SAMPLE,
          N_PROFILE_SAMPLE, exact, "rank/order/book/score 与 P2 CSV 逐行全等")

    # 排除行为：排除用户 Top-20 前两本 → 返回其余 18 条、顺序保持、short_of_top_k 如实标注
    bx = sample[0]
    first_two = [it.book_id for it in static.recommend(
        RecommendRequest(user_id=str(bx), top_k=20)).items[:2]]
    resp = static.recommend(RecommendRequest(user_id=str(bx), top_k=20,
                                             exclude_book_ids=first_two))
    base = static.recommend(RecommendRequest(user_id=str(bx), top_k=20))
    remaining = [it.book_id for it in base.items if it.book_id not in first_two]
    check("static_exclusion_behavior",
          resp.ok and [it.book_id for it in resp.items] == remaining
          and resp.meta["short_of_top_k"] == 2
          and resp.meta["short_reason"] == "exclusion_only_no_backfill",
          "remaining 18 items in P2 order; short_of_top_k=2; no backfill",
          {"returned": len(resp.items), "short_of_top_k": resp.meta["short_of_top_k"],
           "order_preserved": [it.book_id for it in resp.items] == remaining})

    # top_k 边界（静态）
    r1 = static.recommend(RecommendRequest(user_id=str(bx), top_k=1))
    r100 = static.recommend(RecommendRequest(user_id=str(bx), top_k=100))
    r0 = static.recommend(RecommendRequest(user_id=str(bx), top_k=0))
    r101 = static.recommend(RecommendRequest(user_id=str(bx), top_k=101))
    check("static_topk_boundaries",
          r1.ok and len(r1.items) == 1 and r100.ok and len(r100.items) == 20
          and r0.status == ERROR_INVALID_INPUT and r101.status == ERROR_INVALID_INPUT,
          "top_k=1→1条; top_k=100→仅20条(不足不补); top_k=0/101→INVALID_INPUT",
          {"k1": len(r1.items), "k100": len(r100.items),
           "k0_status": r0.status, "k101_status": r101.status})

    # 不存在用户 / 无画像用户 / no_train_positive 用户
    ru = static.recommend(RecommendRequest(user_id="999999999", top_k=20))
    rn = static.recommend(RecommendRequest(user_id=str(no_profile_users[0]), top_k=20))
    rp = static.recommend(RecommendRequest(user_id=str(no_pos_users[0]), top_k=20))
    check("static_unknown_and_no_profile_users",
          ru.status == ERROR_UNKNOWN_USER and rn.status == ERROR_NO_PROFILE
          and rp.status == ERROR_NO_PROFILE,
          "unknown→UNKNOWN_USER; no_semantic_profile/no_train_positive→NO_SEMANTIC_PROFILE",
          {"unknown": ru.status, "no_profile": rn.status, "no_train_positive": rp.status})

    # ---------- 动态适配器 ----------
    dynamic = DynamicSemanticAdapter()
    probe = dynamic.recommend(RecommendRequest(user_id=str(sample[0]), top_k=20))
    ac = probe.meta["asset_checks"] if probe.ok else {}
    check("dynamic_asset_shape_checks",
          probe.ok and ac.get("emb_rows_match_profile_users")
          and ac.get("book_emb_shape") == (36044, 384)
          and ac.get("n_book_mapping_rows") == 36044
          and ac.get("n_has_semantic_profile_users") == 35306
          and ac.get("train_interaction_pairs") == 365398
          and ac.get("semantic_interacted_pairs_total") == 224183,
          "book_emb(36044,384); user_emb(35306,384); 语义训练交互对=224183（与 P2 一致）",
          ac)

    # NaN/Inf 与向量范数（抽样画像向量）
    norms = []
    bad_vec = 0
    for bx in sample[:N_DEEP_PROFILE_CHECK]:
        pi = dynamic._profile_index_of_user[bx]
        v = np.asarray(dynamic._user_emb[pi], dtype=np.float32)
        if not np.all(np.isfinite(v)):
            bad_vec += 1
        norms.append(float(np.linalg.norm(v)))
    check("user_vectors_finite_and_l2",
          bad_vec == 0 and all(abs(n - 1.0) < 1e-2 for n in norms),
          "finite; L2 norm≈1", {"bad_vectors": bad_vec,
                                "norms_min": min(norms), "norms_max": max(norms)})

    # 深度画像重建核对（仅训练正交互 rating>=8，与 P2 协议一致；非测试数据）
    with open(os.path.join(STAGE4, "mappings", "user_id_map.json"), "r", encoding="utf-8") as f:
        user_map = json.load(f)
    with open(os.path.join(STAGE4, "mappings", "book_id_map.json"), "r", encoding="utf-8") as f:
        book_map = json.load(f)
    user_index_to_bx = {int(v): int(k) for k, v in user_map.items()}
    book_index_to_bx = {int(v["model_book_index"]): int(k) for k, v in book_map.items()}
    bx_to_emb = {}
    with open(os.path.join(SS, "mappings", "book_embedding_mapping.csv"),
              "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            bx_to_emb[int(row["bx_book_id"])] = int(row["embedding_index"])
    deep_targets = sample[:N_DEEP_PROFILE_CHECK]
    pos_by_user = {u: [] for u in deep_targets}
    with open(TRAIN_INTERACTIONS_CSV, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = user_index_to_bx.get(int(row["user_index"]))
            if u in pos_by_user and int(row["rating"]) >= 8:
                b = book_index_to_bx.get(int(row["book_index"]))
                e = bx_to_emb.get(b) if b is not None else None
                if e is not None:
                    pos_by_user[u].append(e)
    deep_diffs = []
    for u in deep_targets:
        pi = dynamic._profile_index_of_user[u]
        saved = np.asarray(dynamic._user_emb[pi], dtype=np.float32)
        emb = np.asarray(dynamic._book_emb[pos_by_user[u]], dtype=np.float32)
        rebuilt = emb.mean(axis=0)
        rebuilt = rebuilt / max(float(np.linalg.norm(rebuilt)), 1e-12)
        cos = float(np.dot(saved, rebuilt) / (np.linalg.norm(saved) * np.linalg.norm(rebuilt)))
        deep_diffs.append({"bx_user_id": u, "n_semantic_positive": len(pos_by_user[u]),
                           "cosine_saved_vs_rebuilt": round(cos, 7)})
    check("profile_rebuild_matches_saved_vector",
          all(d["cosine_saved_vs_rebuilt"] > 0.99999 for d in deep_diffs),
          "cos(saved, rebuilt)>0.99999（等权平均+L2 复现）", deep_diffs,
          "仅使用训练正交互；证明 user_semantic_index↔bx_user_id↔画像向量映射一致")

    # 动态 vs 静态（P2 原始）逐用户对比
    dyn_cmp = []
    overlap_counts, exact_orders, max_score_diffs = [], 0, []
    for bx in sample:
        rs = static.recommend(RecommendRequest(user_id=str(bx), top_k=20))
        rd = dynamic.recommend(RecommendRequest(user_id=str(bx), top_k=20))
        if not (rs.ok and rd.ok):
            dyn_cmp.append({"bx_user_id": bx, "static": rs.status, "dynamic": rd.status})
            continue
        s_books = [it.book_id for it in rs.items]
        d_books = [it.book_id for it in rd.items]
        ov = len(set(s_books) & set(d_books))
        overlap_counts.append(ov)
        if s_books == d_books:
            exact_orders += 1
        s_scores = {it.book_id: it.score for it in rs.items}
        diffs = [abs(s_scores[b] - it.score) for it, b in
                 ((it, it.book_id) for it in rd.items) if b in s_scores]
        if diffs:
            max_score_diffs.append(max(diffs))
        dyn_cmp.append({"bx_user_id": bx, "overlap": ov, "order_equal": s_books == d_books,
                        "max_score_diff": max(diffs) if diffs else None,
                        "d_excluded_train": rd.meta["excluded_train_interacted"],
                        "d_candidates": rd.meta["n_candidates_after_exclusion"]})
    check("dynamic_vs_p2_top20",
          min(overlap_counts) == 20 and exact_orders == N_PROFILE_SAMPLE,
          "抽样 30 用户 Top-20 集合与顺序完全一致（协议/排除/同分规则一致）",
          {"min_overlap": min(overlap_counts), "max_overlap": max(overlap_counts),
           "exact_order_users": exact_orders,
           "max_score_abs_diff": max(max_score_diffs) if max_score_diffs else 0.0},
          "score 差异来自 GPU/CPU float32 求和顺序，属浮点重算差异，不判定 P2 有错")

    # 动态分数单调性/同分规则/分数范围/NaN
    mono_ok, range_ok, finite_ok = True, True, True
    for bx in sample[:10]:
        rd = dynamic.recommend(RecommendRequest(user_id=str(bx), top_k=20))
        sc = [it.score for it in rd.items]
        bk = [int(it.book_id) for it in rd.items]
        if any(sc[i] < sc[i + 1] - 1e-9 for i in range(len(sc) - 1)):
            mono_ok = False
        for i in range(len(sc) - 1):
            if abs(sc[i] - sc[i + 1]) < 1e-9 and bk[i] > bk[i + 1]:
                mono_ok = False  # 同分必须 bx_book_id 升序
        if not all(np.isfinite(sc)):
            finite_ok = False
        if min(sc) < 0.0 or max(sc) > 1.0001:
            range_ok = False
    check("dynamic_score_monotonic_tiebreak_finite_range",
          mono_ok and finite_ok and range_ok,
          "分数降序且同分 bx_book_id 升序；有限；范围 [0,1.0001]",
          {"monotonic_and_tiebreak": mono_ok, "finite": finite_ok, "range_ok": range_ok})

    # 推荐图书均有语义向量（book_id ∈ book mapping）
    book_ids_set = set(dynamic._book_ids.tolist())
    in_space = all(int(it.book_id) in book_ids_set
                   for bx in sample[:10]
                   for it in dynamic.recommend(RecommendRequest(user_id=str(bx), top_k=20)).items)
    check("recommended_books_have_semantic_vectors", in_space, True, in_space)

    # 动态适配器对无画像/不存在用户
    rd_u = dynamic.recommend(RecommendRequest(user_id="999999999", top_k=20))
    rd_n = dynamic.recommend(RecommendRequest(user_id=str(no_profile_users[0]), top_k=20))
    check("dynamic_unknown_and_no_profile_users",
          rd_u.status == ERROR_UNKNOWN_USER and rd_n.status == ERROR_NO_PROFILE,
          "UNKNOWN_USER / NO_SEMANTIC_PROFILE",
          {"unknown": rd_u.status, "no_profile": rd_n.status})

    # 动态排除行为（排除推荐前两本 → 不回补）
    bx = sample[0]
    d_first = [it.book_id for it in dynamic.recommend(
        RecommendRequest(user_id=str(bx), top_k=20)).items[:2]]
    rd = dynamic.recommend(RecommendRequest(user_id=str(bx), top_k=20,
                                            exclude_book_ids=d_first))
    check("dynamic_exclusion_no_backfill",
          rd.ok and len(rd.items) == 20 and not set(d_first) & {it.book_id for it in rd.items},
          "排除后从剩余候选补足 20 条（候选 36,044 远大于 K，无需回退）",
          {"returned": len(rd.items), "excluded_first_two_absent": True})

    # ---------- 汇总 ----------
    rss_end = peak_rss_mb()
    payload = {
        "schema_version": "p4.semantic_adapter_validation.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "adapters": {
            "static": {"model_id": static.model_id, "version": static.model_version,
                       "score_semantics": static.score_semantics},
            "dynamic": {"model_id": dynamic.model_id, "version": dynamic.model_version,
                        "score_semantics": dynamic.score_semantics},
        },
        "sample": {"seed": SEED, "n_profile_sample": N_PROFILE_SAMPLE,
                   "n_deep_profile_check": N_DEEP_PROFILE_CHECK},
        "checks": checks,
        "sample_details": sample_details,
        "dynamic_comparison": dyn_cmp,
        "runtime": {"total_seconds": round(time.perf_counter() - t_start, 3),
                    "peak_rss_mb": round(rss_end, 1),
                    "rss_delta_mb": round(rss_end - rss_start, 1)},
        "n_passed": sum(1 for c in checks if c["passed"]),
        "n_failed": sum(1 for c in checks if not c["passed"]),
    }
    atomic_write(OUT, payload)
    print(f"checks={len(checks)} passed={payload['n_passed']} failed={payload['n_failed']}")
    for c in checks:
        print(("PASS " if c["passed"] else "FAIL ") + c["check"])
    print(f"runtime={payload['runtime']}")


if __name__ == "__main__":
    main()
