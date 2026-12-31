# -*- coding: utf-8 -*-
"""用户端重构 阶段 B UI 测试编排：建临时用户/管理员 → 浏览器测试 → 清理隔离账号。

用法：py -3.11 run_stage_b_ui.py
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ADMIN_TESTS = os.path.normpath(os.path.join(HERE, "..", "..", "admin_dashboard", "tests"))
sys.path.insert(0, ADMIN_TESTS)
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "scripts")))
from test_p4_admin_2 import load_env, db, Client  # noqa: E402
from promote_admin import promote  # noqa: E402

WEB_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "..", "web"))
load_env()
conn = db()
cur = conn.cursor()

ts = int(time.time()) % 100000
uname = f"p4usb{ts}"
admin = f"p4adb{ts}"
reg = f"p4regb{ts}"
pw = "stagebuiuser123"
admin_pw = "stagebuiadmin123"

c = Client()
st, r = c.call("POST", "/api/auth/register", {"username": uname, "password": pw})
assert st == 200, f"register user failed: {st} {r}"
st, r = c.call("POST", "/api/auth/register", {"username": admin, "password": admin_pw})
assert st == 200, f"register admin failed: {st} {r}"
cur.execute("SELECT platform_user_id FROM t_platform_user WHERE username=%s", (admin,))
pid_admin = cur.fetchone()["platform_user_id"]
res = promote(cur, admin, executor_note="user_portal_stage_b_ui_test")
conn.commit()
print(f"[runner] user={uname} admin={admin} ({pid_admin}) promote={res} reg={reg}")

proc = subprocess.run(
    ["node", "test_user_portal_stage_b_ui.cjs", uname, pw, admin, admin_pw, reg],
    cwd=WEB_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
print(proc.stdout)
if proc.stderr.strip():
    print("[node stderr]", proc.stderr[-2000:])

# 清理：仅删除本次测试创建的 3 个账号及其会话/审计记录（未产生行为事件）
names = (uname, admin, reg)
cur.execute("SELECT platform_user_id FROM t_platform_user WHERE username IN (%s,%s,%s)", names)
pids = [row["platform_user_id"] for row in cur.fetchall()]
for pid in pids:
    cur.execute("DELETE FROM t_platform_session WHERE platform_user_id=%s", (pid,))
cur.execute("DELETE FROM t_admin_audit_log WHERE target_username IN (%s,%s,%s)", names)
cur.execute("DELETE FROM t_platform_user WHERE username IN (%s,%s,%s)", names)
conn.commit()

cur.execute("SELECT COUNT(*) c FROM t_platform_user WHERE username IN (%s,%s,%s)", names)
left_users = cur.fetchone()["c"]
cur.execute("SELECT COUNT(*) c FROM t_platform_user WHERE role='admin'")
admins_left = cur.fetchone()["c"]
cur.execute("SELECT COUNT(*) c FROM t_platform_session s JOIN t_platform_user u "
            "ON u.platform_user_id=s.platform_user_id WHERE u.username LIKE 'p4%%b%'")
sessions_left = cur.fetchone()["c"]
cur.close()
conn.close()
print(f"[runner] cleanup residual_users={left_users} admin_rows_left={admins_left} "
      f"p4_sessions_left={sessions_left}")
sys.exit(proc.returncode if proc.returncode else (1 if left_users else 0))
