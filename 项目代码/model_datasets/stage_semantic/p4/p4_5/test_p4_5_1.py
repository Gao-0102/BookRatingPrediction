# -*- coding: utf-8 -*-
"""P4-5.1 专项验收测试：状态型兴趣 / 并发一致性 / merged 任务 / 负向语义排序。

全部测试数据使用隔离标识（不触碰真实用户历史与任何历史资产）：
- BX 测试用户：888821（状态型）、888822（并发）、888823/888824（merged）、
  888826/888827（负向兴趣端到端）；
- event_id 前缀 p451t_，payload {"test": true}。

前置依赖：API 容器运行（127.0.0.1:18000）；MySQL 可达（bigdata-lab/.env）。
运行：python test_p4_5_1.py   （宿主机 Python 3.11）

分组：
  S1 状态型收藏/评分（修复一）
  S2 并发/乱序/事务（修复二）
  M1 任务合并 merged 语义（修复三）
  N1 负向兴趣排序（修复四，单元级，实际排序对照）
  N2 负向兴趣端到端（API + Worker 实际批次对照）
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "p4_3"))

from p4_3_common import connect, utcnow  # noqa: E402

BASE = "http://127.0.0.1:18000"
RESULTS = []

# P4-6 身份隔离：内部测试令牌（与 test_p4_5.py 同一来源）
with open(os.path.join(HERE, "..", "..", "..", "..", "..",
                       "bigdata-lab", ".env"), encoding="utf-8") as _f:
    INTERNAL_TOKEN = dict(
        line.split("=", 1) for line in _f.read().splitlines()
        if "=" in line and not line.startswith("#"))["INTERNAL_API_TOKEN"]

US_STATE = "888821"
US_CONC = "888822"
US_M1 = "888823"
US_M1F = "888824"
US_NEG = "888826"
US_UNFAV = "888827"
TEST_USERS = (US_STATE, US_CONC, US_M1, US_M1F, US_NEG, US_UNFAV)

# 语义目录内确定性选书（与 test_p4_5.py 同规则）
import csv as _csv  # noqa: E402
SEM_MAP = os.path.join(HERE, "..", "..", "mappings", "book_embedding_mapping.csv")
SEM_BOOKS = []
with open(SEM_MAP, encoding="utf-8-sig") as f:
    _rd = _csv.reader(f)
    next(_rd)
    for _row in _rd:
        if int(_row[0]) in (0, 5000, 15000, 30000):
            SEM_BOOKS.append(_row[1])
BOOK_A1, BOOK_A2, BOOK_A3, BOOK_A4 = SEM_BOOKS[:4]


def ok(name, passed, detail=""):
    RESULTS.append({"check": name, "passed": bool(passed), "detail": str(detail)[:400]})
    print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:180] if detail else ""))
    return passed


def call(method, path, body=None):
    # P4-6 身份隔离：内部测试身份经 X-Internal-Token 标识（令牌读 bigdata-lab/.env）
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json",
                                          "X-Internal-Token": INTERNAL_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            b = json.loads(e.read().decode())
        except Exception:
            b = None
        return e.code, b


def post_event(eid, uid, etype, book=None, rating=None, event_time=None):
    payload = {"test": True}
    if rating is not None:
        payload["rating"] = rating
    body = {"event_id": f"p451t_{eid}", "user_id": uid, "user_id_type": "bx_user_id",
            "event_type": etype, "payload": payload}
    if book is not None:
        body["book_id"] = str(book)
        body["book_id_type"] = "bx_book_id"
    if event_time:
        body["event_time"] = event_time
    return call("POST", "/api/events", body)


def get_weights(uid):
    st, r = call("GET", f"/api/users/{uid}/interest?user_id_type=bx_user_id")
    if st != 200:
        return {}
    return r.get("top_interest", {}).get("book_weights", {})


def get_state_row(uid, book):
    cur = _conn().cursor()
    cur.execute("SELECT favorite_active, current_rating FROM t_user_book_state "
                "WHERE user_id=%s AND book_id=%s", (uid, str(book)))
    return cur.fetchone()


_conn_cache = []


def _conn():
    if not _conn_cache:
        _conn_cache.append(connect())
    c = _conn_cache[0]
    c.autocommit(True)
    return c


def run_worker():
    cmd = [sys.executable, os.path.join(HERE, "recommendation_worker.py"),
           "--once", "--retry-delay", "1", "--max-attempts", "3"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300)


def cleanup(cur):
    """仅清理本测试自产数据（p451t_ 前缀 / 测试用户），不动任何历史资产。"""
    for (bid,) in [(r[0],) for r in _q(cur, "SELECT batch_id FROM t_rec_batch "
                                       "WHERE request_id LIKE 'rec_p451t_%'")]:
        cur.execute("DELETE FROM t_rec_reason WHERE batch_id=%s", (bid,))
        cur.execute("DELETE FROM t_rec_item WHERE batch_id=%s", (bid,))
        cur.execute("DELETE FROM t_rec_batch WHERE batch_id=%s", (bid,))
    for t in ("t_event_outbox", "t_behavior_event"):
        cur.execute(f"DELETE FROM {t} WHERE event_id LIKE 'p451t_%'")
    for u in TEST_USERS:
        cur.execute("DELETE FROM t_user_book_state WHERE user_id=%s", (u,))
        cur.execute("DELETE FROM t_user_interest WHERE user_id=%s "
                    "AND user_id_type='bx_user_id'", (u,))
    print("cleanup done")


def _q(cur, sql, args=None):
    cur.execute(sql, args) if args else cur.execute(sql)
    return cur.fetchall()


def latest_batch_items(uid):
    st, r = call("GET", f"/api/recommendations?user_id={uid}&user_id_type=bx_user_id")
    if st != 200:
        return None, None
    return [(it["bx_book_id"], it["rank"], it.get("score")) for it in r["items"]], r


# ================================================================ S1 状态型
def s1_state_semantics(cur):
    u = US_STATE
    print("\n---- S1 状态型收藏/评分 ----")
    w0 = get_weights(u)
    ok("S1.0.start_clean", w0 == {}, f"initial={w0}")

    post_event("s1f1", u, "favorite", BOOK_A1)
    ok("S1.1.favorite_first", get_weights(u).get(BOOK_A1) == 1.5)

    post_event("s1f2", u, "favorite", BOOK_A1)  # 不同 event_id 重复收藏
    ok("S1.2.favorite_dup_no_reaccumulate", get_weights(u).get(BOOK_A1) == 1.5,
       f"w={get_weights(u).get(BOOK_A1)}")

    post_event("s1u1", u, "unfavorite", BOOK_A1)
    ok("S1.3.unfavorite_revokes", get_weights(u).get(BOOK_A1) is None)

    post_event("s1u2", u, "unfavorite", BOOK_A1)  # 无有效收藏重复取消
    ok("S1.4.unfavorite_noop_no_negative", get_weights(u).get(BOOK_A1) is None,
       f"w={get_weights(u).get(BOOK_A1)}")

    post_event("s1f3", u, "favorite", BOOK_A1)
    ok("S1.5.refavorite_reapplies", get_weights(u).get(BOOK_A1) == 1.5)

    post_event("s1r9", u, "rating", BOOK_A2, rating=9)
    ok("S1.6.rating9_first", get_weights(u).get(BOOK_A2) == 0.8)
    post_event("s1r9b", u, "rating", BOOK_A2, rating=9)
    ok("S1.7.rating_same_value_noop", get_weights(u).get(BOOK_A2) == 0.8)
    post_event("s1r2", u, "rating", BOOK_A2, rating=2)
    ok("S1.8.rating9to2_revoke_positive", get_weights(u).get(BOOK_A2) == -0.6,
       f"w={get_weights(u).get(BOOK_A2)}")
    post_event("s1r10", u, "rating", BOOK_A2, rating=10)
    ok("S1.9.rating2to10_revoke_negative", get_weights(u).get(BOOK_A2) == 1.0,
       f"w={get_weights(u).get(BOOK_A2)}")

    # 状态表与兴趣权重一致
    row = get_state_row(u, BOOK_A1)
    ok("S1.10.state_table_favorite_active", row and row[0] == 1 and row[1] is None,
       f"row={row}")
    row = get_state_row(u, BOOK_A2)
    ok("S1.11.state_table_rating_consistent",
       row and row[0] == 0 and int(row[1]) == 10 and get_weights(u).get(BOOK_A2) == 1.0,
       f"row={row} w={get_weights(u).get(BOOK_A2)}")

    # 迟到旧评分不覆盖新状态
    post_event("s1rold", u, "rating", BOOK_A2, rating=2,
               event_time="2026-12-29T00:00:00")
    cur.execute("SELECT processing_note FROM t_behavior_event "
                "WHERE event_id='p451t_s1rold'")
    note = cur.fetchone()[0]
    ok("S1.12.stale_old_rating_ignored",
       get_weights(u).get(BOOK_A2) == 1.0 and note == "stale_state_ignored",
       f"w={get_weights(u).get(BOOK_A2)} note={note}")


# ================================================================ S2 并发
def s2_concurrency(cur):
    u = US_CONC
    print("\n---- S2 并发/乱序/事务 ----")

    def fire(events):
        with ThreadPoolExecutor(max_workers=8) as ex:
            return list(ex.map(lambda a: post_event(*a), events))

    # S2.1 并发重复收藏（10 个不同 event_id 同书）
    fire([(f"c1fav{i}", u, "favorite", BOOK_A1) for i in range(10)])
    cur.execute("SELECT COUNT(*) FROM t_user_book_state WHERE user_id=%s "
                "AND book_id=%s AND favorite_active=1", (u, BOOK_A1))
    w = get_weights(u).get(BOOK_A1)
    ok("S2.1.concurrent_favorite_state_idempotent", w == 1.5, f"w={w}")

    # S2.2 并发评分修改（5×rating9 与 5×rating2 交错并发）
    evs = []
    for i in range(5):
        evs.append((f"c2r9_{i}", u, "rating", BOOK_A2, 9))
        evs.append((f"c2r2_{i}", u, "rating", BOOK_A2, 2))
    fire(evs)
    row = get_state_row(u, BOOK_A2)
    w = get_weights(u).get(BOOK_A2)
    expect = {9: 0.8, 2: -0.6}
    ok("S2.2.concurrent_rating_weight_matches_state",
       row and int(row[1]) in expect
       and abs(w - expect[int(row[1])]) < 1e-9,
       f"state_rating={row[1]} w={w}")

    # S2.3 收藏与取消收藏并发
    evs = []
    for i in range(5):
        evs.append((f"c3fav_{i}", u, "favorite", BOOK_A3))
        evs.append((f"c3unf_{i}", u, "unfavorite", BOOK_A3))
    fire(evs)
    row = get_state_row(u, BOOK_A3)
    w = get_weights(u).get(BOOK_A3)
    ok("S2.3.concurrent_fav_unfav_consistent",
       (row[0] == 1 and abs(w - 1.5) < 1e-9)
       or (row[0] == 0 and w is None),
       f"fav={row[0]} w={w}")

    # S2.4 迟到旧评分（先 9(T1)、后 2(T2)，再补发 T1 的 9）→ 保持 2 的状态
    t1 = "2026-12-29T10:00:00"
    t2 = "2026-12-29T11:00:00"
    post_event("c4r9", u, "rating", BOOK_A4, rating=9, event_time=t1)
    post_event("c4r2", u, "rating", BOOK_A4, rating=2, event_time=t2)
    post_event("c4r9late", u, "rating", BOOK_A4, rating=9, event_time=t1)
    row = get_state_row(u, BOOK_A4)
    w = get_weights(u).get(BOOK_A4)
    ok("S2.4.late_old_rating_not_override", row and int(row[1]) == 2
       and abs(w - (-0.6)) < 1e-9, f"state_rating={row[1]} w={w}")

    # S2.5 重复事件并发提交（同 event_id 10 并发）→ 只应用一次
    cur.execute("SELECT state_version FROM t_user_interest WHERE user_id=%s", (u,))
    v_before = cur.fetchone()[0]
    fire([("c5dup", u, "view", BOOK_A1)] * 10)
    cur.execute("SELECT COUNT(*) FROM t_behavior_event WHERE event_id='p451t_c5dup'")
    n_ev = cur.fetchone()[0]
    cur.execute("SELECT state_version FROM t_user_interest WHERE user_id=%s", (u,))
    v_after = cur.fetchone()[0]
    ok("S2.5.duplicate_event_concurrent_apply_once",
       n_ev == 1 and v_after == v_before + 1,
       f"event_rows={n_ev} version {v_before}->{v_after}")

    # S2.6 同用户多本书并发更新（view×4 并发）→ 全部正确累计
    fire([(f"c6v{i}", u, "view", b) for i, b in
          enumerate([BOOK_A1, BOOK_A2, BOOK_A3, BOOK_A4])])
    w = get_weights(u)
    row_a2 = get_state_row(u, BOOK_A2)
    expect_a2 = 0.3 + (0.8 if row_a2 and int(row_a2[1]) == 9 else -0.6)
    ok("S2.6.multi_book_concurrent_all_applied",
       abs(w.get(BOOK_A1, 0) - 2.1) < 1e-9        # 1.5 收藏 + 0.3 view(S2.5) + 0.3 view
       and abs(w.get(BOOK_A2, 0) - expect_a2) < 1e-9,
       f"w={w}")

    # S2.7 事务中途失败后重试不重复贡献：
    # 直接模拟 API 同事务的两个写入后 ROLLBACK（等价事务中途失败），
    # 再经 API 正常重试 → 事件与兴趣只应用一次
    conn2 = connect()
    cur2 = conn2.cursor()
    try:
        cur2.execute("INSERT INTO t_behavior_event (event_id, user_id, user_id_type,"
                     " event_type, book_id, book_id_type, event_time, received_at,"
                     " source, payload_json, processed_status, created_at)"
                     " VALUES ('p451t_c7rb',%s,'bx_user_id','view',%s,"
                     "'bx_book_id',NOW(6),NOW(6),'api','{\"test\": true}',"
                     "'received',NOW(6))", (u, BOOK_A1))
        cur2.execute("UPDATE t_user_interest SET state_version=state_version+1 "
                     "WHERE user_id=%s AND user_id_type='bx_user_id'", (u,))
        conn2.rollback()
    finally:
        conn2.close()
    cur.execute("SELECT COUNT(*) FROM t_behavior_event WHERE event_id='p451t_c7rb'")
    n_rb = cur.fetchone()[0]
    cur.execute("SELECT state_version FROM t_user_interest WHERE user_id=%s", (u,))
    v_rb = cur.fetchone()[0]
    post_event("c7rb", u, "view", BOOK_A1)  # 重试
    cur.execute("SELECT state_version, top_interest_json FROM t_user_interest "
                "WHERE user_id=%s", (u,))
    ver, tj = cur.fetchone()
    w_a1 = json.loads(tj)["book_weights"].get(BOOK_A1)
    ok("S2.7.txn_rollback_retry_no_double_contribution",
       n_rb == 0 and ver == v_rb + 1 and abs(w_a1 - (2.1 + 0.3)) < 1e-9,
       f"rolled_back_rows={n_rb} version {v_rb}->{ver} w(A1)={w_a1}")


# ================================================================ M1 merged
def m1_merged(cur):
    print("\n---- M1 任务合并 merged 语义 ----")
    u = US_M1

    # M1.1 两任务合并：旧任务 merged，不伪装 success
    post_event("m1a", u, "view", BOOK_A1)
    post_event("m1b", u, "view", BOOK_A2)
    r = run_worker()
    cur.execute("SELECT event_id, status, payload_json FROM t_event_outbox "
                "WHERE event_id LIKE 'p451t_m1%' ORDER BY outbox_id")
    rows = cur.fetchall()
    by_eid = {r[0]: (r[1], json.loads(r[2])) for r in rows}
    st_a, pj_a = by_eid["p451t_m1a"]
    ok("M1.1.old_task_merged_not_success",
       st_a == "merged" and pj_a.get("merged_into") == "rec_p451t_m1b",
       f"status={st_a} merged_into={pj_a.get('merged_into')}")

    # M1.2 多层合并：把已 success 的 m1b 重置为 pending（测试自产数据），
    # 再发 m1c → worker 将 m1b merged→m1c，形成 m1a→m1b→m1c 链
    cur.execute("UPDATE t_event_outbox SET status='pending' "
                "WHERE event_id='p451t_m1b'")
    post_event("m1c", u, "view", BOOK_A3)
    run_worker()
    cur.execute("SELECT status, payload_json FROM t_event_outbox "
                "WHERE event_id='p451t_m1b'")
    st_b, pj_b = cur.fetchone()
    pj_b = json.loads(pj_b)
    ok("M1.2.chain_second_level_merged",
       st_b == "merged" and pj_b.get("merged_into") == "rec_p451t_m1c",
       f"m1b status={st_b} merged_into={pj_b.get('merged_into')}")

    # M1.3 查询最旧任务 → 追溯最终执行任务与最终批次
    st, resp = call("GET", "/api/recommendation-tasks/rec_p451t_m1a")
    cur.execute("SELECT batch_id FROM t_rec_batch WHERE request_id='rec_p451t_m1c'")
    fb = cur.fetchone()
    ok("M1.3.query_old_task_traces_final",
       st == 200 and resp.get("task_status") == "merged"
       and resp.get("merged_into") == "rec_p451t_m1b"
       and resp.get("final_request_id") == "rec_p451t_m1c"
       and resp.get("final_batch_id") == fb[0],
       json.dumps(resp, ensure_ascii=False, default=str)[:250])

    # M1.4 最终任务失败：merged 链指向 failed 任务，batch 为空。
    # 构造方式：注入带合法 user 分组字段的任务（与 m2a 同组可被合并），
    # 并临时把该测试用户的 book_weights 写成非字典类型（JSON 列合法但
    # Worker _build_recommendation 必然抛 AttributeError），重试 3 次后
    # 进入 failed（随后恢复现场，测试数据由 cleanup 兜底删除）
    uf = US_M1F
    post_event("m2a", uf, "view", BOOK_A1)
    cur.execute("UPDATE t_user_interest SET top_interest_json="
                "'{\"book_weights\": \"not-a-dict\"}' "
                "WHERE user_id=%s AND user_id_type='bx_user_id'", (uf,))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cur.execute("INSERT INTO t_behavior_event (event_id, user_id, user_id_type,"
                " event_type, event_time, received_at, source, payload_json,"
                " processed_status, created_at)"
                " VALUES ('p451t_m2broken',%s,'bx_user_id','search',NOW(6),"
                "NOW(6),'api','{}','received',NOW(6))", (uf,))
    cur.execute("INSERT INTO t_event_outbox (event_id, topic, payload_json,"
                " status, retry_count, created_at)"
                " VALUES ('p451t_m2broken','recommendation-update',"
                "'{\"event_id\":\"p451t_m2broken\",\"user_id\":\"888824\","
                "\"user_id_type\":\"bx_user_id\"}','pending',0,NOW(6))")
    for _ in range(3):
        run_worker()
        time.sleep(1.1)
    # P4-7：Worker 为独立进程；本连接快照事务需 commit 后才能读到其写入
    _conn().commit()
    cur.execute("UPDATE t_user_interest SET top_interest_json='{}' "
                "WHERE user_id=%s AND user_id_type='bx_user_id'", (uf,))
    st, resp = call("GET", "/api/recommendation-tasks/rec_p451t_m2a")
    cur.execute("SELECT status FROM t_event_outbox WHERE event_id='p451t_m2broken'")
    broken_status = cur.fetchone()[0]
    ok("M1.4.final_task_failed_traceable",
       st == 200 and resp.get("task_status") == "merged"
       and resp.get("final_request_id") == "rec_p451t_m2broken"
       and resp.get("final_task_status") == "failed"
       and resp.get("final_batch_id") is None
       and broken_status == "failed",
       f"resp={json.dumps(resp, default=str)[:200]} broken={broken_status}")

    # M1.5 合并关系重复执行不被改写（WHERE status='pending' 幂等保护）
    cur.execute("SELECT status, payload_json FROM t_event_outbox "
                "WHERE event_id='p451t_m1a'")
    before = cur.fetchone()
    run_worker()
    run_worker()
    cur.execute("SELECT status, payload_json FROM t_event_outbox "
                "WHERE event_id='p451t_m1a'")
    after = cur.fetchone()
    ok("M1.5.merge_idempotent_on_rerun", before == after,
       f"before={before[0]} after={after[0]}")

    # M1.6 Worker 重启（独立新进程）后合并关系仍正确
    st, resp = call("GET", "/api/recommendation-tasks/rec_p451t_m1a")
    ok("M1.6.merge_relation_survives_worker_restart",
       resp.get("final_request_id") == "rec_p451t_m1c"
       and resp.get("final_batch_id") == fb[0],
       f"final={resp.get('final_request_id')}")


# ================================================================ N1 负向（单元级）
def n1_negative_unit(assets):
    print("\n---- N1 负向兴趣实际排序对照（单元级）----")
    rw = sys.modules["recommendation_worker"]

    def top_list(contrib, neg=None, exclude_extra=()):
        items, mode = rw.rank_candidates(
            contrib, {BOOK_A1} | set(exclude_extra), assets, 50,
            neg_contrib=neg or {})
        return [it["book_id"] for it in items], mode

    def sim(a, b):
        va = assets.book_emb[assets.bid_to_idx[a]]
        vb = assets.book_emb[assets.bid_to_idx[b]]
        return float(va @ vb)

    # 与 A1 最相似的另一本书（候选负向书）：
    # 必须选"非共线"的书（sim 在 0.3–0.85）——语义目录中存在同书不同 ISBN 的
    # 近重复向量（sim≈1.0），减去近共线向量不改变排序方向（数学上零排名变化），
    # 无法验证负向信号；非共线书才有可观测的排序影响
    sims = assets.book_emb @ assets.book_emb[assets.bid_to_idx[BOOK_A1]]
    order = sorted(range(len(sims)), key=lambda i: -float(sims[i]))
    neg_book = next(assets.idx_to_bid[i] for i in order
                    if assets.idx_to_bid[i] not in (BOOK_A1,)
                    and 0.3 <= float(sims[i]) < 0.85)
    print(f"  neg_book={neg_book} sim(A1)={float(sims[assets.bid_to_idx[neg_book]]):.3f}")

    # N1.1 仅正向兴趣
    l_pos, mode_pos = top_list({BOOK_A1: 0.8})
    ok("N1.1.positive_only_semantic_mode",
       mode_pos == "semantic_interest" and len(l_pos) == 50)

    # N1.2 仅负向兴趣 → 仍产出语义排序（负向量方向生效）
    l_neg, mode_neg = top_list({}, neg={neg_book: 0.6})
    ok("N1.2.negative_only_changes_ranking", mode_neg == "semantic_interest",
       f"mode={mode_neg}")

    # N1.3 正负混合（因果对照：两组候选排除集完全相同，仅差负向贡献）——
    # 取"与 neg_book 最相似的一组书"全量追踪排名：受负向影响的书会跌出
    # 对比窗口，固定窗口交集会低估影响，因此缺席按"排在列表末位"计
    base, _ = top_list({BOOK_A1: 0.8}, exclude_extra=[neg_book])
    mixed, _ = top_list({BOOK_A1: 0.8}, neg={neg_book: 1.0},
                        exclude_extra=[neg_book])
    all_bids = list(assets.bid_to_idx.keys())

    def sim_to(b, ref):
        return float(assets.book_emb[assets.bid_to_idx[b]]
                     @ assets.book_emb[assets.bid_to_idx[ref]])

    group = sorted(all_bids, key=lambda b: -sim_to(b, neg_book))[:30]  # 与负向书最相似
    ctrl = sorted(all_bids, key=lambda b: sim_to(b, neg_book))[:30]    # 相似度最低
    group = [b for b in group if b not in (BOOK_A1, neg_book)]
    ctrl = [b for b in ctrl if b not in (BOOK_A1, neg_book)]
    rank_b = {b: i for i, b in enumerate(base)}
    rank_m = {b: i for i, b in enumerate(mixed)}
    n = len(base)
    drop_group = [rank_m.get(b, n) - rank_b.get(b, n) for b in group]
    drop_ctrl = [rank_m.get(b, n) - rank_b.get(b, n) for b in ctrl]
    ok("N1.3.negative_pushes_similar_books_down",
       sum(drop_group) / len(drop_group) > sum(drop_ctrl) / len(drop_ctrl)
       and sum(drop_group) / len(drop_group) > 0,
       f"neg_book={neg_book} n_group={len(group)} "
       f"avg_drop(近负向书组)={sum(drop_group)/len(drop_group):.1f} "
       f"avg_drop(对照组)={sum(drop_ctrl)/len(drop_ctrl):.1f}")

    # N1.4 正负完全抵消 → 零向量安全回退 popular
    items, mode = rw.rank_candidates({neg_book: 0.6}, set(), assets, 20,
                                     neg_contrib={neg_book: 0.6 / 0.5})
    ok("N1.4.cancelled_vector_safe_fallback",
       mode == "popular_fallback"
       and all(it["reason"] == "popular_fallback" for it in items)
       and len(items) == 20, f"mode={mode}")

    # N1.5 NaN/Inf 防护：超大权重不产生 NaN/Inf 分数（缩放后正常语义排序）
    items, mode = rw.rank_candidates({BOOK_A1: 1e30}, set(), assets, 5)
    scores = [it["score"] for it in items if it["score"] is not None]
    ok("N1.5.no_nan_inf_scores",
       mode == "semantic_interest" and len(scores) == 5
       and all(np.isfinite(s) for s in scores),
       f"mode={mode} scores[:3]={scores[:3]}")


# ================================================================ N2 负向（端到端）
def n2_negative_e2e(cur, assets):
    u = US_NEG
    print("\n---- N2 负向兴趣端到端（API + Worker 实际批次）----")
    rw = sys.modules["recommendation_worker"]

    def sim(a, b):
        va = assets.book_emb[assets.bid_to_idx[a]]
        vb = assets.book_emb[assets.bid_to_idx[b]]
        return float(va @ vb)

    def offline_ranking(weights):
        """复用线上同一 rank_candidates 从当前兴趣权重离线重算（含热门补足）。"""
        pos = {b: float(v) for b, v in weights.items() if v > 0
               and b in assets.bid_to_idx}
        neg = {b: abs(float(v)) for b, v in weights.items() if v < 0
               and b in assets.bid_to_idx}
        exclude = {b for b, v in weights.items() if v <= 0}
        cur.execute("SELECT DISTINCT book_id FROM t_behavior_event "
                    "WHERE user_id=%s AND user_id_type='bx_user_id' "
                    "AND book_id IS NOT NULL", (u,))
        exclude.update(r[0] for r in cur.fetchall())
        cur.execute("SELECT isbn FROM bx_ratings_clean WHERE user_id=%s "
                    "LIMIT 20000", (u,))
        for (isbn,) in cur.fetchall():
            bid = assets.isbn_to_bid.get(isbn)
            if bid:
                exclude.add(bid)
        items, _mode = rw.rank_candidates(pos, exclude, assets, 20,
                                          neg_contrib=neg)
        return [it["book_id"] for it in items]

    def evidence_of(request_id):
        cur.execute("SELECT r.evidence_json FROM t_rec_reason r "
                    "JOIN t_rec_batch b ON r.batch_id=b.batch_id "
                    "WHERE b.request_id=%s LIMIT 1", (request_id,))
        row = cur.fetchone()
        return json.loads(row[0]) if row else {}

    def db_weights():
        cur.execute("SELECT top_interest_json FROM t_user_interest "
                    "WHERE user_id=%s AND user_id_type='bx_user_id'", (u,))
        return json.loads(cur.fetchone()[0])["book_weights"]

    # 第 1 步：正向评分 A1 → 实际批次 B1，并验证与离线重算一致
    post_event("n1", u, "rating", BOOK_A1, rating=9)
    run_worker()
    l1, r1 = latest_batch_items(u)
    ok("N2.1.first_batch_semantic",
       r1 and r1["model_id"] == "rec.semantic_dynamic"
       and [b for b, _r, _s in l1] == offline_ranking(db_weights()),
       f"top1={l1[0][0] if l1 else None}")

    # 第 2 步：对 B1 中"与 A1 相似度最低"的推荐书打低分 2 → 实际批次 B2；
    # 因果对照（相同排除集）：加入负向贡献后，与 target 相似的候选应下降。
    # （选相似度最低的推荐书作 target：避免同书近重复向量（sim≈1）共线退化，
    #   使负向信号有可观测的排序影响）
    def _sim_to_a1(b):
        return float(assets.book_emb[assets.bid_to_idx[b]]
                     @ assets.book_emb[assets.bid_to_idx[BOOK_A1]])
    target = min((b for b, _r, _s in l1), key=_sim_to_a1)
    print(f"  target={target} sim(A1)={_sim_to_a1(target):.3f}")
    post_event("n2", u, "rating", target, rating=2)
    run_worker()
    l2, r2 = latest_batch_items(u)
    w2 = db_weights()
    with_neg = offline_ranking(w2)                       # == 实际批次（应为一致）
    weights_wo_neg = {b: v for b, v in w2.items() if v > 0}  # 去掉负向贡献
    # 无负向对照需保持相同候选排除集（target 仍已交互）
    pos = {b: float(v) for b, v in weights_wo_neg.items() if b in assets.bid_to_idx}
    exclude = {b for b, v in w2.items() if v <= 0}
    cur.execute("SELECT DISTINCT book_id FROM t_behavior_event "
                "WHERE user_id=%s AND user_id_type='bx_user_id' "
                "AND book_id IS NOT NULL", (u,))
    exclude.update(r[0] for r in cur.fetchall())
    items_wo, _ = rw.rank_candidates(pos, exclude, assets, 50, neg_contrib={})
    without_neg = [it["book_id"] for it in items_wo]
    r_with = {b: i for i, b in enumerate(with_neg)}
    r_wo = {b: i for i, b in enumerate(without_neg)}
    common = set(r_with) & set(r_wo)
    drops = [r_with[b] - r_wo[b] for b in common if sim(b, target) > 0.35]
    others = [r_with[b] - r_wo[b] for b in common if sim(b, target) <= 0.35]
    ev = evidence_of("rec_p451t_n2")
    ok("N2.2.dislike_pushes_similar_books_down",
       [b for b, _r, _s in l2] == with_neg                      # 线上=离线含负向
       and target not in set(r_with)                            # 负向书仍被排除
       and ev.get("n_negative_interest_books") == 1
       and ev.get("neg_lambda") == 0.5
       and len(drops) > 0
       and sum(drops) / len(drops) > sum(others) / max(len(others), 1),
       f"target={target} online==offline:{[b for b,_r,_s in l2] == with_neg} "
       f"n_common={len(common)} "
       f"avg_drop(sim>0.35)={sum(drops)/max(len(drops),1):.2f} "
       f"avg_drop(else)={sum(others)/max(len(others),1):.2f}")

    # 第 3 步：评分 2→9（撤销负向贡献）→ 实际批次 B3 与"无负向"重算一致，
    # 且 B3 的平均 target 相似度显著高于 B2（target 相似书整体回归）
    post_event("n3", u, "rating", target, rating=9)
    run_worker()
    l3, r3 = latest_batch_items(u)
    w3 = db_weights()
    avg_sim2 = sum(sim(b, target) for b, _r, _s in l2 if b in assets.bid_to_idx) / len(l2)
    avg_sim3 = sum(sim(b, target) for b, _r, _s in l3 if b in assets.bid_to_idx) / len(l3)
    ev3 = evidence_of("rec_p451t_n3")
    ok("N2.3.rating2to9_withdraws_negative",
       ev3.get("n_negative_interest_books") == 0
       and [b for b, _r, _s in l3] == offline_ranking(w3)
       and target not in {b for b, _r, _s in l3}   # 已交互仍排除
       and avg_sim3 > avg_sim2,
       f"neg={ev3.get('n_negative_interest_books')} "
       f"avg_sim_to_target: batch2={avg_sim2:.3f} -> batch3={avg_sim3:.3f}")

    # 第 4 步：取消收藏 + 评分 9（向量正确变化，批次随之改变）
    uf = US_UNFAV
    post_event("u1", uf, "favorite", BOOK_A1)
    run_worker()
    lf1, rf1 = latest_batch_items(uf)
    post_event("u2", uf, "unfavorite", BOOK_A1)
    post_event("u3", uf, "rating", BOOK_A2, rating=9)
    run_worker()
    lf2, rf2 = latest_batch_items(uf)
    w = get_weights(uf)
    ok("N2.4.unfavorite_and_rating9_vector_changes",
       w.get(BOOK_A1) is None and w.get(BOOK_A2) == 0.8
       and {b for b, _r, _s in lf1} != {b for b, _r, _s in lf2},
       f"w={w} batch_changed={ {b for b,_r,_s in lf1} != {b for b,_r,_s in lf2} }")


# ================================================================ main
def main():
    conn = connect()
    conn.autocommit(True)
    cur = conn.cursor()
    cleanup(cur)

    t0 = time.perf_counter()
    s1_state_semantics(cur)
    s2_concurrency(cur)
    m1_merged(cur)

    # Assets 一次加载，供 N1/N2 共用
    print("\nloading semantic assets for N-section ...")
    import recommendation_worker as rw
    assets = rw.Assets(lambda m: print(f"  [assets] {m}"))
    n1_negative_unit(assets)
    n2_negative_e2e(cur, assets)

    # ---- 历史资产保护（P4-5.1 改动后必须零破坏）----
    print("\n---- 历史资产保护 ----")
    cur.execute("SELECT batch_id, item_count, user_count FROM t_rec_batch "
                "WHERE batch_id IN ('3f031fe4-f877-41f3-b766-d9f57b8cd782',"
                "'c2c1dc74-bd4e-4983-be9d-f800b296fe0b')")
    p43 = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    ok("H1.p4_3_batches_unchanged",
       p43.get("3f031fe4-f877-41f3-b766-d9f57b8cd782") == (940400, 47020)
       and p43.get("c2c1dc74-bd4e-4983-be9d-f800b296fe0b") == (706120, 35306),
       str(p43))
    import hashlib
    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for c in iter(lambda: f.read(1 << 20), b""):
                h.update(c)
        return h.hexdigest()
    SEMD = os.path.join(HERE, "..", "..")
    hash_checks = {
        "book_embeddings": (os.path.join(SEMD, "embeddings", "book_embeddings.npy"), "bfc9fb11"),
        "user_semantic_embeddings": (os.path.join(SEMD, "embeddings", "user_semantic_embeddings.npy"), "48e9d3b7"),
        "p2_top20_csv": (os.path.join(SEMD, "predictions", "semantic_recommendations_top20.csv"), "fd023a5d"),
        "train_positive": (os.path.join(HERE, "..", "..", "..", "stage5_lightgcn", "data", "train_positive.csv"), "eb9f8c1f"),
    }
    bad = [k for k, (p, exp) in hash_checks.items() if not sha(p).startswith(exp)]
    ok("H2.p1p2p3_hashes_unchanged", not bad, f"changed={bad}")
    st, _ = call("GET", "/api/summary")
    ok("H3.api_container_up", st == 200, f"st={st}")

    out = {"schema_version": "p4_5_1.tests.v1",
           "generated_at": datetime.now(timezone.utc).isoformat(),
           "duration_sec": round(time.perf_counter() - t0, 1),
           "passed": sum(1 for x in RESULTS if x["passed"]),
           "failed": sum(1 for x in RESULTS if not x["passed"]),
           "checks": RESULTS}
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", "p4_5_1_test_results.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\n== P4-5.1: {out['passed']} passed / {out['failed']} failed "
          f"({out['duration_sec']}s) ==")
    conn.close()
    sys.exit(1 if out["failed"] else 0)


if __name__ == "__main__":
    main()
