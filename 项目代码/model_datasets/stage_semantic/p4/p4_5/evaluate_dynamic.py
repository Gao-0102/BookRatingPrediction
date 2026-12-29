# -*- coding: utf-8 -*-
"""P4-5.1 修复五：rec.semantic_dynamic 离线评估 v2（泄漏修正 + 指标口径明确）。

与 v1（results/p4_5_dynamic_eval.json，保留为历史记录）的差异：
1. **热门基线泄漏修正**：v1 基线直接用 train_positive 全量计数，其中包含
   300 个评估用户的留出正反馈目标（无时间戳的代理协议下目标混入训练统计），
   系统性抬高基线。v2 从热门计数中**剔除全部评估用户的交互行**后重算；
   语义回退补足（popular fill）同步使用修正后热门序，两侧口径一致。
2. **指标口径明确化**（v1 数值代码正确，但 v1 报告把平均命中数写成 10 倍）：
   - HitRate@20 = 至少命中 1 本的用户占比（用户级 0/1 均值）；
   - Precision@20 = 每用户 (Top-20 命中数 / 20) 的宏平均 = 平均命中数 / 20；
   - Recall@20 = 每用户 (命中数 / 该用户留出正反馈数) 的宏平均（v2 新增）；
   - MRR@20 = 首个命中排名倒数的宏平均；
   - 全部指标在保存前做一致性断言（P@20 == 平均命中/20，防分母错误复发）。
3. **协议命名如实**：holdout_positive_v2_leak_corrected——**代理留出协议**
   （ISBN 升序前 4 本仅为兴趣种子，不是真实时间顺序），不是真实时间预测。
4. 登记纪律：本脚本不改 t_model_registry（评估证据独立落盘，是否调整状态
   由人工验收决定）；`rec.semantic_dynamic` 保持 registered / online_usable=0。
5. 输出独立版本文件 p4_5_dynamic_eval_v2.json（不覆盖 v1）。

用法：
  python evaluate_dynamic.py               # v2 评估，输出结果
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "p4_3"))

from p4_3_common import connect, utcnow, atomic_json  # noqa: E402
from recommendation_worker import (  # noqa: E402
    Assets, rank_candidates, NEG_LAMBDA_DEFAULT, TRAIN_POS_PATH)

MODEL_ID = "rec.semantic_dynamic"
MODEL_VERSION = "v1.0.0-p4dynamic"
EVAL_USERS = 300
MIN_POSITIVES = 8
INTEREST_SUBSET = 4
TOP_K = 20

RESULTS_DIR = os.path.join(HERE, "results")
USER_ID_MAP_PATH = os.path.abspath(os.path.join(
    HERE, "..", "..", "..", "stage4_ncf", "mappings", "user_id_map.json"))
BOOK_ID_MAP_PATH = os.path.abspath(os.path.join(
    HERE, "..", "..", "..", "stage4_ncf", "mappings", "book_id_map.json"))


def _rating_weight(r):
    """与 events_api.py 口径一致：rating>=8 正向 (r-5)/5。"""
    return (r - 5) / 5.0


def metrics_at_k(ranked_bids, hits_set, k):
    """单用户 Top-K 指标（定义唯一权威实现，供单元测试复用）。

    - hit：Top-K 中命中 ≥1 本记 1；
    - hits：Top-K 命中数（0..min(k, |hits_set|)）；
    - precision = hits / k（分母恒为 K，与平均命中数恒差一个 K 倍）；
    - recall = hits / |hits_set|（留出集非空时）；
    - reciprocal_rank = 1/首个命中排名（无命中为 0）。
    """
    top = ranked_bids[:k]
    hit_ranks = [i for i, b in enumerate(top, 1) if b in hits_set]
    n = len(hit_ranks)
    return {
        "hit": 1 if n else 0,
        "hits": n,
        "precision": n / k,
        "recall": n / len(hits_set) if hits_set else 0.0,
        "reciprocal_rank": 1.0 / hit_ranks[0] if hit_ranks else 0.0,
    }


# 兼容旧名（内部/测试引用）
_metrics_at_k = metrics_at_k


def leak_corrected_popularity(exclude_user_indexes, log):
    """泄漏修正的全局热门序：剔除评估用户交互行后重算（确定性排序）。

    口径与 Worker 全局热门一致（train_positive 正向交互计数降序、
    bx_book_id 数值升序），仅多一步"剔除评估用户"。
    """
    import json as _json
    with open(BOOK_ID_MAP_PATH, encoding="utf-8") as f:
        bmap = _json.load(f)
    idx_to_bx = {v["model_book_index"]: bx for bx, v in bmap.items()}
    from collections import Counter
    cnt = Counter()
    with open(TRAIN_POS_PATH, encoding="utf-8") as f:
        header = f.readline()
        cols = header.lstrip("﻿").strip().split(",")
        ui = cols.index("user_index")
        bi = cols.index("book_index")
        for line in f:
            parts = line.rstrip("\n").split(",")
            if int(parts[ui]) in exclude_user_indexes:
                continue
            cnt[int(parts[bi])] += 1
    ranked = sorted(((idx_to_bx[i], c) for i, c in cnt.items()
                     if i in idx_to_bx), key=lambda x: (-x[1], int(x[0])))
    log(f"leak-corrected popularity: {len(ranked)} books "
        f"(excluded {len(exclude_user_indexes)} eval users' rows)")
    return [b for b, _c in ranked]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-users", type=int, default=EVAL_USERS)
    args = ap.parse_args()

    def log(msg):
        print(f"[{utcnow().isoformat(sep=' ')}] {msg}", flush=True)

    log("loading assets (embeddings/mappings/popularity) ...")
    assets = Assets(log)

    conn = connect()
    cur = conn.cursor()
    log("loading positive ratings (rating>=8) ...")
    cur.execute("SELECT user_id, isbn, rating FROM bx_ratings_clean "
                "WHERE rating>=8 ORDER BY user_id, isbn")
    by_user = {}
    for uid, isbn, r in cur.fetchall():
        bid = assets.isbn_to_bid.get(isbn)
        if bid and bid in assets.bid_to_idx:
            by_user.setdefault(uid, []).append((isbn, bid, r))
    conn.close()

    pool = [u for u in sorted(by_user)
            if len(by_user[u]) >= MIN_POSITIVES]
    log(f"eligible users: {len(pool)} "
        f"(>= {MIN_POSITIVES} mapped positives)")
    if not pool:
        sys.exit("no eligible users")
    # 确定性等距抽样（与 v1 同规则，可复现）
    if len(pool) > args.eval_users:
        step = len(pool) / args.eval_users
        users = [pool[int(i * step)] for i in range(args.eval_users)]
    else:
        users = pool
    log(f"eval users: {len(users)}")

    # 泄漏修正：把评估用户映射为 stage4 模型索引，从热门统计中剔除
    # （bx_ratings_clean.user_id 为整型列，user_id_map.json 的 key 为字符串）
    with open(USER_ID_MAP_PATH, encoding="utf-8") as f:
        user_map = json.load(f)
    exclude_idx = {user_map[str(u)] for u in users if str(u) in user_map}
    missing = [u for u in users if str(u) not in user_map]
    if missing:
        log(f"WARNING: {len(missing)} eval users missing in user_id_map, "
            "they are not excluded from popularity counts")
    popular_corrected = [b for b in leak_corrected_popularity(
        exclude_idx, log) if b in assets.bid_to_idx]

    dyn_m = {"hit": 0, "hits": 0.0, "precision": 0.0, "recall": 0.0, "rr": 0.0}
    pop_m = {"hit": 0, "hits": 0.0, "precision": 0.0, "recall": 0.0, "rr": 0.0}
    n_h = []
    per_user = []
    t0 = time.perf_counter()
    for i, uid in enumerate(users, 1):
        pos = by_user[uid]  # 已按 isbn 排序（SQL ORDER BY；仅作代理切分）
        s = pos[:INTEREST_SUBSET]
        h = pos[INTEREST_SUBSET:]
        h_bids = {bid for _isbn, bid, _r in h}
        n_h.append(len(h_bids))
        contrib = {bid: _rating_weight(r) for _isbn, bid, r in s}
        exclude = {bid for _isbn, bid, _r in s}
        items, mode = rank_candidates(contrib, exclude, assets, TOP_K,
                                      popular_bids=popular_corrected)
        dyn_bids = [it["book_id"] for it in items]
        pop_bids = [b for b in popular_corrected if b not in exclude][:TOP_K]
        dm = metrics_at_k(dyn_bids, h_bids, TOP_K)
        pm = metrics_at_k(pop_bids, h_bids, TOP_K)
        for m, x in ((dyn_m, dm), (pop_m, pm)):
            m["hit"] += x["hit"]; m["hits"] += x["hits"]
            m["precision"] += x["precision"]; m["recall"] += x["recall"]
            m["rr"] += x["reciprocal_rank"]
        per_user.append({"user_id": uid, "n_holdout": len(h_bids),
                         "mode": mode, "dyn_hits": dm["hits"],
                         "pop_hits": pm["hits"]})
        if i % 50 == 0:
            log(f"  {i}/{len(users)} users done ({time.perf_counter()-t0:.0f}s)")

    n = len(users)

    def _avg(m, key):
        return m[key] / n

    result = {
        "schema_version": "p4_5.dynamic_eval.v2",
        "generated_at": utcnow().isoformat(),
        "model_id": MODEL_ID, "model_version": MODEL_VERSION,
        "protocol": {
            "name": "holdout_positive_v2_leak_corrected_proxy",
            "type": "代理留出协议（非真实时间预测）：无时间戳，ISBN 升序前 4 本"
                    "仅为兴趣种子切分，不构成时间先后",
            "eval_users": n,
            "user_selection": "sorted by user_id, evenly spaced (deterministic)",
            "min_mapped_positives": MIN_POSITIVES,
            "interest_subset": INTEREST_SUBSET,
            "interest_weight_rule": "rating>=8: +(r-5)/5 (same as events_api)",
            "exclude_set": "interest subset only (offline proxy; online also "
                           "excludes all rated books — no timestamps available)",
            "ranking": "worker rank_candidates (cosine desc, bx_book_id asc "
                       "on ties) + popular fill",
            "baseline_leak_correction":
                "popularity counts exclude ALL eval users' train_positive rows "
                "(v1 included holdout targets -> inflated baseline); "
                "popular fill uses the corrected order on both sides",
            "neg_lambda": NEG_LAMBDA_DEFAULT,
            "top_k": TOP_K,
            "note": "offline proxy protocol; not real future behavior",
        },
        "metric_definitions": {
            "hit_rate_at_k": "share of users with >=1 hit in Top-K (macro mean of user-level 0/1)",
            "precision_at_k": "macro mean of (hits in Top-K) / K; equals avg_hits_per_user / K",
            "recall_at_k": "macro mean of (hits in Top-K) / |user holdout positives|",
            "mrr_at_k": "macro mean of 1/rank of first hit (0 if no hit)",
            "avg_hits_per_user": "macro mean of absolute hit count in Top-K",
        },
        "metrics": {
            "dynamic_semantic": {
                "hit_rate_at_k": _avg(dyn_m, "hit"),
                "precision_at_k": _avg(dyn_m, "precision"),
                "recall_at_k": _avg(dyn_m, "recall"),
                "mrr_at_k": _avg(dyn_m, "rr"),
                "avg_hits_per_user": _avg(dyn_m, "hits"),
            },
            "popularity_baseline_leak_corrected": {
                "hit_rate_at_k": _avg(pop_m, "hit"),
                "precision_at_k": _avg(pop_m, "precision"),
                "recall_at_k": _avg(pop_m, "recall"),
                "mrr_at_k": _avg(pop_m, "rr"),
                "avg_hits_per_user": _avg(pop_m, "hits"),
            },
            "avg_holdout_positives": sum(n_h) / n,
        },
        "mode_counts": {
            "semantic_interest": sum(1 for p in per_user if p["mode"] == "semantic_interest"),
            "popular_fallback": sum(1 for p in per_user if p["mode"] == "popular_fallback"),
        },
    }

    # ---- 指标一致性断言（防分母错误复发）----
    for side in ("dynamic_semantic", "popularity_baseline_leak_corrected"):
        m = result["metrics"][side]
        assert abs(m["precision_at_k"] * TOP_K - m["avg_hits_per_user"]) < 1e-9, \
            f"{side}: Precision@20 与平均命中数/20 不一致"
        assert 0 <= m["hit_rate_at_k"] <= 1 and 0 <= m["precision_at_k"] <= 1

    dm = result["metrics"]["dynamic_semantic"]
    pm = result["metrics"]["popularity_baseline_leak_corrected"]
    result["verdict"] = {
        "dynamic_ge_popularity_hit_rate": dm["hit_rate_at_k"] >= pm["hit_rate_at_k"],
        "dynamic_ge_popularity_precision": dm["precision_at_k"] >= pm["precision_at_k"],
        "dynamic_ge_popularity_recall": dm["recall_at_k"] >= pm["recall_at_k"],
    }
    result["verdict"]["pass"] = all(result["verdict"].values())

    os.makedirs(RESULTS_DIR, exist_ok=True)
    out_json = os.path.join(RESULTS_DIR, "p4_5_dynamic_eval_v2.json")
    atomic_json(out_json, result)
    atomic_json(os.path.join(RESULTS_DIR, "p4_5_dynamic_eval_v2_per_user.json"),
                per_user)

    log(f"dynamic : Hit@20={dm['hit_rate_at_k']:.4f} P@20={dm['precision_at_k']:.4f} "
        f"R@20={dm['recall_at_k']:.4f} MRR@20={dm['mrr_at_k']:.4f} "
        f"avgHits={dm['avg_hits_per_user']:.4f}")
    log(f"popular*: Hit@20={pm['hit_rate_at_k']:.4f} P@20={pm['precision_at_k']:.4f} "
        f"R@20={pm['recall_at_k']:.4f} MRR@20={pm['mrr_at_k']:.4f} "
        f"avgHits={pm['avg_hits_per_user']:.4f}  (leak-corrected)")
    log(f"modes: {result['mode_counts']}  verdict pass={result['verdict']['pass']}")
    log(f"saved: {out_json}")
    log("registry untouched (P4-5.1 discipline: status change needs manual acceptance)")


if __name__ == "__main__":
    main()
