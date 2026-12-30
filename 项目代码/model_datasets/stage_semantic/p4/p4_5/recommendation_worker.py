# -*- coding: utf-8 -*-
"""P4-5 动态推荐 Worker（宿主机独立进程，与 FastAPI 分离）。

职责：领取 t_event_outbox 中的推荐更新任务 → 读取行为驱动的兴趣状态 →
用 P1 图书语义向量生成个性化 Top-K → 写入新批次（新 batch_id，不覆盖 P4-3）→
回写任务状态。不加载 PyTorch/Transformers（仅 numpy 读取已保存向量）。

动态推荐方法（P4-5.1 修复四起为正负双向；复用 P4-1 余弦排序与同分规则）：
1. 兴趣向量 u = L2Normalize(Σ w+·v − λ·Σ w−·v)：正向权重来自真实行为
   （收藏/正向评分等），负向权重来自低评分等明确负反馈，λ 为配置参数
   （--neg-lambda，默认 0.5）；负向兴趣影响全部候选排序而非仅排除原书；
2. 候选 = 有语义向量的图书 − 已交互图书（bx_ratings_clean 已评分 + 行为事件
   book_id + 负向兴趣图书）；
3. 排序 = 余弦相似度降序，同分 bx_book_id 数值升序（确定性）；
4. 候选不足 Top-K 时用全局热门（P4-3 同源 train_positive 统计，确定性顺序）
   补足，理由 popular_fallback、is_fallback=1；
5. 无有效语义兴趣（含正负抵消零向量）→ 整批 Popularity 回退（可解释，
   不伪装语义个性化）。

任务可靠性（数据库 Outbox；不引入 Kafka 消费者，理由见报告）：
- 事件与任务在 API 同事务写入；
- 领取 = UPDATE ... WHERE status='pending'（行级状态流转）；
- 同用户多任务合并（P4-5.1）：只处理最新 pending，较早任务标记 merged
  （不伪装 success）并记录 merged_into，可沿链追溯最终执行任务；
- 失败重试：retry_count < max_attempts 时回 pending 并设 next_retry_at，
  达到上限置 failed；错误信息写入 payload_json.error；
- 崩溃恢复：启动时把超过 stale_seconds 的 processing 任务重新置 pending；
- 幂等：request_id 唯一约束（uk_batch_request）；ready 批次重遇即幂等成功；
  failed 批次不改写，重试用 request_id=rec_{event_id}_r{n}。

状态机：pending → processing → success | failed(终态) | merged(被合并)
        | pending(重试)。started_at/finished_at/error 记录在 payload_json。

用法：
  python recommendation_worker.py --once          # 处理一轮后退出
  python recommendation_worker.py --loop 5        # 每 5 秒轮询（默认）
"""
import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "p4_3"))

from p4_3_common import connect, utcnow, atomic_json  # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
SEM = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic")

MODEL_ID = "rec.semantic_dynamic"
MODEL_VERSION = "v1.0.0-p4dynamic"
SOURCE_DATA = "p1_book_embeddings(36,044×384) + t_user_interest(behavior_events)"
TOP_K_DEFAULT = 20
# processing 卡死回收阈值（P4-7 收紧）：单任务正常处理为秒级，60s 未完成
# 视为 Worker 中断遗留（如容器重启杀进程），回收重跑避免任务长时间悬挂
STALE_SECONDS = 60
# P4-5.1 修复四：负向兴趣系数（配置参数；本轮不做大规模搜索，仅取缺省 0.5）
NEG_LAMBDA_DEFAULT = 0.5

BOOK_EMB_PATH = os.path.join(SEM, "embeddings", "book_embeddings.npy")
BOOK_MAP_PATH = os.path.join(SEM, "mappings", "book_embedding_mapping.csv")
ISBN_MAP_PATH = os.path.join(REPO, "bigdata-lab", "data", "book_id_isbn_map.csv")
TRAIN_POS_PATH = os.path.join(REPO, "项目代码", "model_datasets",
                              "stage5_lightgcn", "data", "train_positive.csv")


class Assets:
    """只读资产：语义向量、映射、ISBN 反查、全局热门序（一次加载）。"""

    def __init__(self, log):
        self.log = log
        t0 = time.perf_counter()
        self.book_emb = np.load(BOOK_EMB_PATH)  # (N,384) float32, L2 归一化
        self.idx_to_bid, self.bid_to_idx = {}, {}
        with open(BOOK_MAP_PATH, encoding="utf-8-sig") as f:
            header = f.readline()  # embedding_index,bx_book_id,...
            for line in f:
                parts = line.rstrip("\n").split(",")
                self.idx_to_bid[int(parts[0])] = parts[1]
                self.bid_to_idx[parts[1]] = int(parts[0])
        self.isbn_to_bid = {}
        with open(ISBN_MAP_PATH, encoding="utf-8") as f:
            f.readline()
            for line in f:
                bid, isbn = line.rstrip("\n").split(",")
                self.isbn_to_bid.setdefault(isbn, bid)
        # 全局热门序（与 P4-3 同源同规则：正向交互计数降序、bx_book_id 数值升序）
        from collections import Counter
        cnt = Counter()
        with open(TRAIN_POS_PATH, encoding="utf-8") as f:
            header = f.readline()
            cols = header.lstrip("﻿").strip().split(",")
            bi = cols.index("book_index")
            for line in f:
                cnt[int(line.split(",")[bi])] += 1
        # train_positive 为 stage4 局部索引，需 book_id_map 反查 bx_book_id
        import json as _json
        with open(os.path.join(REPO, "项目代码", "model_datasets",
                               "stage4_ncf", "mappings", "book_id_map.json"),
                  encoding="utf-8") as f:
            bmap = _json.load(f)
        idx_to_bx = {}
        for bx, v in bmap.items():
            idx_to_bx[v["model_book_index"]] = bx
        ranked = sorted(((idx_to_bx[i], c) for i, c in cnt.items()
                         if i in idx_to_bx), key=lambda x: (-x[1], int(x[0])))
        self.popular_bids = [b for b, _c in ranked]
        self.log(f"assets loaded in {time.perf_counter()-t0:.1f}s "
                 f"(books={self.book_emb.shape[0]}, popular={len(self.popular_bids)})")


def _iso(dt):
    return dt.isoformat(sep=" ") if isinstance(dt, datetime) else dt


def claim_tasks(conn, log):
    """领取 pending 任务（含过期 processing 回收）；按用户分组返回待办。"""
    cur = conn.cursor()
    now = utcnow()
    # 崩溃恢复：过期的 processing 重新置 pending
    cur.execute(
        "SELECT outbox_id, payload_json FROM t_event_outbox "
        "WHERE status='processing'")
    for oid, pj in cur.fetchall():
        payload = json.loads(pj or "{}")
        started = payload.get("started_at")
        try:
            started_dt = datetime.fromisoformat(str(started)) if started else None
        except ValueError:
            started_dt = None
        if started_dt and (now - started_dt).total_seconds() > STALE_SECONDS:
            cur.execute(
                "UPDATE t_event_outbox SET status='pending', "
                "next_retry_at=NULL WHERE outbox_id=%s", (oid,))
            log(f"requeued stale processing task #{oid}")
    conn.commit()

    cur.execute(
        "SELECT outbox_id, event_id, payload_json, retry_count "
        "FROM t_event_outbox WHERE status='pending' "
        "AND (next_retry_at IS NULL OR next_retry_at<=%s) "
        "ORDER BY outbox_id DESC", (now,))
    tasks = cur.fetchall()
    groups = {}
    for oid, eid, pj, rc in tasks:
        payload = json.loads(pj or "{}")
        key = (payload.get("user_id_type"), str(payload.get("user_id")))
        groups.setdefault(key, []).append(
            {"outbox_id": oid, "event_id": eid, "payload": payload,
             "retry_count": rc})
    claimed = []
    for key, items in groups.items():
        newest = items[0]  # outbox_id DESC → 最新
        payload = {**newest["payload"], "started_at": _iso(now)}
        cur.execute(
            "UPDATE t_event_outbox SET status='processing', payload_json=%s "
            "WHERE outbox_id=%s AND status='pending'",
            (json.dumps(payload, ensure_ascii=False, default=str),
             newest["outbox_id"]))
        claimed_newest = bool(cur.rowcount)
        if claimed_newest:
            claimed.append(newest)
            # P4-5.1 修复三：被合并旧任务标记 'merged'（不再伪装 success），
            # 仅在最新任务确实领取成功后才合并，避免指向未被处理的任务
            for older in items[1:]:
                cur.execute(
                    "UPDATE t_event_outbox SET status='merged', sent_at=%s, "
                    "payload_json=%s WHERE outbox_id=%s AND status='pending'",
                    (now, json.dumps({**older["payload"],
                                      "merged_into": "rec_" + newest["event_id"],
                                      "merged_at": _iso(now)},
                                     ensure_ascii=False, default=str),
                     older["outbox_id"]))
    conn.commit()
    return claimed


def rank_candidates(contrib, exclude, assets, top_k,
                    neg_contrib=None, neg_lambda=NEG_LAMBDA_DEFAULT,
                    popular_bids=None):
    """纯函数：兴趣向量 → 余弦 Top-K（不足时全局热门补足）。

    与线上 Worker 共用同一排序实现（离线评估 evaluate_dynamic.py 也调用本函数）。
    P4-5.1 修复四：正负双向兴趣建模——
        u = L2Normalize(Σ w+·v − λ·Σ w−·v)
    其中 w+ 为正向兴趣权重（收藏/正向评分等），w− 为负向兴趣权重绝对值
    （低评分等明确负反馈），λ 为负向兴趣系数（配置参数）；
    负向兴趣影响所有候选图书的相似度排序，而非仅排除原图书。
    安全性：正负抵消后零向量 / NaN / Inf → 放弃语义排序，走热门回退；
    排序 = 余弦降序，同分 bx_book_id 数值升序（确定性，复用 P4-1 验证规则）；
    候选不足 Top-K 时用全局热门（确定性顺序）补足。
    返回 (items, mode)；items 元素含 book_id/score/rank/reason/evidence。
    """
    items, mode = [], "popular_fallback"
    if contrib or neg_contrib:
        u = np.zeros(assets.book_emb.shape[1], dtype=np.float32)
        for b, w in (contrib or {}).items():
            u += w * assets.book_emb[assets.bid_to_idx[b]]
        for b, w in (neg_contrib or {}).items():
            u -= float(neg_lambda) * abs(w) * assets.book_emb[assets.bid_to_idx[b]]
        # 先按最大绝对值缩放再求范数：避免 float32 对大权重直接溢出为 Inf
        # （NaN/Inf 或近零向量仍走安全回退）
        scale = float(np.max(np.abs(u))) if u.size else 0.0
        if scale > 0 and np.isfinite(scale):
            u = u / scale
        norm = float(np.linalg.norm(u))
        if np.isfinite(norm) and np.isfinite(u).all() and norm > 1e-8:
            u /= norm
            sims = assets.book_emb @ u  # (N,) float32，L2 归一化下的余弦
            if np.isfinite(sims).all():
                order = sorted(
                    range(len(sims)),
                    key=lambda i: (-float(sims[i]), int(assets.idx_to_bid[i])))
                for rank, i in enumerate(order, 1):
                    bid = assets.idx_to_bid[i]
                    if bid in exclude:
                        continue
                    items.append({
                        "book_id": bid, "score": float(sims[i]), "rank": rank,
                        "reason": "semantic_interest",
                        "evidence": {"method": "behavior_weighted_interest_cosine_bidirectional",
                                     "n_interest_books": len(contrib or {}),
                                     "n_negative_interest_books": len(neg_contrib or {}),
                                     "neg_lambda": float(neg_lambda),
                                     "top_interest_books": sorted(
                                         (contrib or {}).items(), key=lambda x: -x[1])[:3],
                                     "top_negative_books": sorted(
                                         ((neg_contrib or {}).items()),
                                         key=lambda x: -abs(x[1]))[:3]}})
                    if len(items) >= top_k:
                        break
                mode = "semantic_interest"

    # 候选不足 / 无有效语义兴趣（含正负抵消零向量）：热门回退补足
    # （确定性顺序，可解释，不伪装语义个性化）
    if len(items) < top_k:
        chosen = {it["book_id"] for it in items}
        for bid in (popular_bids if popular_bids is not None
                    else assets.popular_bids):
            if bid in exclude or bid in chosen:
                continue
            items.append({
                "book_id": bid, "score": None, "rank": len(items) + 1,
                "reason": "popular_fallback",
                "evidence": {"method": "global_popularity_train_positive",
                             "fill": "semantic_candidates_insufficient"
                                     if mode == "semantic_interest" else
                                     "no_effective_semantic_interest"}})
            chosen.add(bid)
            if len(items) >= top_k:
                break
    return items, mode


def _build_recommendation(conn, assets, task, top_k, neg_lambda=NEG_LAMBDA_DEFAULT):
    """生成一个用户的动态推荐明细；返回 (item_rows, reason_rows, mode)。"""
    payload = task["payload"]
    user_id = str(payload["user_id"])
    user_id_type = payload["user_id_type"]
    cur = conn.cursor()

    # 兴趣权重（真实行为聚合，API 侧同事务写入）
    cur.execute(
        "SELECT state_version, top_interest_json FROM t_user_interest "
        "WHERE user_id=%s AND user_id_type=%s AND interest_source='behavior_events'",
        (user_id, user_id_type))
    row = cur.fetchone()
    state_version = int(row[0]) if row else 0
    weights = json.loads(row[1] or "{}").get("book_weights", {}) if row else {}

    # 已交互排除集：历史评分（isbn→bx_book_id）+ 全部行为事件 book_id + 负向兴趣图书
    exclude = set()
    cur.execute("SELECT isbn FROM bx_ratings_clean WHERE user_id=%s LIMIT 20000",
                (user_id,))
    for (isbn,) in cur.fetchall():
        bid = assets.isbn_to_bid.get(isbn)
        if bid:
            exclude.add(bid)
    cur.execute(
        "SELECT DISTINCT book_id FROM t_behavior_event "
        "WHERE user_id=%s AND user_id_type=%s AND book_id IS NOT NULL",
        (user_id, user_id_type))
    exclude.update(r[0] for r in cur.fetchall())
    exclude.update(b for b, w in weights.items() if w <= 0)

    # P4-5.1 修复四：正负双向兴趣向量。
    # 注意：已交互图书只从"候选"中排除，仍参与兴趣向量构建（与 P2 画像口径一致，
    # 否则仅有单次浏览行为的用户会丢失全部语义信号）。
    contrib = {b: float(w) for b, w in weights.items()
               if w > 0 and b in assets.bid_to_idx}
    neg_contrib = {b: abs(float(w)) for b, w in weights.items()
                   if w < 0 and b in assets.bid_to_idx}
    items, mode = rank_candidates(contrib, exclude, assets, top_k,
                                  neg_contrib=neg_contrib, neg_lambda=neg_lambda)
    for it in items:
        if it["reason"] == "semantic_interest":
            it["evidence"]["interest_state_version"] = state_version
    return items, state_version, contrib, neg_contrib, mode


def process_task(conn, assets, task, top_k, log,
                 max_attempts=3, retry_delay=60, neg_lambda=NEG_LAMBDA_DEFAULT):
    payload = task["payload"]
    eid = task["event_id"]
    cur = conn.cursor()
    # 任务合法性预检：缺 user_id/user_id_type 的任务直接进入失败重试流程
    if "user_id" not in payload or "user_id_type" not in payload:
        _fail_task(conn, task, "rec_" + eid,
                   KeyError("payload missing user_id/user_id_type"), log,
                   max_attempts=max_attempts, delay=retry_delay)
        return
    user_id = str(payload["user_id"])
    user_id_type = payload["user_id_type"]

    # 幂等：该任务此前已成功生成批次？
    cur.execute(
        "SELECT batch_id, recommendation_status FROM t_rec_batch "
        "WHERE request_id=%s", ("rec_" + eid,))
    row = cur.fetchone()
    if row and row[1] == "ready":
        _finish_task(conn, task, "rec_" + eid, row[0], payload)
        return
    if row and row[1] == "generating":
        log(f"task rec_{eid}: batch generating（疑似重复领取），跳过本轮")
        return

    # failed 批次重试：换请求号（uk_batch_request，不覆盖失败批次）
    request_id = "rec_" + eid
    if row and row[1] == "failed":
        request_id = f"rec_{eid}_r{task['retry_count'] + 1}"

    from p4_3_common import BatchWriter
    batch_id = str(uuid.uuid4())
    try:
        items, state_version, contrib, neg_contrib, mode = _build_recommendation(
            conn, assets, task, top_k, neg_lambda=neg_lambda)
        candidate_source = ("dynamic_semantic" if mode == "semantic_interest"
                            else "popular_fallback")
        writer = BatchWriter(conn, {
            "batch_id": batch_id, "request_id": request_id,
            "target_scope": "single_user", "user_id": user_id,
            "user_id_type": user_id_type,
            "model_id": MODEL_ID, "model_version": MODEL_VERSION,
            "candidate_source": candidate_source,
            "recommendation_type": "personalized",
            "source_data_version": f"interest_state_version={state_version}",
            "generation_config": {
                "top_k": top_k, "trigger_event_id": eid,
                "interest_source": "behavior_events",
                "n_positive_semantic_interest_books": len(contrib),
                "n_negative_interest_books": len(neg_contrib),
                "neg_lambda": neg_lambda,
                "mode": mode,
                "tie_break": "cosine desc, bx_book_id asc(numeric)",
            },
            "model_snapshot": {"basis": "P1 book_embeddings + P4-1 cosine ranking"
                                        " (bidirectional interest, P4-5.1)",
                               "no_model_inference": True},
                "top_k": top_k, "user_count": 1,
        })
        # 批次头回填单用户范围（BatchWriter 通用 SQL 对 user_id 置 NULL）
        cur.execute("UPDATE t_rec_batch SET user_id=%s, updated_at=%s "
                    "WHERE batch_id=%s", (user_id, utcnow(), batch_id))
        conn.commit()
        for it in items:
            writer.add_item(
                (user_id, user_id_type, it["rank"], it["book_id"],
                 "bx_book_id",
                 None if it["score"] is None else round(it["score"], 6),
                 "semantic_cosine_dynamic" if it["score"] is not None
                 else "popularity_count",
                 MODEL_ID, MODEL_VERSION, candidate_source,
                 "personalized",
                 1 if it["reason"] == "popular_fallback" else 0,
                 it["evidence"]["fill"] if it["reason"] == "popular_fallback"
                 else None,
                 1, it["rank"]),
                it["reason"],
                ("基于你的行为兴趣（语义向量相似度）" if it["reason"] == "semantic_interest"
                 else "热门推荐（全局训练热度）"),
                "model", json.dumps(it["evidence"], ensure_ascii=False))
        result = writer.finish(extra_snapshot={
            "interest_state_version": state_version,
            "trigger_event_id": eid, "mode": mode})
        _finish_task(conn, task, request_id, batch_id, payload,
                     extra={"batch_item_count": result["item_count"]})
        log(f"task rec_{eid} -> batch {batch_id[:8]} mode={mode} "
            f"items={result['item_count']}")
    except Exception as e:  # noqa: BLE001 —— 保留任务失败状态供重试/审计
        _fail_task(conn, task, request_id, e, log,
                   max_attempts=max_attempts, delay=retry_delay)


def _finish_task(conn, task, request_id, batch_id, payload, extra=None):
    now = utcnow()
    payload = {**payload, "finished_at": _iso(now),
               "batch_request_id": request_id, "batch_id": batch_id}
    if extra:
        payload.update(extra)
    conn.cursor().execute(
        "UPDATE t_event_outbox SET status='success', sent_at=%s, payload_json=%s "
        "WHERE outbox_id=%s",
        (now, json.dumps(payload, ensure_ascii=False), task["outbox_id"]))
    conn.commit()


def _fail_task(conn, task, request_id, err, log, max_attempts=3, delay=60):
    now = utcnow()
    rc = task["retry_count"] + 1
    payload = {**task["payload"], "error": f"{type(err).__name__}: {err}"[:500],
               "failed_at": _iso(now), "request_id": request_id}
    if rc >= max_attempts:
        status = "failed"
    else:
        status = "pending"
        payload["next_retry_at"] = (now + timedelta(seconds=delay)).isoformat(sep=" ")
    conn.cursor().execute(
        "UPDATE t_event_outbox SET status=%s, retry_count=%s, next_retry_at=%s, "
        "payload_json=%s WHERE outbox_id=%s",
        (status, rc,
         None if status == "failed" else now + timedelta(seconds=delay),
         json.dumps(payload, ensure_ascii=False), task["outbox_id"]))
    conn.commit()
    log(f"task rec_{task['event_id']} attempt {rc} -> {status}: {err}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="处理一轮后退出")
    ap.add_argument("--loop", type=int, default=5, help="轮询间隔秒数")
    ap.add_argument("--top-k", type=int, default=TOP_K_DEFAULT)
    ap.add_argument("--neg-lambda", type=float, default=NEG_LAMBDA_DEFAULT,
                    help="负向兴趣系数 λ（P4-5.1 修复四，默认 0.5）")
    ap.add_argument("--retry-delay", type=int, default=60)
    ap.add_argument("--max-attempts", type=int, default=3)
    ap.add_argument("--log", default=os.path.join(HERE, "logs", "worker.log"))
    args = ap.parse_args()

    os.makedirs(os.path.dirname(args.log), exist_ok=True)

    def log(msg):
        line = f"[{utcnow().isoformat(sep=' ')}] {msg}"
        print(line, flush=True)
        with open(args.log, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    log(f"worker start pid={os.getpid()} once={args.once}")
    assets = Assets(log)
    while True:
        conn = connect()
        try:
            tasks = claim_tasks(conn, log)
            for task in tasks:
                process_task(conn, assets, task, args.top_k, log,
                             max_attempts=args.max_attempts,
                             retry_delay=args.retry_delay,
                             neg_lambda=args.neg_lambda)
        finally:
            conn.close()
        if args.once:
            log("worker exit (--once)")
            break
        time.sleep(args.loop)


if __name__ == "__main__":
    main()
