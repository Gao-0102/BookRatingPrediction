# -*- coding: utf-8 -*-
"""P4-Admin-2 冒烟测试：临时管理员账号调全部 15 端点，确认可用后清理。"""
import json
import os
import sys
import time
import http.cookiejar
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "scripts")))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))

from test_p4_admin_1 import Client, load_env, db  # noqa: E402
from promote_admin import promote  # noqa: E402

ENDPOINTS = [
    "/api/admin/overview",
    "/api/admin/data/pipeline",
    "/api/admin/data/rating-distribution",
    "/api/admin/behavior/type-distribution",
    "/api/admin/behavior/daily-trend",
    "/api/admin/interest-overview",
    "/api/admin/models/eval-summary",
    "/api/admin/models/dynamic-eval",
    "/api/admin/models/registry",
    "/api/admin/rec/coverage",
    "/api/admin/rec/source-composition",
    "/api/admin/system/task-status",
    "/api/admin/system/task-latency",
    "/api/admin/system/worker-throughput",
    "/api/admin/system/task-failures",
]


def main():
    load_env()
    conn = db()
    cur = conn.cursor()
    stamp = str(int(time.time()))[-6:]
    un = f"p4adm2smoke{stamp}"
    a = Client()
    st, r = a.call("POST", "/api/auth/register",
                   {"username": un, "password": "admintest123"})
    print("register:", st)
    result = promote(cur, un, executor_note="p4_admin_2_smoke")
    conn.commit()
    print("promote:", result)
    for ep in ENDPOINTS:
        t0 = time.time()
        st, body = a.call("GET", ep)
        dt = (time.time() - t0) * 1000
        if st == 200:
            keys = ",".join(list(body.keys())[:6])
            print(f"200 {dt:7.0f}ms {ep}  keys=[{keys}]")
        else:
            print(f"{st} {dt:7.0f}ms {ep}  {json.dumps(body, ensure_ascii=False)[:160]}")
    # 清理
    cur.execute("SELECT platform_user_id FROM t_platform_user WHERE username=%s", (un,))
    row = cur.fetchone()
    if row:
        pid = row["platform_user_id"]
        cur.execute("SELECT batch_id FROM t_rec_batch WHERE user_id=%s", (pid,))
        bids = [r["batch_id"] for r in cur.fetchall()]
        for b in bids:
            cur.execute("DELETE FROM t_rec_reason WHERE batch_id=%s", (b,))
            cur.execute("DELETE FROM t_rec_item WHERE batch_id=%s", (b,))
            cur.execute("DELETE FROM t_rec_batch WHERE batch_id=%s", (b,))
        cur.execute("DELETE FROM t_platform_session WHERE platform_user_id=%s", (pid,))
        cur.execute("DELETE FROM t_admin_audit_log WHERE target_username=%s", (un,))
        cur.execute("DELETE FROM t_platform_user WHERE platform_user_id=%s", (pid,))
    conn.commit()
    print("cleanup done")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
