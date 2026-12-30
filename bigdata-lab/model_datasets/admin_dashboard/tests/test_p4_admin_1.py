# -*- coding: utf-8 -*-
"""P4-Admin-1 权限与基础框架测试（API 层，隔离测试账号，不污染真实数据）。

覆盖任务书 §8 的 1/2/3/4/5/6/10 项及 §5 提升脚本约束；
第 7/8/9 项（普通用户端功能/Worker/回归）由既有 E2E 套件覆盖，
本文件最后做普通用户端快速回归。
"""
import json
import os
import sys
import time
import http.cookiejar
import urllib.request
import urllib.error
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".env"))

PASS_CNT = 0
FAILS = []


def ok(name, cond, detail=""):
    global PASS_CNT
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if cond:
        PASS_CNT += 1
    else:
        FAILS.append(f"{name}: {detail}")


def load_env():
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def db():
    import pymysql
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "13316")),
        user=os.environ.get("MYSQL_USER", "student"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        ssl={"check_hostname": False},
        cursorclass=pymysql.cursors.DictCursor)


BASE = "http://127.0.0.1:18000"


class Client:
    """独立 Cookie 会话的测试客户端。"""

    def __init__(self):
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with self.op.open(req, timeout=60) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode())
            except Exception:
                return e.code, None


def main():
    load_env()
    conn = db()
    cur = conn.cursor()
    stamp = str(int(time.time()))[-6:]
    UN = f"p4adm{stamp}"          # 隔离测试账号（非真实用户）
    UN2 = f"p4adm2{stamp}"

    # 导入受控提升脚本的核心函数（不执行交互 main）
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "scripts")))
    from promote_admin import promote  # noqa: E402

    anon = Client()               # 未登录客户端
    u = Client()                  # 普通用户客户端
    a = Client()                  # 被提升后的客户端

    # ---- 1. 注册后 role=user（任务书 §8.1）----
    st, r = u.call("POST", "/api/auth/register",
                   {"username": UN, "password": "admintest123"})
    ok("1.register_ok", st == 200, f"st={st} r={r}")
    st, me = u.call("GET", "/api/auth/me")
    ok("1.role_is_user", st == 200 and me.get("role") == "user",
       f"role={me.get('role') if me else None}")
    uid = me.get("platform_user_id")

    # ---- 2. 注册请求体携带 role 不得提升（§8.2 / §3.4）----
    # 注意：register 即登录会切换会话，必须用独立客户端，避免覆盖 u 的 UN 会话
    u2 = Client()
    st, r = u2.call("POST", "/api/auth/register",
                    {"username": UN2, "password": "admintest123",
                     "role": "admin"})
    ok("2.register_with_role_accepted", st == 200, f"st={st}")
    st, me2 = u2.call("GET", "/api/auth/me")
    ok("2.self_claimed_role_ignored",
       me2 and me2.get("username") == UN2 and me2.get("role") == "user",
       f"me={me2}")
    cur.execute("SELECT role, username FROM t_platform_user WHERE username=%s",
                (UN2,))
    row2 = cur.fetchone()
    ok("2.register_role_param_ignored", row2 and row2["role"] == "user",
       f"role={row2['role'] if row2 else None}")
    conn.commit()

    # ---- 3. 未登录访问管理员接口 → 401（§8.4）----
    st, r = anon.call("GET", "/api/admin/bootstrap")
    ok("3.anon_admin_401", st == 401, f"st={st}")

    # ---- 4. 普通用户访问管理员接口 → 403（§8.3）----
    st, r = u.call("GET", "/api/admin/bootstrap")
    ok("4.user_admin_403", st == 403, f"st={st}")

    # ---- 5. 受控提升（隔离账号，经 promote 核心函数；§5/§8.5）----
    result = promote(cur, UN, executor_note="p4_admin_1_test")
    conn.commit()
    ok("5.promote_result", result == "promoted", result)
    st, me = u.call("GET", "/api/auth/me")
    ok("5.me_role_admin_realtime", st == 200 and me.get("role") == "admin",
       f"role={me.get('role') if me else None}")
    st, r = u.call("GET", "/api/admin/bootstrap")
    ok("5.admin_endpoint_200", st == 200 and r.get("module") == "admin",
       f"st={st} r={r}")

    # ---- 6. 重复提升幂等（脚本约束 7）----
    cur.execute("SELECT COUNT(*) c FROM t_admin_audit_log "
                "WHERE target_username=%s AND action='promote_admin'", (UN,))
    audit_before = cur.fetchone()["c"]
    conn.commit()
    result = promote(cur, UN, executor_note="p4_admin_1_test_repeat")
    conn.commit()
    cur.execute("SELECT COUNT(*) c FROM t_admin_audit_log "
                "WHERE target_username=%s AND action='promote_admin'", (UN,))
    audit_after = cur.fetchone()["c"]
    conn.commit()
    ok("6.promote_idempotent",
       result == "already_admin" and audit_after == audit_before,
       f"result={result} audit {audit_before}->{audit_after}")

    # ---- 7. 提升不存在用户被拒绝（脚本约束 1）----
    try:
        promote(cur, f"p4adm_nonexist_{stamp}", executor_note="test")
        conn.rollback()
        ok("7.nonexist_rejected", False, "no exception raised")
    except LookupError:
        conn.rollback()
        ok("7.nonexist_rejected", True)

    # ---- 8. 降级后下一次请求立即 403（任务书 §8.6 / §4.2 实时授权）----
    cur.execute("UPDATE t_platform_user SET role='user', updated_at=%s "
                "WHERE platform_user_id=%s",
                (datetime.now(timezone.utc).replace(tzinfo=None), uid))
    conn.commit()
    st, me = u.call("GET", "/api/auth/me")
    ok("8.me_role_user_after_demote", me and me.get("role") == "user",
       f"role={me.get('role') if me else None}")
    st, r = u.call("GET", "/api/admin/bootstrap")
    ok("8.admin_403_immediately", st == 403, f"st={st}")

    # ---- 9. 审计记录完整且不含密码（脚本约束 5/6）----
    cur.execute("SELECT action, target_username, old_role, new_role, "
                "detail_json, executor_note, created_at "
                "FROM t_admin_audit_log WHERE target_username=%s "
                "ORDER BY audit_id", (UN,))
    rows = cur.fetchall()
    conn.commit()
    blob = json.dumps(rows, default=str).lower()
    ok("9.audit_recorded", len(rows) == 1 and rows[0]["new_role"] == "admin",
       f"rows={len(rows)}")
    ok("9.audit_no_password",
       "password" not in blob and "pbkdf2" not in blob)

    # ---- 10. 普通用户端功能快速回归（§8.7 简版；完整回归由 E2E 套件负责）----
    st, books = u.call("GET", "/api/books?kw=Harry&size=2")
    ok("10.books_search_ok", st == 200 and books.get("total", 0) > 0,
       f"st={st}")
    st, me3 = u.call("GET", "/api/auth/me")   # 会话仍有效
    ok("10.session_valid", st == 200 and me3.get("authenticated"), f"st={st}")

    # ---- 清理（隔离测试账号 + 审计，按 FK 顺序）----
    cur.execute("SELECT platform_user_id FROM t_platform_user "
                "WHERE username IN (%s,%s)", (UN, UN2))
    ids = [r["platform_user_id"] for r in cur.fetchall()]
    ph = ",".join(["%s"] * len(ids))
    cur.execute(f"SELECT batch_id FROM t_rec_batch WHERE user_id IN ({ph})", ids)
    bids = [r["batch_id"] for r in cur.fetchall()]
    if bids:
        phb = ",".join(["%s"] * len(bids))
        cur.execute(f"DELETE FROM t_rec_reason WHERE batch_id IN ({phb})", bids)
        cur.execute(f"DELETE FROM t_rec_item WHERE batch_id IN ({phb})", bids)
        cur.execute(f"DELETE FROM t_rec_batch WHERE batch_id IN ({phb})", bids)
    cur.execute(f"DELETE FROM t_event_outbox WHERE event_id LIKE 'p4adm%'")
    cur.execute(f"DELETE FROM t_user_interest WHERE user_id IN ({ph})", ids)
    cur.execute(f"DELETE FROM t_user_book_state WHERE user_id IN ({ph})", ids)
    cur.execute(f"DELETE FROM t_behavior_event WHERE user_id IN ({ph})", ids)
    cur.execute(f"DELETE FROM t_platform_session WHERE platform_user_id IN ({ph})", ids)
    cur.execute(f"DELETE FROM t_admin_audit_log WHERE target_username IN (%s,%s)",
                (UN, UN2))
    cur.execute(f"DELETE FROM t_platform_user WHERE platform_user_id IN ({ph})", ids)
    conn.commit()
    print("cleanup:", len(ids), "test users removed")

    print(f"\n=== {PASS_CNT} passed / {len(FAILS)} failed ===")
    for f in FAILS:
        print("FAIL:", f)
    conn.close()
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
