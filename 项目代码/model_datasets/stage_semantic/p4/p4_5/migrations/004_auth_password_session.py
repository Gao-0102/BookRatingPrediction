# -*- coding: utf-8 -*-
"""P4-6 迁移：平台用户口令哈希列 + 服务端会话表（独立、幂等，不破坏已有数据）。

变更内容：
1. t_platform_user 增加 password_hash（PBKDF2 复合串，可空——存量行不动）与
   password_algo（算法标识，可空）；已有 5 行平台测试用户不设置口令（不受影响）。
2. 新表 t_platform_session：服务端会话（Cookie 令牌的 SHA-256 哈希为主键，
   明文令牌永不入库）。

幂等策略：列存在性经 information_schema 判断后再 ALTER；建表用
IF NOT EXISTS。重复执行零副作用。
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "p4_3"))
from p4_3_common import connect  # noqa: E402


def column_exists(cur, table, column):
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s",
        (table, column))
    return cur.fetchone()[0] > 0


def main():
    conn = connect()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS t_platform_session (
          session_id CHAR(64) NOT NULL COMMENT '会话令牌 SHA-256 哈希（明文令牌不入库）',
          platform_user_id VARCHAR(64) NOT NULL,
          created_at DATETIME(6) NOT NULL,
          expires_at DATETIME(6) NOT NULL,
          revoked_at DATETIME(6) NULL,
          last_seen_at DATETIME(6) NULL,
          PRIMARY KEY (session_id),
          KEY idx_ps_user (platform_user_id),
          CONSTRAINT chk_ps_expiry CHECK (expires_at > created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
          COLLATE=utf8mb4_0900_ai_ci
          COMMENT='P4-6 平台用户服务端会话（HttpOnly Cookie 令牌哈希）'
    """)
    print("t_platform_session ready")

    for col, ddl in [
        ("password_hash",
         "ALTER TABLE t_platform_user ADD COLUMN password_hash VARCHAR(255) "
         "NULL COMMENT 'PBKDF2-SHA256 复合串 algo$iter$salt$hash（可空=未设置口令）'"),
        ("password_algo",
         "ALTER TABLE t_platform_user ADD COLUMN password_algo VARCHAR(32) "
         "NULL COMMENT '口令哈希算法标识，如 pbkdf2_sha256'"),
    ]:
        if column_exists(cur, "t_platform_user", col):
            print(f"t_platform_user.{col} already exists, skip")
        else:
            cur.execute(ddl)
            print(f"t_platform_user.{col} added")

    conn.commit()

    # 验证：结构 + 存量数据不变（t_platform_user 行数）
    cur.execute("SELECT COUNT(*) FROM t_platform_user")
    n = cur.fetchone()[0]
    cur.execute("SHOW CREATE TABLE t_platform_session")
    print(cur.fetchone()[1][:400])
    print(f"t_platform_user rows (unchanged): {n}")
    conn.close()


if __name__ == "__main__":
    main()
