# -*- coding: utf-8 -*-
"""P4-Admin-3 UI 测试编排：建临时管理员 → 运行浏览器测试 → 清理全部隔离账号。

用法：py -3.11 run_p4_admin_3_ui.py
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "scripts")))
from test_p4_admin_2 import load_env, db, Client  # noqa: E402
from promote_admin import promote  # noqa: E402

WEB_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "..", "web"))
load_env()
conn = db()
cur = conn.cursor()

un = f"p4adm3ui{int(time.time()) % 100000}"
pw = "admin3ui12345"
c = Client()
st, r = c.call("POST", "/api/auth/register", {"username": un, "password": pw})
assert st == 200, f"register failed: {st} {r}"
cur.execute("SELECT platform_user_id FROM t_platform_user WHERE username=%s", (un,))
pid = cur.fetchone()["platform_user_id"]
res = promote(cur, un, executor_note="p4_admin_3_ui_test")
conn.commit()
print(f"[runner] created admin {un} ({pid}) promote={res}")

proc = subprocess.run(
    ["node", "test_p4_admin_3_ui.cjs", un, pw],
    cwd=WEB_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
print(proc.stdout)
if proc.stderr.strip():
    print("[node stderr]", proc.stderr[-2000:])

# ---------- 清理隔离账号（临时管理员 + 浏览器测试里注册的普通访客） ----------
cleanup_users = [un]
visitor_file = os.path.join(WEB_DIR, "p4_admin_3_ui_visitor.json")
if os.path.isfile(visitor_file):
    try:
        cleanup_users.append(json.load(open(visitor_file, encoding="utf-8"))["username"])
    except Exception:
        pass
for u in cleanup_users:
    cur.execute("SELECT platform_user_id FROM t_platform_user WHERE username=%s", (u,))
    row = cur.fetchone()
    if not row:
        continue
    p = row["platform_user_id"]
    cur.execute("DELETE FROM t_platform_session WHERE platform_user_id=%s", (p,))
    cur.execute("DELETE FROM t_admin_audit_log WHERE target_username=%s", (u,))
    cur.execute("DELETE FROM t_platform_user WHERE platform_user_id=%s", (p,))
conn.commit()

# 残留核验
left = []
for u in cleanup_users:
    cur.execute("SELECT COUNT(*) c FROM t_platform_user WHERE username=%s", (u,))
    if cur.fetchone()["c"]:
        left.append(u)
cur.execute("SELECT COUNT(*) c FROM t_platform_user WHERE role='admin'")
admins_left = cur.fetchone()["c"]
cur.close()
conn.close()
if os.path.isfile(visitor_file):
    os.remove(visitor_file)
print(f"[runner] cleanup users={len(cleanup_users)} residual={left} admin_rows_left={admins_left}")
sys.exit(proc.returncode if proc.returncode else (1 if left or admins_left else 0))
