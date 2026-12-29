# -*- coding: utf-8 -*-
"""P4-5 修复任务：rec.semantic_dynamic 离线评估（留出正反馈协议）。

背景：P4-5 交付时 rec.semantic_dynamic 为 registered/未评估。本脚本按
"留出正反馈"代理协议做一次正式离线评估，与全局热门基线对比：
- 动态在 HitRate@20 与 Precision@20 均不低于热门基线 → 模型登记升级
  validated（并写登记事件）；
- 未达标 → 仅将 evaluation_status 升级为 evaluated（"已评估"），
  model_status 保持 registered（"未通过验证，不声称优于基线"），
  并写登记事件记录评估证据（P4-1 纪律：不虚报状态）。
--apply-status 控制是否写库；不带参数只评估输出结果。

协议（如实记录，属离线代理，非真实未来行为）：
1. 用户池：bx_ratings_clean 中显式评分 >=8（正向）且映射到语义目录
   （book_embedding_mapping，36,044 本）的正反馈图书数 >=8 的用户；
   确定性抽样：按 user_id 升序等距取 EVAL_USERS 个；
2. 每用户：正向图书按 isbn 升序排序，前 4 本模拟"行为事件"
   （权重与 API 口径一致：rating 8/9/10 -> +0.6/+0.8/+1.0），
   其余作为留出正反馈 H（评估目标）；
3. 排除集 = 仅兴趣子集 S（模拟"已看过"；线上还会排除全部已评分图书，
   无时间戳无法区分"看过但未表达偏好"，如实记录为协议限制）；
4. 推荐生成复用线上 Worker 的同一实现 rank_candidates（余弦 + 同分
   bx_book_id 数值升序 + 热门补足），Top-K=20；
5. 基线：全局热门（train_positive 统计，限定语义目录内、同样排除 S）；
6. 指标：HitRate@20（有命中的用户占比）、Precision@20（命中数/20 均值）、
   MRR@20、平均命中数；动态 vs 热门逐用户同协议对比。

用法：
  python evaluate_dynamic.py               # 只评估，输出结果
  python evaluate_dynamic.py --apply-status  # 达标时升级模型登记状态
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

from p4_3_common import connect, utcnow  # noqa: E402
from recommendation_worker import Assets, rank_candidates  # noqa: E402

MODEL_ID = "rec.semantic_dynamic"
MODEL_VERSION = "v1.0.0-p4dynamic"
EVAL_USERS = 300
MIN_POSITIVES = 8
INTEREST_SUBSET = 4
TOP_K = 20

RESULTS_DIR = os.path.join(HERE, "results")
REPORTS_DIR = os.path.join(HERE, "reports")


def _rating_weight(r):
    """与 events_api.py 口径一致：rating>=8 正向 (r-5)/5。"""
    return (r - 5) / 5.0


def _metrics_at_k(ranked_bids, hits_set, k):
    top = ranked_bids[:k]
    hits = [i for i, b in enumerate(top, 1) if b in hits_set]
    n = len(hits)
    return {
        "hit": 1 if n else 0,
        "hits": n,
        "precision": n / k,
        "reciprocal_rank": 1.0 / hits[0] if hits else 0.0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply-status", action="store_true",
                    help="动态优于基线时，升级模型登记为 evaluated/validated")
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
    # 确定性等距抽样
    if len(pool) > args.eval_users:
        step = len(pool) / args.eval_users
        users = [pool[int(i * step)] for i in range(args.eval_users)]
    else:
        users = pool
    log(f"eval users: {len(users)}")

    # 语义目录内热门序（与热门基线同候选空间）
    popular_sem = [b for b in assets.popular_bids if b in assets.bid_to_idx]

    dyn_m = {"hit": 0, "hits": 0.0, "precision": 0.0, "rr": 0.0}
    pop_m = {"hit": 0, "hits": 0.0, "precision": 0.0, "rr": 0.0}
    n_h = []
    per_user = []
    t0 = time.perf_counter()
    for i, uid in enumerate(users, 1):
        pos = by_user[uid]  # 已按 isbn 排序（SQL ORDER BY）
        s = pos[:INTEREST_SUBSET]
        h = pos[INTEREST_SUBSET:]
        h_bids = {bid for _isbn, bid, _r in h}
        n_h.append(len(h_bids))
        contrib = {bid: _rating_weight(r) for _isbn, bid, r in s}
        exclude = {bid for _isbn, bid, _r in s}
        items, mode = rank_candidates(contrib, exclude, assets, TOP_K)
        dyn_bids = [it["book_id"] for it in items]
        pop_bids = [b for b in popular_sem if b not in exclude][:TOP_K]
        dm = _metrics_at_k(dyn_bids, h_bids, TOP_K)
        pm = _metrics_at_k(pop_bids, h_bids, TOP_K)
        dyn_m["hit"] += dm["hit"]; dyn_m["hits"] += dm["hits"]
        dyn_m["precision"] += dm["precision"]; dyn_m["rr"] += dm["reciprocal_rank"]
        pop_m["hit"] += pm["hit"]; pop_m["hits"] += pm["hits"]
        pop_m["precision"] += pm["precision"]; pop_m["rr"] += pm["reciprocal_rank"]
        per_user.append({"user_id": uid, "n_holdout": len(h_bids),
                         "mode": mode, "dyn_hits": dm["hits"],
                         "pop_hits": pm["hits"]})
        if i % 50 == 0:
            log(f"  {i}/{len(users)} users done ({time.perf_counter()-t0:.0f}s)")

    n = len(users)
    result = {
        "schema_version": "p4_5.dynamic_eval.v1",
        "generated_at": utcnow().isoformat(),
        "model_id": MODEL_ID, "model_version": MODEL_VERSION,
        "protocol": {
            "name": "holdout_positive_v1",
            "eval_users": n, "user_selection": "sorted by user_id, evenly spaced",
            "min_mapped_positives": MIN_POSITIVES,
            "interest_subset": INTEREST_SUBSET,
            "interest_weight_rule": "rating>=8: +(r-5)/5 (same as events_api)",
            "exclude_set": "interest subset only (offline proxy; online also "
                           "excludes all rated books — no timestamps available)",
            "ranking": "worker rank_candidates (cosine desc, bx_book_id asc "
                       "on ties) + popular fill",
            "top_k": TOP_K,
            "note": "offline proxy protocol; not real future behavior",
        },
        "metrics": {
            "dynamic_semantic": {
                "hit_rate_at_k": dyn_m["hit"] / n,
                "precision_at_k": dyn_m["precision"] / n,
                "mrr_at_k": dyn_m["rr"] / n,
                "avg_hits_per_user": dyn_m["hits"] / n,
            },
            "popularity_baseline": {
                "hit_rate_at_k": pop_m["hit"] / n,
                "precision_at_k": pop_m["precision"] / n,
                "mrr_at_k": pop_m["rr"] / n,
                "avg_hits_per_user": pop_m["hits"] / n,
            },
            "avg_holdout_positives": sum(n_h) / n,
        },
        "mode_counts": {
            "semantic_interest": sum(1 for p in per_user if p["mode"] == "semantic_interest"),
            "popular_fallback": sum(1 for p in per_user if p["mode"] == "popular_fallback"),
        },
    }
    result["verdict"] = {
        "dynamic_ge_popularity_hit_rate":
            result["metrics"]["dynamic_semantic"]["hit_rate_at_k"]
            >= result["metrics"]["popularity_baseline"]["hit_rate_at_k"],
        "dynamic_ge_popularity_precision":
            result["metrics"]["dynamic_semantic"]["precision_at_k"]
            >= result["metrics"]["popularity_baseline"]["precision_at_k"],
    }
    result["verdict"]["pass"] = all(result["verdict"].values())

    os.makedirs(RESULTS_DIR, exist_ok=True)
    out_json = os.path.join(RESULTS_DIR, "p4_5_dynamic_eval.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    with open(os.path.join(RESULTS_DIR, "p4_5_dynamic_eval_per_user.json"), "w",
              encoding="utf-8") as f:
        json.dump(per_user, f, ensure_ascii=False)

    m = result["metrics"]
    log(f"dynamic : Hit@20={m['dynamic_semantic']['hit_rate_at_k']:.4f} "
        f"P@20={m['dynamic_semantic']['precision_at_k']:.4f} "
        f"MRR@20={m['dynamic_semantic']['mrr_at_k']:.4f}")
    log(f"popular : Hit@20={m['popularity_baseline']['hit_rate_at_k']:.4f} "
        f"P@20={m['popularity_baseline']['precision_at_k']:.4f} "
        f"MRR@20={m['popularity_baseline']['mrr_at_k']:.4f}")
    log(f"modes: {result['mode_counts']}  verdict pass={result['verdict']['pass']}")
    log(f"saved: {out_json}")

    if args.apply_status:
        _apply_status(result, log)


def _apply_status(result, log):
    """记录评估结论（幂等：evaluation_status 已是 evaluated 则跳过）。

    达标（动态 >= 热门基线 on Hit@20 & P@20）→ model_status='validated'；
    未达标 → model_status 保持 'registered'，仅 evaluation_status='evaluated'。
    """
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT model_status, evaluation_status FROM t_model_registry "
                "WHERE model_id=%s AND version=%s", (MODEL_ID, MODEL_VERSION))
    row = cur.fetchone()
    if not row:
        sys.exit("model not registered")
    if row[1] == "evaluated":
        log("registry already evaluated, skip")
        conn.close()
        return
    passed = result["verdict"]["pass"]
    metrics_rel = "model_datasets/stage_semantic/p4/p4_5/results/p4_5_dynamic_eval.json"
    new_model_status = "validated" if passed else row[0]  # 未达标保持原状
    cur.execute(
        "UPDATE t_model_registry SET evaluation_status='evaluated', "
        "model_status=%s, eval_protocol=%s, metrics_path_json=%s, "
        "notes=%s, updated_at=%s WHERE model_id=%s AND version=%s",
        (new_model_status,
         "p4_5_dynamic_holdout_positive_v1",
         json.dumps([metrics_rel]),
         "P4-5 修复任务：留出正反馈离线评估（300 用户，Top-K=20，协议与基线见"
         " results/p4_5_dynamic_eval.json）。结论：" +
         ("不低于全局热门基线，升级 validated" if passed else
          "低于全局热门基线（BX 热门效应强），保持 registered，"
          "不声称优于既有模型；评估证据如实记录"),
         utcnow(), MODEL_ID, MODEL_VERSION))
    cur.execute(
        "INSERT INTO t_model_registry_event "
        "(model_id, version, event_type, from_status, to_status, evidence, "
        " event_detail_json, created_by, created_at) "
        "VALUES (%s,%s,'status_change','not_evaluated','evaluated',%s,%s,%s,%s)",
        (MODEL_ID, MODEL_VERSION,
         ("holdout_positive eval PASS: dynamic >= popularity on Hit@20 & P@20"
          if passed else
          "holdout_positive eval NOT PASS: dynamic < popularity on Hit@20; "
          "model_status kept registered"),
         json.dumps({"by": "p4_5_evaluate_dynamic",
                     "verdict_pass": passed,
                     "metrics": result["metrics"],
                     "protocol": result["protocol"]["name"],
                     "eval_users": result["protocol"]["eval_users"],
                     "model_status_after": new_model_status},
                    ensure_ascii=False),
         "p4_5_evaluate_dynamic", utcnow()))
    conn.commit()
    cur.execute("SELECT model_status, evaluation_status FROM t_model_registry "
                "WHERE model_id=%s", (MODEL_ID,))
    log(f"registry updated: {cur.fetchone()}")
    conn.close()


if __name__ == "__main__":
    main()
