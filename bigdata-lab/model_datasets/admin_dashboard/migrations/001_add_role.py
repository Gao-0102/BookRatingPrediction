# -*- coding: utf-8 -*-
"""P4-Admin-1 迁移：平台用户角色列 + 管理员操作审计表（独立、幂等，不破坏已有数据）。

变更内容：
1. t_platform_user 增加 role VARCHAR(16) NOT NULL DEFAULT 'user'：
   - 已有用户全部自动落默认值 'user'（保持普通用户身份，不自动提升任何人）；
   - 角色只能由受控运维脚本 promote_admin.py 修改，任何 API 不提供修改入口。
2. 新表 t_admin_audit_log：管理员提升等受控运维操作的审计记录（与
   t_model_registry_event 模式一致），记录目标用户、旧/新角色、执行时间、
   执行者说明，不含任何密码字段。

幂等策略：列存在性经 information_schema 判断后再 ALTER；建表用
IF NOT EXISTS。重复执行零副作用。

连接方式：自包含读取 bigdata-lab/.env（不经 compose 也能在宿主机执行），
凭据不落入代码或命令行参数。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".env"))


def load_env():
    if not os.path.exists(ENV_PATH):
        print(f"WARN: .env not found at {ENV_PATH}, rely on process env")
        return
    with open(ENV_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def column_exists(cur, table, column):
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s",
        (table, column))
    return cur.fetchone()[0] > 0


def main():
    load_env()
    import pymysql

    conn = pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "13316")),
        user=os.environ.get("MYSQL_USER", "student"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        ssl={"check_hostname": False})
    try:
        cur = conn.cursor()

        # 1. role 列（幂等）
        if column_exists(cur, "t_platform_user", "role"):
            print("t_platform_user.role already exists, skip")
        else:
            cur.execute(
                "ALTER TABLE t_platform_user "
                "ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'user' "
                "COMMENT '平台角色：user=普通用户 admin=管理员（仅受控运维可改）'")
            print("t_platform_user.role added")

        # 2. 存量行兜底：迁移前若有人工插入过 NULL/异常值，归一到 user（幂等）
        cur.execute(
            "UPDATE t_platform_user SET role='user' WHERE role NOT IN ('user','admin')")
        if cur.rowcount:
            print(f"normalized {cur.rowcount} legacy rows to role='user'")
        conn.commit()

        # 3. 审计表（幂等）
        cur.execute("""
            CREATE TABLE IF NOT EXISTS t_admin_audit_log (
              audit_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
              action VARCHAR(32) NOT NULL COMMENT '操作类型：promote_admin / demote_admin 等',
              target_username VARCHAR(64) NOT NULL,
              target_platform_user_id VARCHAR(64) NOT NULL,
              old_role VARCHAR(16) NULL,
              new_role VARCHAR(16) NULL,
              detail_json JSON NULL COMMENT '补充说明（不含任何密码字段）',
              executor_note VARCHAR(128) NULL COMMENT '执行者说明（脚本运行身份）',
              created_at DATETIME(6) NOT NULL,
              PRIMARY KEY (audit_id),
              KEY idx_aal_target (target_username),
              KEY idx_aal_created (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
              COLLATE=utf8mb4_0900_ai_ci
              COMMENT='P4-Admin 管理员受控运维操作审计'
        """)
        print("t_admin_audit_log ready")
        conn.commit()

        # 验证
        cur.execute("SELECT role, COUNT(*) FROM t_platform_user GROUP BY role")
        print("role distribution:", cur.fetchall())
        cur.execute(
            "SELECT COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT FROM "
            "information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
            "AND TABLE_NAME='t_platform_user' AND COLUMN_NAME='role'")
        print("role column:", cur.fetchone())
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
