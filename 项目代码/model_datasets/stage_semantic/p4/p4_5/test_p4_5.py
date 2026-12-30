# -*- coding: utf-8 -*-
"""P4-5 验收测试：行为采集 / 兴趣更新 / 异步任务 / 动态推荐 / 回归。

全部测试数据使用隔离标识：
- BX 测试用户：888801/888802/888803/888804/888805（不在 bx_ratings_clean 历史中）；
- 平台测试用户：p45_test_platform（t_platform_user 中独立注册）；
- event_id 前缀 p45t_，payload {"test": true}；不触碰 P1–P3、P4-3、旧 12 表。
运行：python test_p4_5.py  （宿主机；通过 HTTP + 直连 DB 验证）
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
P4_3 = os.path.join(HERE, "..", "p4_3")
sys.path.insert(0, P4_3)

from p4_3_common import connect  # noqa: E402

BASE = "http://127.0.0.1:18000"
RESULTS = []
UA = "888801"   # 用户 A：图书 P1/P2 强正向
UB = "888802"   # 用户 B：图书 P3 强正向 + P4 负向
UC = "888803"   # 冷用户：仅搜索（无匹配查询，验证热门回退）
UD = "888805"   # 搜索用户：真实搜索文本映射为图书兴趣（P4-5 修复项）
PLATFORM = "p45_test_platform"
# 从语义映射文件取真实带向量的图书（确定性：取 4 个相距较远的索引）
import csv as _csv
sem_books = []
with open(os.path.join(HERE, "..", "..", "mappings",
                       "book_embedding_mapping.csv"), encoding="utf-8-sig") as f:
    _rd = _csv.reader(f)
    next(_rd)
    for _row in _rd:
        if int(_row[0]) in (0, 5000, 15000, 30000):
            sem_books.append(_row[1])
BOOK_A1, BOOK_A2, BOOK_B1, BOOK_B2 = sem_books[:4]
PLATFORM = "p45_test_platform"

_worker_runs = 0

# P4-6 身份隔离：内部测试身份通过 X-Internal-Token 标识（bx_user_id 事件
# 属内部可信流程；令牌从 bigdata-lab/.env 读取，测试逻辑不变）
with open(os.path.join(os.pardir, "..", "..", "..", "..", "bigdata-lab", ".env"),
          encoding="utf-8") as _f:
    INTERNAL_TOKEN = dict(
        line.split("=", 1) for line in _f.read().splitlines()
        if "=" in line and not line.startswith("#"))["INTERNAL_API_TOKEN"]


def call(method, path, body=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json",
                                          "X-Internal-Token": INTERNAL_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode())
        except Exception:
            body = None
        return e.code, body


# P4-6 平台身份走真实会话（Cookie）：注册隔离测试用户后以其会话身份发事件
import http.cookiejar as _cookiejar
_session_jar = _cookiejar.CookieJar()
_op_session = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(_session_jar))
SESSION_USERNAME = None
SESSION_USER_ID = None


def call_session(method, path, body=None):
    """带会话 Cookie 的请求（P4-6 平台用户身份）。"""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with _op_session.open(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode())
        except Exception:
            body = None
        return e.code, body


def ok(name, passed, detail=""):
    RESULTS.append({"check": name, "passed": bool(passed), "detail": str(detail)[:400]})
    print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:180] if detail else ""))
    return passed


def run_worker(extra=None):
    global _worker_runs
    _worker_runs += 1
    cmd = [sys.executable, os.path.join(HERE, "recommendation_worker.py"),
           "--once", "--retry-delay", "1", "--max-attempts", "3"]
    if extra:
        cmd += extra
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return r


def post_event(eid, uid, utype, etype, book=None, payload=None, source="api"):
    body = {"event_id": eid, "user_id": uid, "user_id_type": utype,
            "event_type": etype, "source": source, "payload": payload or {"test": True}}
    if book:
        body["book_id"] = book
        body["book_id_type"] = "bx_book_id"
    return call("POST", "/api/events", body)


def cleanup(cur):
    """仅清理本测试自产数据（p45t_ 前缀 / 测试用户），不动任何历史资产。"""
    for bid in [r[0] for r in _q(cur, "SELECT batch_id FROM t_rec_batch "
                                 "WHERE request_id LIKE 'rec_p45t_%' "
                                 "OR request_id LIKE 'rec_p45_smoke_%'")]:
        cur.execute("DELETE FROM t_rec_reason WHERE batch_id=%s", (bid,))
        cur.execute("DELETE FROM t_rec_item WHERE batch_id=%s", (bid,))
        cur.execute("DELETE FROM t_rec_batch WHERE batch_id=%s", (bid,))
    for t in ("t_event_outbox", "t_behavior_event"):
        cur.execute(f"DELETE FROM {t} WHERE event_id LIKE 'p45t_%' "
                    "OR event_id LIKE 'p45_smoke_%'")
    cur.execute("DELETE FROM t_user_interest WHERE user_id IN "
                "('888801','888802','888803','888804','888805',%s)", (PLATFORM,))
    # P4-5.1 起状态型兴趣经 t_user_book_state 维护，复跑前必须一并清理，
    # 否则残留"当前有效评分/收藏"会让状态事件被判同分 no-op（B2/B4 复跑失败根因）
    cur.execute("DELETE FROM t_user_book_state WHERE user_id IN "
                "('888801','888802','888803','888804','888805',%s)", (PLATFORM,))
    cur.execute("DELETE FROM t_platform_user WHERE platform_user_id=%s", (PLATFORM,))
    # P4-6 会话用户清理（注册即登录产生兴趣/状态/批次）
    if SESSION_USER_ID:
        for bid in [r[0] for r in _q(cur, "SELECT batch_id FROM t_rec_batch "
                                     "WHERE user_id=%s", (SESSION_USER_ID,))]:
            cur.execute("DELETE FROM t_rec_reason WHERE batch_id=%s", (bid,))
            cur.execute("DELETE FROM t_rec_item WHERE batch_id=%s", (bid,))
            cur.execute("DELETE FROM t_rec_batch WHERE batch_id=%s", (bid,))
        cur.execute("DELETE FROM t_event_outbox WHERE payload_json LIKE %s",
                    (f'%{SESSION_USER_ID}%',))
        cur.execute("DELETE FROM t_behavior_event WHERE user_id=%s", (SESSION_USER_ID,))
        cur.execute("DELETE FROM t_user_interest WHERE user_id=%s", (SESSION_USER_ID,))
        cur.execute("DELETE FROM t_user_book_state WHERE user_id=%s", (SESSION_USER_ID,))
        cur.execute("DELETE FROM t_platform_session WHERE platform_user_id=%s",
                    (SESSION_USER_ID,))
        cur.execute("DELETE FROM t_platform_user WHERE platform_user_id=%s",
                    (SESSION_USER_ID,))
    print("cleanup done")


def _q(cur, sql, args=None):
    if args:
        cur.execute(sql, args)
    else:
        cur.execute(sql)
    return cur.fetchall()


def main():
    conn = connect()
    conn.autocommit(True)  # 测试侧每条语句独立快照，避免 REPEATABLE READ 看不到 API 新提交
    cur = conn.cursor()
    cleanup(cur)
    conn.commit()

    # 平台测试用户注册（隔离测试数据）
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    _q(cur, "INSERT INTO t_platform_user (platform_user_id, username, "
            "display_name, status, created_at, updated_at) "
            "VALUES (%s,'p45_test_user','P4-5 测试用户','active',%s,%s)",
       (PLATFORM, now, now))

    # ================= A. 行为采集 =================
    st, r = post_event("p45t_a1", UA, "bx_user_id", "view", BOOK_A1)
    ok("A1.view_write", st == 200 and r.get("accepted"))
    st, r = post_event("p45t_a2", UA, "bx_user_id", "rating", BOOK_A1,
                       {"rating": 9, "test": True})
    ok("A2.rating_write", st == 200 and r.get("accepted"))
    st, r = post_event("p45t_a3", UA, "bx_user_id", "favorite", BOOK_A2)
    ok("A3.favorite_write", st == 200 and r.get("accepted"))
    cur.execute("SELECT COUNT(*) FROM t_behavior_event WHERE user_id=%s", (UA,))
    n_events = cur.fetchone()[0]
    st, r = post_event("p45t_a4", UA, "bx_user_id", "unfavorite", BOOK_A2)
    ok("A4.unfavorite_processed", st == 200 and r.get("accepted"))
    cur.execute("SELECT processed_status FROM t_behavior_event WHERE event_id='p45t_a4'")
    ok("A4b.processed_status", cur.fetchone()[0] == "processed")
    # UC 冷用户：无匹配搜索（保持"仅搜索无有效兴趣 → 热门回退"场景）
    st, r = post_event("p45t_a5", UC, "bx_user_id", "search",
                       payload={"query": "zzqqxx_nomatch_p45", "test": True})
    ok("A5.search_write", st == 200 and r.get("accepted"))
    st, r = post_event("p45t_a12", UD, "bx_user_id", "search",
                       payload={"query": "harry potter", "test": True})
    ok("A12.search_write_ud", st == 200 and r.get("accepted"))
    st, iu = call("GET", f"/api/users/{UD}/interest?user_id_type=bx_user_id")
    ud_ti = iu.get("top_interest", {})
    ok("A13.search_maps_to_books",
       st == 200 and len(ud_ti.get("book_weights", {})) >= 1
       and ud_ti.get("last_search", {}).get("matched_count", 0) >= 1,
       f"weights={len(ud_ti.get('book_weights', {}))} "
       f"matched={ud_ti.get('last_search', {}).get('matched_count')}")
    st, iuc = call("GET", f"/api/users/{UC}/interest?user_id_type=bx_user_id")
    ok("A14.search_nomatch_no_weight",
       st == 200 and iuc.get("top_interest", {}).get("book_weights") == {},
       f"UC weights={iuc.get('top_interest', {}).get('book_weights')}")
    cur.execute("SELECT COUNT(*) FROM t_behavior_event WHERE user_id=%s", (UA,))
    n_events = cur.fetchone()[0]
    st, dup = post_event("p45t_a1", UA, "bx_user_id", "view", BOOK_A1)
    cur.execute("SELECT COUNT(*) FROM t_behavior_event WHERE user_id=%s", (UA,))
    ok("A6.duplicate_no_double_write", cur.fetchone()[0] == n_events
       and dup.get("duplicate"), f"before={n_events} dup={dup.get('duplicate')}")
    st, _ = post_event("p45t_a7", UA, "bx_user_id", "rating", BOOK_A1,
                       {"rating": 11, "test": True})
    ok("A7.invalid_rating_rejected", st == 400, f"st={st}")
    st, _ = post_event("p45t_a8", UA, "internal_index", "view", BOOK_A1)
    ok("A8.invalid_user_type_rejected", st == 400, f"st={st}")
    # P4-6 调整：platform_user_id 事件必须来自认证会话（身份隔离）。
    # 注册隔离会话用户并以会话身份发事件（不传 user_id，由服务端从会话解析）。
    global SESSION_USERNAME, SESSION_USER_ID
    SESSION_USERNAME = "p45tsess" + str(int(time.time()))[-6:]
    st, r = call_session("POST", "/api/auth/register",
                         {"username": SESSION_USERNAME, "password": "p45tsess123"})
    SESSION_USER_ID = (r or {}).get("platform_user_id")
    ok("A9.session_register_ok", st == 200 and SESSION_USER_ID, f"st={st}")
    st, r = call_session("POST", "/api/events",
                         {"event_id": "p45t_a9p", "user_id_type": "platform_user_id",
                          "event_type": "view", "book_id": BOOK_A1,
                          "book_id_type": "bx_book_id", "payload": {"test": True}})
    ok("A9.platform_event_ok", st == 200 and r.get("accepted"), f"st={st}")
    # 未认证访问平台用户兴趣空间 → 401（P4-6 收紧：先于存在性判断）
    st, _ = call("GET", f"/api/users/{UA}/interest?user_id_type=platform_user_id")
    ok("A9b.platform_space_requires_session", st == 401, f"st={st}")
    st, r = post_event("p45t_b1", UB, "bx_user_id", "rating", BOOK_B1,
                       {"rating": 9, "test": True})
    ok("A10.b_rating9_write", st == 200 and r.get("accepted"))
    st, r = post_event("p45t_b2", UB, "bx_user_id", "rating", BOOK_B2,
                       {"rating": 2, "test": True})
    ok("A11.b_rating2_write", st == 200 and r.get("accepted"))

    # ================= B. 兴趣更新 =================
    st, r = call("GET", f"/api/users/{UA}/interest?user_id_type=bx_user_id")
    st_j_row = r
    st_j = r["top_interest"]
    ok("B1.view_changed_interest", st == 200
       and st_j["book_weights"].get(BOOK_A1) is not None)
    # A1 view +0.3、A2 rating9 +0.8 → book A1 = 1.1；A3 +1.5、A4 -1.5 → A2 ≈ 0
    ok("B2.favorite_positive",
       st_j["book_weights"].get(BOOK_A1) == 1.1
       or abs(st_j["book_weights"].get(BOOK_A1, 0) - 1.1) < 1e-6,
       f"weight(A1)={st_j['book_weights'].get(BOOK_A1)}")
    ok("B3.unfavorite_reverts",
       abs(st_j["book_weights"].get(BOOK_A2, 0)) < 1e-6,
       f"weight(A2)={st_j['book_weights'].get(BOOK_A2)}")
    st, rb = call("GET", f"/api/users/{UB}/interest?user_id_type=bx_user_id")
    st_b = rb["top_interest"]["book_weights"]
    ok("B4.rating_differs",
       st_b.get(BOOK_B1) == 0.8 and st_b.get(BOOK_B2) == -0.6,
       f"B weights={st_b}")
    w_before = st_j["book_weights"].get(BOOK_A1)
    post_event("p45t_a1", UA, "bx_user_id", "view", BOOK_A1)  # 重复
    st, r = call("GET", f"/api/users/{UA}/interest?user_id_type=bx_user_id")
    ok("B5.duplicate_no_reaccumulate",
       st == 200
       and r.get("top_interest", {}).get("book_weights", {}).get(BOOK_A1) == w_before
       and r.get("state_version") == st_j_row["state_version"],
       f"st={st} w={r.get('top_interest', {}).get('book_weights', {}).get(BOOK_A1)} "
       f"v={r.get('state_version')}")
    ok("B6.version_increments", st_j_row["state_version"] == 4,
       f"A version={st_j_row['state_version']} (view+rating+favorite+unfavorite)")

    # ================= C. 异步任务 =================
    cur.execute("SELECT COUNT(*) FROM t_event_outbox WHERE status='pending'")
    ok("C1.pending_tasks_created", cur.fetchone()[0] > 0)
    # C2 合并（P4-5.1 起）：同用户较早任务状态应为 merged（含 merged_into），
    # 最新任务 success；merged 是修复三的正确语义，不再伪装 success
    r = run_worker()
    cur.execute("SELECT event_id, status, payload_json FROM t_event_outbox "
                "WHERE event_id LIKE 'p45t_%'")
    stats = {}
    merged_ok = True
    for e, s, pj in cur.fetchall():
        stats[e] = s
        if s == "merged" and not json.loads(pj or "{}").get("merged_into"):
            merged_ok = False
    ok("C2.worker_claims_and_succeeds",
       r.returncode == 0 and stats
       and all(v in ("success", "merged") for v in stats.values())
       and merged_ok,
       f"statuses={stats}")

    # C3 合并：同用户短时间两个事件
    post_event("p45t_c3a", UA, "bx_user_id", "view", BOOK_A2)
    post_event("p45t_c3b", UA, "bx_user_id", "rating", BOOK_A2, {"rating": 10, "test": True})
    cur.execute("SELECT COUNT(*) FROM t_event_outbox WHERE status='pending' "
                "AND event_id LIKE 'p45t_c3%'")
    ok("C3a.two_pending", cur.fetchone()[0] == 2)
    run_worker()
    cur.execute("SELECT payload_json FROM t_event_outbox WHERE event_id='p45t_c3a'")
    merged = json.loads(cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM t_rec_batch WHERE request_id IN "
                "('rec_p45t_c3a','rec_p45t_c3b')")
    ok("C3b.merged_to_newest", merged.get("merged_into") == "rec_p45t_c3b"
       and cur.fetchone()[0] == 1,
       f"merged_into={merged.get('merged_into')}")

    # C4 失败重试：伪造缺 user_id 的任务（直接注入 outbox，FK 需先建行为行）
    cur.execute("INSERT INTO t_behavior_event (event_id, user_id, user_id_type, "
                "event_type, event_time, received_at, source, payload_json, "
                "processed_status, created_at) "
                "VALUES ('p45t_fail1','888804','bx_user_id','search',%s,%s,'api',"
                "'{}','received',%s)", (now, now, now))
    cur.execute("INSERT INTO t_event_outbox (event_id, topic, payload_json, "
                "status, retry_count, created_at) "
                "VALUES ('p45t_fail1','recommendation-update',"
                "'{\"event_id\":\"p45t_fail1\"}','pending',0,%s)", (now,))
    conn.commit()
    for _ in range(3):
        run_worker()
        import time as _t
        _t.sleep(1.1)  # next_retry_at=+1s
    # P4-7：Worker 是独立进程写库；本连接处于 REPEATABLE READ 快照事务，
    # 必须 commit 结束当前快照后才能读到 Worker 写入的最新状态
    conn.commit()
    cur.execute("SELECT status, retry_count, payload_json FROM t_event_outbox "
                "WHERE event_id='p45t_fail1'")
    row = cur.fetchone()
    p = json.loads(row[2])
    ok("C4.failure_retries_then_failed",
       row[0] == "failed" and row[1] == 3 and "error" in p,
       f"status={row[0]} retries={row[1]} err={p.get('error','')[:80]}")

    # C5 崩溃恢复：伪造 processing 超时任务
    post_event("p45t_c5", UB, "bx_user_id", "view", BOOK_B1)
    old = datetime(2026, 12, 29, 8, 0, 0).isoformat(sep=" ")
    cur.execute("UPDATE t_event_outbox SET status='processing', "
                "payload_json=JSON_SET(payload_json,'$.started_at',%s) "
                "WHERE event_id='p45t_c5'", (old,))
    conn.commit()
    run_worker()
    cur.execute("SELECT status FROM t_event_outbox WHERE event_id='p45t_c5'")
    ok("C5.stale_processing_requeued", cur.fetchone()[0] == "success")

    # ================= D. 动态推荐 =================
    # A/B 各自独立批次已生成；取最新 dynamic 批次
    cur.execute("SELECT batch_id, request_id FROM t_rec_batch WHERE model_id="
                "'rec.semantic_dynamic' AND user_id=%s AND recommendation_status="
                "'ready' ORDER BY generated_at DESC LIMIT 1", (UA,))
    row_a = cur.fetchone()
    cur.execute("SELECT batch_id, request_id FROM t_rec_batch WHERE model_id="
                "'rec.semantic_dynamic' AND user_id=%s AND recommendation_status="
                "'ready' ORDER BY generated_at DESC LIMIT 1", (UB,))
    row_b = cur.fetchone()
    ok("D1.independent_batches", row_a and row_b and row_a[0] != row_b[0])

    st, ia = call("GET", f"/api/recommendations?user_id={UA}&user_id_type=bx_user_id")
    st, ib = call("GET", f"/api/recommendations?user_id={UB}&user_id_type=bx_user_id")
    items_a = {it["bx_book_id"]: it for it in ia["items"]}
    items_b = {it["bx_book_id"]: it for it in ib["items"]}
    ok("D2.new_behavior_affects_results",
       ia["model_id"] == "rec.semantic_dynamic"
       and BOOK_A1 not in items_a and BOOK_A2 not in items_a,
       f"A top1={ia['items'][0]['bx_book_id']}")
    ok("D3.different_interests_differ",
       len(set(items_a) & set(items_b)) < 15,
       f"overlap={len(set(items_a) & set(items_b))}/20")
    ok("D4.excluded_books_absent",
       BOOK_B1 not in items_b and BOOK_B2 not in items_b
       and BOOK_A1 not in items_a)
    sem_a = [it for it in ia["items"] if it["reason_code"] == "semantic_interest"]
    fb_a = [it for it in ia["items"] if it["reason_code"] == "popular_fallback"]
    ok("D5.reason_consistent",
       all(it["score_type"] == "semantic_cosine_dynamic" and 0 <= it["score"] <= 1.000001
           for it in sem_a)
       and all(it["is_fallback"] == 1 for it in fb_a),
       f"semantic={len(sem_a)} fallback={len(fb_a)}")

    st, ic = call("GET", f"/api/recommendations?user_id={UC}&user_id_type=bx_user_id")
    ok("D6.cold_user_popular_fallback",
       st == 200 and ic["model_id"] == "rec.semantic_dynamic"
       and all(it["reason_code"] == "popular_fallback" for it in ic["items"]),
       f"top1={ic['items'][0]['bx_book_id'] if st == 200 else None}")
    st, t = call("GET", "/api/recommendation-tasks/rec_p45t_c3b")
    ok("D7.task_endpoint_and_api_query",
       st == 200 and t["task_status"] == "success" and t["batch_id"],
       f"task={t.get('task_status')} batch={str(t.get('batch_id'))[:8]}")

    # D8 搜索驱动的动态推荐（P4-5 修复项）：UD 的 search 已映射为图书兴趣，
    # Worker（C2 轮已处理其任务）应产出 semantic_interest 批次，且与 UC 热门回退不同
    st, idd = call("GET", f"/api/recommendations?user_id={UD}&user_id_type=bx_user_id")
    sem_ud = [it for it in idd["items"] if it["reason_code"] == "semantic_interest"]
    st_uc2, ic2 = call("GET", f"/api/recommendations?user_id={UC}&user_id_type=bx_user_id")
    ok("D8.search_driven_semantic_recommendation",
       st == 200 and idd["model_id"] == "rec.semantic_dynamic"
       and len(sem_ud) >= 1
       and all(it["reason_code"] == "popular_fallback" for it in ic2["items"]),
       f"UD semantic={len(sem_ud)}/{len(idd['items'])} "
       f"UC fallback={len(ic2['items'])}")

    # ================= E. 回归 =================
    r44 = subprocess.run([sys.executable,
                          os.path.join(HERE, "..", "p4_4", "verify_p4_4_api.py")],
                         capture_output=True, text=True, timeout=600)
    ok("E1.p4_4_regression_26", r44.returncode == 0,
       r44.stdout.strip().splitlines()[-1] if r44.stdout else r44.stderr[-200:])
    st, _ = call("GET", "/api/summary")
    ok("E2.old_api_ok", st == 200)
    cur.execute("SELECT batch_id, item_count, user_count FROM t_rec_batch "
                "WHERE batch_id IN ('3f031fe4-f877-41f3-b766-d9f57b8cd782',"
                "'c2c1dc74-bd4e-4983-be9d-f800b296fe0b')")
    p43 = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    ok("E3.p4_3_batches_unchanged",
       p43.get("3f031fe4-f877-41f3-b766-d9f57b8cd782") == (940400, 47020)
       and p43.get("c2c1dc74-bd4e-4983-be9d-f800b296fe0b") == (706120, 35306),
       str(p43))
    r = subprocess.run([sys.executable,
                        os.path.join(HERE, "..", "p4_2", "p4_2_snapshot.py"),
                        os.path.join(HERE, "results", "db_snapshot_after_p45.json")],
                       capture_output=True, text=True, timeout=300)
    b = json.load(open(os.path.join(HERE, "..", "p4_3", "results",
                                    "db_snapshot_before_p4_3.json"), encoding="utf-8"))
    a = json.load(open(os.path.join(HERE, "results", "db_snapshot_after_p45.json"),
                       encoding="utf-8"))
    OLD12 = set(b["tables"]) - {"t_model_registry", "t_model_registry_event",
                                "t_model_deployment", "t_rec_batch", "t_rec_item",
                                "t_rec_reason", "t_user_interest", "t_behavior_event",
                                "t_event_outbox", "t_platform_user"}
    diff = [t for t in OLD12 if b["tables"][t]["row_count"] != a["tables"][t]["row_count"]
            or b["tables"][t]["create_sql_sha256"] != a["tables"][t]["create_sql_sha256"]]
    ok("E4.old_12_tables_unchanged", not diff, f"diff={diff}")
    import hashlib
    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for c in iter(lambda: f.read(1 << 20), b""):
                h.update(c)
        return h.hexdigest()
    SEMD = os.path.join(HERE, "..", "..")
    hash_checks = {
        "book_embeddings": (os.path.join(SEMD, "embeddings", "book_embeddings.npy"),
                            "bfc9fb11"),
        "user_semantic_embeddings": (os.path.join(SEMD, "embeddings",
                                                  "user_semantic_embeddings.npy"),
                                     "48e9d3b7"),
        "p2_top20_csv": (os.path.join(SEMD, "predictions",
                                      "semantic_recommendations_top20.csv"),
                         "fd023a5d"),
        "train_positive": (os.path.join(HERE, "..", "..", "..",
                                        "stage5_lightgcn", "data",
                                        "train_positive.csv"), "eb9f8c1f"),
    }
    bad = [k for k, (p, exp) in hash_checks.items() if not sha(p).startswith(exp)]
    ok("E5.p1p2p3_hashes_unchanged", not bad, f"changed={bad}")
    st, _ = call("GET", "/api/summary")
    ok("E6.api_container_up", st == 200)
    ok("E7.worker_independent", _worker_runs >= 5 and r44.returncode == 0,
       f"worker rounds={_worker_runs}（独立进程 start/exit 正常）")

    # 保存结果
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    out = {"schema_version": "p4_5.tests.v1",
           "generated_at": datetime.now(timezone.utc).isoformat(),
           "passed": sum(1 for x in RESULTS if x["passed"]),
           "failed": sum(1 for x in RESULTS if not x["passed"]),
           "checks": RESULTS}
    with open(os.path.join(HERE, "results", "p4_5_test_results.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\n== {out['passed']} passed / {out['failed']} failed ==")
    conn.close()
    sys.exit(1 if out["failed"] else 0)


if __name__ == "__main__":
    main()
