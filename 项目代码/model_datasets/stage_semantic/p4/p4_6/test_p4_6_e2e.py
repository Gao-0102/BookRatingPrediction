# -*- coding: utf-8 -*-
"""P4-6 前后端端到端联调测试（任务书第七部分 18 项流程）。

隔离测试账号：p46e2e_* 平台用户（真实注册），不触碰真实用户历史与 BX 数据。
覆盖：注册/登录/图书列表/搜索/详情/浏览/收藏/重复收藏幂等/取消收藏/评分/
修改评分/任务触发/Worker 处理/最新批次/推荐理由/登出拒绝/越权拒绝/BX 伪造拒绝。
"""
import json
import time
import urllib.request
import urllib.error
import http.cookiejar

BASE = "http://127.0.0.1:18000"
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
RESULTS = []


def call(method, path, body=None, opener=op):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            b = json.loads(e.read().decode())
        except Exception:
            b = None
        return e.code, b


def ok(name, passed, detail=""):
    RESULTS.append(bool(passed))
    print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:160] if detail else ""))
    return passed


def wait_task(request_id, timeout=60):
    """轮询任务直至终态；merged 追溯最终任务。"""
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


def state_seq_of():
    st, r = call("GET", "/api/me/interest")
    return int(r.get("state_version", 0)) if st == 200 else -1


UNAME = f"p46e2e{int(time.time()) % 1000000}"
EID = f"p46e2e{int(time.time())}"  # 每次运行唯一后缀，避免复跑撞事件主键
PWD = "e2etest123456"
BOOK_A = "99"      # bx_book_id（与 P4-5.1 测试隔离书一致）
BOOK_B = "138246"  # 非共线书

print("== P4-6 前后端联调 E2E ==")

# 1. 注册
st, r = call("POST", "/api/auth/register", {"username": UNAME, "password": PWD})
ok("01.register", st == 200 and r.get("registered"), r)

# 2. 登录（重新走独立登录，验证 cookie 会话建立）
st, r = call("POST", "/api/auth/logout")
st, r = call("POST", "/api/auth/login", {"username": UNAME, "password": PWD})
ok("02.login", st == 200 and r.get("logged_in"), r)

# 3. 图书列表
st, r = call("GET", "/api/books?size=5")
ok("03.book_list", st == 200 and len(r.get("items", [])) == 5, r.get("total"))

# 4. 搜索图书（search 事件提交）
st, r = call("GET", "/api/books?kw=Harry")
ok("04.book_search", st == 200 and r.get("total", 0) > 0, r.get("total"))
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_s{int(time.time())}",
    "user_id_type": "platform_user_id", "event_type": "search",
    "payload": {"query": "Harry"}})
ok("04b.search_event", st == 200 and r.get("accepted") is True, r.get("task_request_id"))

# 5. 图书详情
st, r = call("GET", "/api/books/0439785960")  # HP1 与语义目录映射书
bid = r.get("bx_book_id") if st == 200 else None
if not bid:
    st, r = call("GET", "/api/books/0195153448")
bid = bid or r.get("bx_book_id")
ok("05.book_detail", st == 200 and bid is not None, f"bx_book_id={bid}")

# 6. 浏览行为写入（view）
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_v1_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "view", "book_id": bid,
    "book_id_type": "bx_book_id"})
w1 = weights_of().get(bid)
ok("06.view_event", st == 200 and r.get("accepted") and w1 == 0.3,
   f"st={st} resp={json.dumps(r, default=str)[:150]} weight={w1}")

# 7. 收藏图书
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_f1_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "favorite",
    "book_id": bid, "book_id_type": "bx_book_id"})
v_f1, w_f1 = state_seq_of(), weights_of().get(bid)
ok("07.favorite", st == 200 and w_f1 == round(w1 + 1.5, 4), f"weight={w_f1}")

# 8. 重复收藏不重复累计（不同 event_id 也不重复）
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_f2_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "favorite",
    "book_id": bid, "book_id_type": "bx_book_id"})
w_f2, v_f2 = weights_of().get(bid), state_seq_of()
ok("08.favorite_idempotent", w_f2 == w_f1 and st == 200, f"weight={w_f2}（{w_f1} 不变）")

# 9. 取消收藏
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_uf1_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "unfavorite",
    "book_id": bid, "book_id_type": "bx_book_id"})
w_uf = weights_of().get(bid)
ok("09.unfavorite", st == 200 and w_uf == 0.3, f"weight={w_uf}（回到仅 view 贡献）")

# 10. 提交评分 9
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_r9_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "rating",
    "book_id": bid, "book_id_type": "bx_book_id", "payload": {"rating": 9}})
w_r9 = weights_of().get(bid)
ok("10.rating9", st == 200 and w_r9 == round(0.3 + 0.8, 4), f"weight={w_r9}")

# 11. 修改评分 9→2（撤销 +0.8，应用 -0.6）
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_r2_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "rating",
    "book_id": bid, "book_id_type": "bx_book_id", "payload": {"rating": 2}})
w_r2 = weights_of().get(bid)
ok("11.rating_modify_9to2", st == 200 and w_r2 == round(0.3 - 0.6, 4),
   f"weight={w_r2}（负向贡献生效）")

# 12. 推荐任务自动触发（评分修改已触发；用状态接口确认）
st, r = call("GET", f"/api/recommendation-tasks/rec_p46e2e_r2_{EID[-8:]}")
ok("12.task_created", st == 200 and r.get("task_status") in
   ("pending", "processing", "success", "merged"), r.get("task_status"))

# 13. Worker 自动处理（等待终态）
s, tr = wait_task(f"rec_p46e2e_r2_{EID[-8:]}")
ok("13.worker_processed", s == "success" and tr.get("batch_id"), s)

# 14. 查询最新推荐批次
st, r = call("GET", "/api/me/recommendations")
ok("14.latest_batch", st == 200 and len(r.get("items", [])) >= 10,
   f"model={r.get('model_id')} items={len(r.get('items', []))}")

# 15. 推荐理由正确展示（reason_code 与文本真实返回，热门回退如实标注）
items = r.get("items", [])
codes = {it.get("reason_code") for it in items}
has_reason_text = all(it.get("reason_text") for it in items)
fb = [it for it in items if it.get("is_fallback")]
ok("15.reason_display", len(codes) >= 1 and has_reason_text
   and (all(it["reason_code"] == "popular_fallback" for it in fb) if fb else True),
   f"codes={codes} fallback_n={len(fb)}")

# 16. 登出后受保护接口拒绝
st, r = call("POST", "/api/auth/logout")
st, r = call("POST", "/api/events", {"event_id": f"p46e2e_after_logout_{EID[-8:]}",
    "user_id_type": "platform_user_id", "event_type": "search"})
ok("16.logout_blocks", st == 401, st)

# 17. 未登录 + 伪造 user_id 参数（其他用户数据）→ 拒绝
op2 = urllib.request.build_opener()  # 全新无 cookie
st, r = call("GET", "/api/users/pu_ffffffff/interest?user_id_type=platform_user_id", opener=op2)
ok("17.cross_user_blocked", st == 401, st)

# 18. BX 用户身份不能被伪造（无内部令牌的 bx_user_id 事件 → 403）
st, r = call("POST", "/api/events", {"event_id": "p46e2e_bxforge",
    "user_id": "11676", "user_id_type": "bx_user_id", "event_type": "view",
    "book_id": bid, "book_id_type": "bx_book_id"}, opener=op2)
ok("18.bx_forge_blocked", st == 403, st)

n_pass = sum(RESULTS)
print(f"\n== {n_pass} passed / {len(RESULTS) - n_pass} failed ==")
raise SystemExit(0 if n_pass == len(RESULTS) else 1)
