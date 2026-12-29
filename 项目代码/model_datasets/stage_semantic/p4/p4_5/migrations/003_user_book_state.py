# -*- coding: utf-8 -*-
"""P4-5.1 迁移 003：新增状态型兴趣状态表 t_user_book_state（独立、幂等）。

背景（P4-5.1 修复一/二）：收藏、评分是"状态"而非"增量"——同一本书的
当前有效状态只应贡献一次兴趣权重。原实现仅靠 t_user_interest.top_interest_json
的增量累加，不同 event_id 即重复累计，且无法可靠维护"当前有效状态"。

本表按 (user_id_type, user_id, book_id) 记录当前有效状态：
- favorite_active：当前有效收藏；
- current_rating：当前有效评分（NULL=从未评分）；
- last_state_event_id / last_state_event_time / state_seq：
  最近一次实际生效的状态事件（服务端接收顺序为权威顺序；
  event_time 仅用于迟到旧事件的 staleness 判断，不作为真值来源）。

表为全新新增，不触碰任何已有表与行；重复执行幂等（IF NOT EXISTS）。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "p4_3"))

from p4_3_common import connect  # noqa: E402

DDL = """
CREATE TABLE IF NOT EXISTS t_user_book_state (
  state_row_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id VARCHAR(64) NOT NULL,
  user_id_type VARCHAR(32) NOT NULL,
  book_id VARCHAR(64) NOT NULL,
  favorite_active TINYINT(1) NOT NULL DEFAULT 0
    COMMENT '当前有效收藏状态',
  current_rating SMALLINT DEFAULT NULL
    COMMENT '当前有效评分（1-10；NULL=从未评分）',
  last_state_event_id VARCHAR(64) DEFAULT NULL
    COMMENT '最近一次实际生效的状态事件',
  last_state_event_time DATETIME(6) DEFAULT NULL
    COMMENT '最近一次实际生效的状态事件时间（staleness 判断用）',
  state_seq BIGINT UNSIGNED NOT NULL DEFAULT 0
    COMMENT '服务端接收顺序序号（权威顺序）',
  updated_at DATETIME(6) NOT NULL,
  created_at DATETIME(6) NOT NULL,
  PRIMARY KEY (state_row_id),
  UNIQUE KEY uk_user_book_state (user_id_type, user_id, book_id),
  KEY idx_user_book_state_user (user_id_type, user_id, favorite_active),
  KEY idx_user_book_state_book (book_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4-5.1 状态型兴趣状态表（收藏/评分当前有效状态）'
"""


def main():
    conn = connect()
    cur = conn.cursor()
    cur.execute("SHOW TABLES LIKE 't_user_book_state'")
    existed = cur.fetchone() is not None
    cur.execute(DDL)
    conn.commit()
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA='practicum' AND TABLE_NAME='t_user_book_state'")
    print("table exists:", cur.fetchone()[0] == 1)
    cur.execute("SELECT COUNT(*) FROM t_user_book_state")
    print("rows:", cur.fetchone()[0], "(pre-existing)" if existed else "(new table)")
    # 幂等验证：重复执行一次
    cur.execute(DDL)
    conn.commit()
    print("re-run idempotent: OK")
    conn.close()


if __name__ == "__main__":
    main()
