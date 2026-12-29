# -*- coding: utf-8 -*-
"""P4-5.1 迁移 002：t_event_outbox 状态枚举加入 'merged'（独立、幂等、向后兼容）。

背景（P4-5.1 修复三）：旧任务被合并后标记 'success' 语义不准确。
本迁移把 'merged' 加入 chk_outbox_status 枚举，保留全部原有值，
不修改任何已有行（历史 merged_into 的 success 行保持原样，不做破坏性改写）。

幂等：先查 information_schema 当前约束定义，已包含 'merged' 则跳过。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "p4_3"))

from p4_3_common import connect  # noqa: E402

NEW_VALUES = ("pending", "processing", "sent", "success", "failed",
              "dead", "merged")


def main():
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
        "WHERE CONSTRAINT_SCHEMA='practicum' "
        "AND CONSTRAINT_NAME='chk_outbox_status'")
    row = cur.fetchone()
    if row and "merged" in row[0]:
        print("constraint already contains 'merged', skip")
        conn.close()
        return
    # 迁移前快照（已有行零变化证明）
    cur.execute("SELECT status, COUNT(*) FROM t_event_outbox GROUP BY status")
    before = cur.fetchall()
    cur.execute("ALTER TABLE t_event_outbox DROP CHECK chk_outbox_status")
    vals = ",".join(f"'{v}'" for v in NEW_VALUES)
    cur.execute(
        f"ALTER TABLE t_event_outbox ADD CONSTRAINT chk_outbox_status CHECK "
        f"(`status` IN ({vals}))")
    conn.commit()
    cur.execute(
        "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
        "WHERE CONSTRAINT_SCHEMA='practicum' "
        "AND CONSTRAINT_NAME='chk_outbox_status'")
    print("new clause:", cur.fetchone()[0])
    cur.execute("SELECT status, COUNT(*) FROM t_event_outbox GROUP BY status")
    after = cur.fetchall()
    print("rows by status before:", before)
    print("rows by status after :", after)
    assert sorted(before) == sorted(after), "已有行发生变化，迁移异常"
    conn.close()


if __name__ == "__main__":
    main()
