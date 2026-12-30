# -*- coding: utf-8 -*-
"""promote_admin.py — 管理员账号受控提升脚本（P4-Admin-1 运维工具）。

安全约束（设计文档 admin_role_permission_design.md §3.3，逐条落实）：
1. 只提升已存在用户：先精确等值查询；不存在则报错退出，不 INSERT、
   不自动创建账号。
2. 用户名精确匹配唯一：非模糊匹配；username 有唯一索引，命中异常时
   防御性拒绝执行。
3. 交互确认：无 --yes/-y 非交互参数；执行前打印目标账号信息并要求键入
   目标用户名原文确认（防误操作）。
4. 执行前显示目标账号与当前角色。
5. 记录提升操作与执行时间：写入 t_admin_audit_log（目标、旧 role、
   新 role、执行时间、执行者说明；不含任何密码字段）。
6. 不泄露密码：本脚本不接受也不需要密码参数（仅按 username 定位）；
   输出不含 password_hash；连接凭据经 bigdata-lab/.env 注入，不出现在
   命令行参数。
7. 重复提升幂等：目标已是 admin 时打印提示正常退出（exit 0），不重复
   写审计记录。
8. 无 HTTP 接口：仅限宿主机/容器运维执行；系统不提供任何触发提升的
   HTTP 端点。

用法（宿主机或容器内）：
    python promote_admin.py
    （按提示输入目标用户名，键入用户名原文确认）
"""
import json
import os
import sys
from datetime import datetime, timezone

import pymysql
import pymysql.cursors

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.normpath(os.path.join(HERE, "..", ".env"))
TABLE = "t_platform_user"  # 平台用户表（实际表名，勿改）


def load_env():
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def connect_db():
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "13316")),
        user=os.environ.get("MYSQL_USER", "student"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        ssl={"check_hostname": False},
        cursorclass=pymysql.cursors.DictCursor)


def promote(cur, username: str, executor_note: str) -> str:
    """核心提升逻辑（供测试复用）。返回结果：promoted / already_admin。

    调用方负责确认流程与 commit；本函数保证审计与角色更新同事务。
    """
    # 约束 1/2：精确匹配、仅已存在用户（username 唯一索引，防御性再查一次数）
    cur.execute(
        "SELECT platform_user_id, username, display_name, status, role "
        f"FROM {TABLE} WHERE username=%s", (username,))
    rows = cur.fetchall()
    if len(rows) == 0:
        raise LookupError(f"用户不存在：{username}（不创建新账号）")
    if len(rows) > 1:  # 理论不可达（唯一索引），防御性保护
        raise RuntimeError(f"用户名匹配到 {len(rows)} 个账号，拒绝执行")
    user = rows[0]

    # 约束 7：幂等
    if user["role"] == "admin":
        return "already_admin"

    # 约束 5：审计 + 更新同事务（不含任何密码字段）
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cur.execute(
        "INSERT INTO t_admin_audit_log "
        "(action, target_username, target_platform_user_id, old_role, "
        " new_role, detail_json, executor_note, created_at) "
        "VALUES ('promote_admin',%s,%s,%s,'admin',%s,%s,%s)",
        (user["username"], user["platform_user_id"], user["role"],
         json.dumps({"display_name": user["display_name"]},
                    ensure_ascii=False),
         executor_note, now))
    cur.execute(
        f"UPDATE {TABLE} SET role='admin', updated_at=%s "
        "WHERE platform_user_id=%s", (now, user["platform_user_id"]))
    return "promoted"


def show_account(cur, username: str):
    cur.execute(
        "SELECT platform_user_id, username, display_name, status, role "
        f"FROM {TABLE} WHERE username=%s", (username,))
    return cur.fetchone()


def main() -> int:
    load_env()
    username = input("目标用户名（精确匹配）: ").strip()
    if not username:
        print("错误：用户名不能为空")
        return 2

    conn = connect_db()
    try:
        cur = conn.cursor()
        # 约束 4：执行前显示目标账号信息与当前角色（不含任何密码字段）
        info = show_account(cur, username)
        if not info:
            print(f"错误：用户不存在：{username}（本脚本不创建账号）")
            return 1
        print("-" * 50)
        print(f"  username:     {info['username']}")
        print(f"  display_name: {info['display_name']}")
        print(f"  status:       {info['status']}")
        print(f"  当前 role:    {info['role']}")
        print("-" * 50)

        if info["role"] == "admin":
            print("该用户已是 admin，无需提升（幂等退出）。")
            return 0
        if info["status"] != "active":
            print("错误：目标账号不是 active 状态，拒绝提升。")
            return 1

        # 约束 3：键入用户名原文确认
        typed = input(f'确认将 "{username}" 提升为 admin？键入用户名原文确认: ').strip()
        if typed != username:
            print("确认失败（输入与用户名不一致），未做任何变更。")
            return 2

        note = os.environ.get("PROMOTE_EXECUTOR_NOTE", "host-shell 运维执行")
        result = promote(cur, username, executor_note=note)
        conn.commit()
        print(f"完成：{result}（审计已写入 t_admin_audit_log）")
        return 0
    except (LookupError, RuntimeError) as e:
        conn.rollback()
        print(f"错误：{e}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
