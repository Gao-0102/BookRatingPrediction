# -*- coding: utf-8 -*-
"""P4-5 迁移 001：扩展 t_event_outbox 状态枚举（独立、幂等、向后兼容）。

背景：P4-2 建表时 t_event_outbox.status CHECK 为消息外发语义
（pending/sent/failed/dead）；P4-5 任务书要求任务状态支持
pending/processing/success/failed。本迁移把 'processing'、'success'
加入枚举，保留原四个值（向后兼容），不修改任何已有行。

幂等：先查 information_schema 当前约束定义，已包含目标值则跳过。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "p4_3"))

from p4_3_common import connect  # noqa: E402

TARGET_VALUES = {"pending", "processing", "sent", "success", "failed", "dead"}


def main():
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
        "WHERE CONSTRAINT_SCHEMA='practicum' "
        "AND CONSTRAINT_NAME='chk_outbox_status'")
    row = cur.fetchone()
    if row and all(v in row[0] for v in
                   ("pending", "processing", "success", "failed")):
        print("constraint already extended, skip")
        conn.close()
        return
    cur.execute("ALTER TABLE t_event_outbox DROP CHECK chk_outbox_status")
    cur.execute(
        "ALTER TABLE t_event_outbox ADD CONSTRAINT chk_outbox_status CHECK "
        "(`status` IN ('pending','processing','sent','success','failed','dead'))")
    conn.commit()
    cur.execute(
        "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
        "WHERE CONSTRAINT_SCHEMA='practicum' "
        "AND CONSTRAINT_NAME='chk_outbox_status'")
    print("new clause:", cur.fetchone()[0])
    # 已有行零变化
    cur.execute("SELECT status, COUNT(*) FROM t_event_outbox GROUP BY status")
    print("rows by status:", cur.fetchall())
    conn.close()


if __name__ == "__main__":
    main()
