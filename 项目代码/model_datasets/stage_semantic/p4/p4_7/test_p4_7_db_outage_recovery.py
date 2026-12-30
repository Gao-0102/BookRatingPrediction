# -*- coding: utf-8 -*-
"""P4-7 补充验证：DB 短暂不可用恢复后 Worker 继续处理任务。"""
import json, time, urllib.request, urllib.error, http.cookiejar

BASE = "http://127.0.0.1:18000"
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with op.open(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, None

UN = f"p47dbout{int(time.time()) % 1000000}"
call("POST", "/api/auth/register", {"username": UN, "password": "dbout123456"})
call("POST", "/api/auth/login", {"username": UN, "password": "dbout123456"})
eid = f"p47dbout{int(time.time())}"
st, r = call("POST", "/api/events", {"event_id": eid,
    "user_id_type": "platform_user_id", "event_type": "view",
    "book_id": "138246", "book_id_type": "bx_book_id"})
tid = r.get("task_request_id")
print("event accepted:", st == 200, "task:", tid)
s = None
for i in range(30):
    st, r = call("GET", f"/api/recommendation-tasks/{tid}")
    s = r.get("task_status")
    if s in ("success", "failed"):
        break
    time.sleep(2)
print("after db outage, worker processed task:", s, "batch:", r.get("batch_id"))
assert s == "success", "worker did not process task after db recovery"
print("DB-RECOVERY-OK")
