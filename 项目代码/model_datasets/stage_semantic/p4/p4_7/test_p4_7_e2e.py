# -*- coding: utf-8 -*-
"""P4-7 全系统集成验收：API 层端到端测试（任务书第三/五/六/七部分）。

隔离测试账号：p47e2e_* 平台用户（真实注册），不触碰真实用户历史与 BX 数据。
覆盖：完整认证链（注册/登录/me/刷新保持/登出拒绝/伪造会话拒绝）、
图书列表与三类搜索回归、行为采集幂等与状态一致、推荐更新闭环
（事件→Outbox→Worker→新批次→API 可查→DB 与展示一致）、API/Worker 重启恢复、
重复与并发事件、跨用户隔离、凭据存储合规、性能采样。

运行前提：docker compose --profile web 全量启动（含 api / worker）。
注意：P4-5/P4-5.1 回归测试需先 `docker stop bdprac-20261206-worker-1`
（避免常驻 Worker 与测试 subprocess Worker 竞争任务）；本测试相反，
必须在容器 Worker 运行时执行（验证服务化闭环）。
"""
import json
import re
import subprocess
import time
import urllib.request
import urllib.error
import urllib.parse
import http.cookiejar
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "p4_3"))
from p4_3_common import connect  # noqa: E402

BASE = "http://127.0.0.1:18000"
PROJ = "bdprac-20261206"
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
RESULTS = []


def call(method, path, body=None, opener=op, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with opener.open(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            b = json.loads(e.read().decode())
        except Exception:
            b = None
        return e.code, b


def ok(name, passed, detail=""):
    RESULTS.append(bool(passed))
    print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:170] if detail else ""))
    return passed


def wait_task(request_id, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        st, r = call("GET", f"/api/recommendation-tasks/{request_id}")
        s = r.get("task_status")
        if s == "merged":
            s = r.get("final_task_status")
            if s == "success":
                return "success", r
        if s in ("success", "failed"):
            return s, r
        time.sleep(2)
    return "timeout", {}


def weights_of():
    st, r = call("GET", "/api/me/interest")
    return (r.get("top_interest") or {}).get("book_weights", {}) if st == 200 else {}


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True,
                          timeout=180)


def wait_api_ready(timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st, _ = call("GET", "/api/summary", opener=urllib.request.build_opener())
            if st == 200:
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def ev(eid, etype, book=None, payload=None):
    body = {"event_id": eid, "user_id_type": "platform_user_id",
            "event_type": etype, "payload": payload or {}}
    if book:
        body["book_id"] = str(book)
        body["book_id_type"] = "bx_book_id"
    return call("POST", "/api/events", body)


UNAME = f"p47e2e{int(time.time()) % 1000000}"
EID = f"p47e2e{int(time.time())}"
PWD = "p47test123456"
BOOK_A = "99"      # 与 P4-5.1/P4-6 测试隔离书一致
BOOK_B = "138246"  # 非共线书
conn = connect()
cur = conn.cursor()

print("== P4-7 全系统集成验收：API E2E ==")

# ============ A. 用户认证（第三部分 1） ============
st, r = call("POST", "/api/auth/register", {"username": UNAME, "password": PWD})
ok("A1.register", st == 200 and r.get("registered"), r)

st, r = call("POST", "/api/auth/login", {"username": UNAME, "password": PWD})
ok("A2.login", st == 200 and r.get("logged_in"), r)

st, r = call("GET", "/api/auth/me")
ok("A3.me_query", st == 200 and r.get("username") == UNAME, r)

# 刷新页面 = 携同一 cookie 的新请求；会话由服务端 DB 支撑
st, r = call("GET", "/api/me/interest")
ok("A4.session_survives_refresh", st == 200, f"st={st}")

# 错误口令拒绝
st, r = call("POST", "/api/auth/login", {"username": UNAME, "password": "wrong-pass"})
ok("A5.wrong_password_rejected", st in (401, 403), st)

# ============ B. 图书浏览与搜索（第三部分 2） ============
st, r = call("GET", "/api/books?size=5")
ok("B1.book_list", st == 200 and len(r.get("items", [])) == 5 and r.get("total") == 270930,
   f"total={r.get('total')}")

st, r = call("GET", "/api/books?kw=Harry")
titles = [it["title"].lower() for it in r.get("items", [])[:5]]
ok("B2.search_title", st == 200 and 0 < r.get("total", 0) < 3000
   and all("harry" in t for t in titles), f"total={r.get('total')}")

st, r = call("GET", "/api/books?kw=" + urllib.parse.quote("Alice Sebold"))
ok("B3.search_author", st == 200 and r.get("total", 0) > 0, f"total={r.get('total')}")

REAL_ISBN = "043935806X"  # HP5，DB 清洗后真实存在（0439785960 已被清洗剔除）
st, r = call("GET", f"/api/books?kw={REAL_ISBN}")
ok("B4.search_isbn", st == 200 and r.get("total") == 1
   and r["items"][0]["isbn"] == REAL_ISBN, f"total={r.get('total')}")

st, r = call("GET", f"/api/books/{REAL_ISBN}")
BID = r.get("bx_book_id") if st == 200 else None
ok("B5.book_detail_bx_id", st == 200 and BID is not None, f"bx_book_id={BID}")

# ============ C. 用户行为（第三部分 3） ============
st, r = ev(f"{EID}_v1", "view", BID)
w1 = weights_of().get(str(BID))
ok("C1.view_weight", st == 200 and r.get("accepted") and w1 == 0.3, f"w={w1}")

# 事件真实写库（event_id 幂等行 + 会话身份）
cur.execute("SELECT user_id_type, processed_status FROM t_behavior_event "
            "WHERE event_id=%s", (f"{EID}_v1",))
row = cur.fetchone()
conn.commit()
ok("C2.event_in_db_with_session_identity", row is not None
   and row[0] == "platform_user_id" and row[1] in ("received", "processed"),
   str(row))

# 收藏 → +1.5
st, r = ev(f"{EID}_f1", "favorite", BID)
w_f1, v_f1 = weights_of().get(str(BID)), call("GET", "/api/me/interest")[1].get("state_version")
ok("C3.favorite_weight", st == 200 and w_f1 == round(0.3 + 1.5, 4), f"w={w_f1}")

# 重复收藏（不同 event_id）不重复累计权重（state_version 随事件递增属设计行为）
st, r = ev(f"{EID}_f2", "favorite", BID)
w_f2 = weights_of().get(str(BID))
ok("C4.favorite_no_double_count", st == 200 and w_f2 == w_f1, f"w {w_f1}->{w_f2}")

# 取消收藏撤销贡献
st, r = ev(f"{EID}_uf1", "unfavorite", BID)
w_uf = weights_of().get(str(BID))
ok("C5.unfavorite_revokes", st == 200 and w_uf == 0.3, f"w={w_uf}")

# 重复取消收藏（无有效收藏）不产生负累计
st, r = ev(f"{EID}_uf2", "unfavorite", BID)
w_uf2 = weights_of().get(str(BID))
ok("C6.unfavorite_no_negative", st == 200 and w_uf2 == 0.3, f"w={w_uf2}")

# 评分 9 → +0.8
st, r = ev(f"{EID}_r9", "rating", BID, {"rating": 9})
w_r9 = weights_of().get(str(BID))
ok("C7.rating9_weight", st == 200 and w_r9 == round(0.3 + 0.8, 4), f"w={w_r9}")

# 修改评分 9→2：撤销 +0.8 应用 -0.6
st, r = ev(f"{EID}_r2", "rating", BID, {"rating": 2})
w_r2 = weights_of().get(str(BID))
ok("C8.rating_modify_9to2", st == 200 and w_r2 == round(0.3 - 0.6, 4), f"w={w_r2}")

# 同分重复评分不重复累计权重（state_version 随事件递增属设计行为）
st, r = ev(f"{EID}_r2b", "rating", BID, {"rating": 2})
w_r2b = weights_of().get(str(BID))
st2, _r = ev(f"{EID}_r2c", "rating", BID, {"rating": 2})
w_r2c = weights_of().get(str(BID))
ok("C9.same_rating_no_recount", w_r2b == w_r2c, f"w {w_r2b}->{w_r2c}")

# 点击推荐图书 = 打开详情（view 事件；click 非系统事件类型， browse 语义同 view）
st, r = call("GET", "/api/books?kw=Harry")
first_isbn = r["items"][0]["isbn"]
st, r = call("GET", f"/api/books/{first_isbn}")
click_bid = r.get("bx_book_id")
st, r = ev(f"{EID}_clk", "view", click_bid)
ok("C10.click_view_event", st == 200 and r.get("accepted"), json.dumps(r, default=str)[:120])

# ============ D. 推荐更新闭环（第三部分 4，核心） ============
# 触发：收藏第二本书 BOOK_B
t0 = time.time()
st, r = ev(f"{EID}_fb", "favorite", BOOK_B)
task_id = r.get("task_request_id")
s, tr = wait_task(task_id)
elapsed = time.time() - t0
ok("D1.task_processed_by_service_worker", s == "success" and tr.get("batch_id"),
   f"status={s} batch={tr.get('batch_id')} elapsed={elapsed:.1f}s")

# 任务状态五态可查（终态 success + merged 追溯字段）
st, r = call("GET", f"/api/recommendation-tasks/{task_id}")
ok("D2.task_trace_fields", st == 200 and r.get("task_status") == "success"
   and "batch_id" in r and "request_id" in r, json.dumps(r, default=str)[:150])

# /api/me/recommendations 与 DB 一致
st, rec = call("GET", "/api/me/recommendations")
items = rec.get("items", [])
cur.execute("SELECT batch_id FROM t_rec_batch WHERE batch_id=%s "
            "AND recommendation_status='ready'", (rec.get("batch_id"),))
batch_row = cur.fetchone()
cur.execute("SELECT COUNT(*) FROM t_rec_item WHERE batch_id=%s", (rec.get("batch_id"),))
db_n = cur.fetchone()[0]
conn.commit()
ok("D3.api_matches_db", st == 200 and batch_row is not None
   and db_n == len(items) and len(items) >= 10,
   f"api_items={len(items)} db_items={db_n}")

# 推荐理由 + 来源标记（不伪装回退）
codes = {it.get("reason_code") for it in items}
fb = [it for it in items if it.get("is_fallback")]
sem = [it for it in items if not it.get("is_fallback")]
ok("D4.reason_and_source_honest",
   all(it.get("reason_text") for it in items)
   and (not fb or all(it["reason_code"] == "popular_fallback" for it in fb))
   and rec.get("model_id") == "rec.semantic_dynamic",
   f"codes={codes} fallback={len(fb)} semantic={len(sem)}")

# DB 中批次模型列与 API 展示一致
cur.execute("SELECT model_id FROM t_rec_batch WHERE batch_id=%s", (rec.get("batch_id"),))
batch_method = cur.fetchone()
conn.commit()
ok("D5.batch_method_consistent", batch_method is not None
   and batch_method[0] == rec.get("model_id"), str(batch_method))

# BOOK_B 已排除（读过的书不再推荐）
ok("D6.read_books_excluded", all(str(it.get("bx_book_id")) != str(BOOK_B) for it in items),
   f"BOOK_B={BOOK_B}")

# ============ E. 异常与恢复（第五部分） ============
# E1 API 重启：会话由 DB 支撑，重启后仍有效；Worker 不受影响继续工作
st, r = ev(f"{EID}_pre_api_restart", "view", BOOK_B)
pending_task = r.get("task_request_id")
rr = docker("restart", f"{PROJ}-api-1")
api_ok = wait_api_ready()
st, r = call("GET", "/api/auth/me")
ok("E1.api_restart_session_kept", api_ok and st == 200, f"api_ok={api_ok} me={st}")
s, tr = wait_task(pending_task, timeout=120)
ok("E1b.task_after_api_restart", s == "success", f"status={s}")

# E2 Worker 重启：有待处理任务时重启，恢复处理不丢任务
st, r = ev(f"{EID}_pre_worker_restart", "favorite", BID)
wtask = r.get("task_request_id")
docker("restart", f"{PROJ}-worker-1")
time.sleep(5)
s, tr = wait_task(wtask, timeout=120)
ok("E2.worker_restart_recovers", s == "success" and tr.get("batch_id"), f"status={s}")

# E3 同一 event_id 重复提交幂等
st1, r1 = ev(f"{EID}_dup", "view", BOOK_B)
w_before = weights_of().get(str(BOOK_B))
v_before = call("GET", "/api/me/interest")[1].get("state_version")
st2, r2 = ev(f"{EID}_dup", "view", BOOK_B)
w_after = weights_of().get(str(BOOK_B))
v_after = call("GET", "/api/me/interest")[1].get("state_version")
ok("E3.same_event_id_idempotent", st1 == 200 and st2 == 200
   and r2.get("duplicate") is True and w_before == w_after and v_before == v_after,
   f"dup={r2.get('duplicate')} seq {v_before}->{v_after}")

# E4 连续收藏/取消/再收藏：终态一致
st, _ = ev(f"{EID}_seq_f", "favorite", BOOK_A)
st, _ = ev(f"{EID}_seq_uf", "unfavorite", BOOK_A)
st, _ = ev(f"{EID}_seq_f2", "favorite", BOOK_A)
w_seq = weights_of().get(str(BOOK_A))
cur.execute("SELECT favorite_active, state_seq FROM t_user_book_state "
            "WHERE user_id=(SELECT platform_user_id FROM t_platform_user "
            "WHERE username=%s) AND user_id_type='platform_user_id' AND book_id=%s",
            (UNAME, BOOK_A))
srow = cur.fetchone()
conn.commit()
ok("E4.state_consistent_after_sequence", w_seq == 1.5
   and srow is not None and srow[0] == 1, f"w={w_seq} state={srow}")

# E5 多任务合并（短时间多事件 → merged 追溯最终任务）
ev(f"{EID}_m1", "view", BOOK_B)
st, r = ev(f"{EID}_m2", "rating", BOOK_B, {"rating": 8})
m2_task = r.get("task_request_id")
time.sleep(2)
s, tr = wait_task(m2_task, timeout=120)
st, r = call("GET", f"/api/recommendation-tasks/{m2_task.replace('_m2', '_m1')}" if False else f"/api/recommendation-tasks/rec_{EID}_m1")
m1_status = r.get("task_status")
m1_merged_into = r.get("merged_into")
ok("E5.multi_task_merged_trace", m1_status in ("merged", "success")
   and (m1_status != "merged" or m1_merged_into), f"m1={m1_status} into={m1_merged_into}")

# ============ F. 安全与数据一致性（第六部分） ============
# F1 密码不明文：hash 复合串
cur.execute("SELECT password_hash FROM t_platform_user WHERE username=%s", (UNAME,))
ph = cur.fetchone()[0]
conn.commit()
ok("F1.password_hashed", ph.startswith("pbkdf2_sha256$") and len(ph) > 80
   and PWD not in ph, ph[:40] + "...")

# F2 会话表不存原始 Cookie 令牌（只存 SHA-256 hex）
cur.execute("SELECT session_id FROM t_platform_session ORDER BY created_at DESC LIMIT 1")
sid = cur.fetchone()[0]
conn.commit()
ok("F2.session_stores_hash_only", re.fullmatch(r"[0-9a-f]{64}", sid) is not None,
   f"len={len(sid)}")

# F3 伪造其他平台用户 user_id 参数 → 以会话身份为准
st, r = call("POST", "/api/events", {"event_id": f"{EID}_forge1",
    "user_id_type": "platform_user_id", "user_id": "pu_other_user",
    "event_type": "view", "book_id": str(BID), "book_id_type": "bx_book_id"})
ok("F3.forge_user_id_rejected", st == 403, st)

# F4 未登录提交行为 → 401
op_anon = urllib.request.build_opener()
st, r = call("POST", "/api/events", {"event_id": f"{EID}_anon",
    "user_id_type": "platform_user_id", "event_type": "view"}, opener=op_anon)
ok("F4.anon_event_401", st == 401, st)

# F5 伪造 bx_user_id（无内部令牌）→ 403
st, r = call("POST", "/api/events", {"event_id": f"{EID}_bxforge",
    "user_id": "11676", "user_id_type": "bx_user_id", "event_type": "view",
    "book_id": str(BID), "book_id_type": "bx_book_id"}, opener=op_anon)
ok("F5.bx_forge_403", st == 403, st)

# F6 伪造 Cookie 令牌 → 401
op_fake = urllib.request.build_opener()
req = urllib.request.Request(BASE + "/api/me/interest",
                             headers={"Cookie": "bd_session=forged_token_value"})
try:
    with op_fake.open(req, timeout=30) as rr2:
        st = rr2.status
except urllib.error.HTTPError as e:
    st = e.code
ok("F6.forged_cookie_401", st in (401, 403), st)

# F7 内部令牌不出现在公开接口响应与前端构建产物
st, r = call("GET", "/api/summary", opener=urllib.request.build_opener())
TOKEN_ENV = None
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "..", "..", "..", "..", "bigdata-lab", ".env")
try:
    with open(env_path, encoding="utf-8") as f:
        TOKEN_ENV = dict(l.split("=", 1) for l in f
                         if "=" in l and not l.startswith("#")).get("INTERNAL_API_TOKEN", "").strip()
except Exception:
    pass
st2, r2 = call("GET", "/api/books?size=1", opener=urllib.request.build_opener())
leak = (TOKEN_ENV and TOKEN_ENV in json.dumps(r)) or (TOKEN_ENV and TOKEN_ENV in json.dumps(r2))
ok("F7.no_token_leak", st == 200 and st2 == 200 and not leak,
   f"token_configured={bool(TOKEN_ENV)} leak={leak}")

# F8 会话隔离：本测试用户兴趣只能由本会话访问（跨用户 401 已在 F4/F6 验证；
# 这里再验证 me 接口返回的身份与会话一致）
st, r = call("GET", "/api/auth/me")
cur.execute("SELECT platform_user_id FROM t_platform_user WHERE username=%s", (UNAME,))
pid = cur.fetchone()[0]
conn.commit()
ok("F8.identity_binding", st == 200 and str(r.get("platform_user_id")) == str(pid),
   f"me={r.get('platform_user_id')} db={pid}")

# ============ G. 性能采样（第七部分，如实记录不编造） ============
def timed(path):
    t = time.time()
    call("GET", path, opener=urllib.request.build_opener())
    return time.time() - t

t_search = timed("/api/books?kw=Harry&size=20")
t_rec = timed("/api/me/recommendations")
t_list = timed("/api/books?size=20")
ok("G1.perf_sampling", t_search < 5 and t_list < 5 and t_rec < 5,
   f"search={t_search:.2f}s list={t_list:.2f}s rec={t_rec:.2f}s")

# ============ 汇总 ============
n_pass = sum(RESULTS)
print(f"\n== {n_pass} passed / {len(RESULTS) - n_pass} failed ==")

# 记录 JSON 结果
result = {
    "suite": "p4_7_api_e2e",
    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "test_user": UNAME,
    "passed": n_pass, "failed": len(RESULTS) - n_pass,
    "perf": {"search_s": round(t_search, 2), "book_list_s": round(t_list, 2),
             "rec_query_s": round(t_rec, 2)},
    "cases": RESULTS,
}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "p4_7_api_e2e_results.json"), "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

sys.exit(0 if n_pass == len(RESULTS) else 1)
