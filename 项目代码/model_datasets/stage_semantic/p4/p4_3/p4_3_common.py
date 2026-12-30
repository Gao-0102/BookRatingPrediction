# -*- coding: utf-8 -*-
"""P4-3 公共工具：数据库连接、分块写入、批次状态管理、幂等保护。

只写 P4-2 新建的三张推荐表（t_rec_batch/t_rec_item/t_rec_reason）；
不触碰旧 12 张表、不触碰 P1/P2/P3 历史文件（只读）。
"""
import hashlib
import json
import os
from datetime import datetime, timezone

import pymysql

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
ENV_PATH = os.path.join(REPO, "bigdata-lab", ".env")

CHUNK_SIZE = 5000  # 每事务行数（P4-0 设计建议 5k–10k）


def load_env():
    env = {}
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def connect():
    env = load_env()
    # P4-6 Worker 服务化：容器内经 MYSQL_HOST 环境变量连服务名 mysql；
    # 宿主机未设置该变量时保持原行为（127.0.0.1:13316），完全向后兼容。
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        # 容器内经 MYSQL_PORT 环境变量取服务端口（3306）；宿主机缺省 13316 不变
        port=int(os.environ.get("MYSQL_PORT", env.get("MYSQL_PORT", "13316"))),
        user="student", password=env["MYSQL_PASSWORD"],
        database="practicum", charset="utf8mb4", autocommit=False,
    )


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_config(name):
    with open(os.path.join(HERE, "configs", name), "r", encoding="utf-8") as f:
        return json.load(f)


def atomic_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


class BatchWriter:
    """批次写入器：generating 状态起步 → 分块事务写明细 → ready 收尾；失败置 failed。"""

    ITEM_SQL = """
        INSERT INTO t_rec_item
        (batch_id, user_id, user_id_type, rank_no, book_id, book_id_type,
         score, score_type, source_model_id, source_model_version,
         candidate_source, recommendation_type, is_fallback, fallback_reason,
         reason_available, source_rank, created_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """
    REASON_SQL = """
        INSERT INTO t_rec_reason
        (rec_id, batch_id, user_id, user_id_type, rank_no, reason_code,
         reason_text, reason_source, evidence_json, created_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """

    def __init__(self, conn, batch_meta):
        self.conn = conn
        self.cur = conn.cursor()
        self.meta = batch_meta
        self.now = utcnow()
        self.item_buf = []
        self.n_items = 0
        self.n_reasons = 0
        # 幂等保护：同 request_id 已存在则拒绝
        self.cur.execute(
            "SELECT batch_id, recommendation_status FROM t_rec_batch WHERE request_id=%s",
            (batch_meta["request_id"],),
        )
        row = self.cur.fetchone()
        if row is not None:
            raise RuntimeError(
                f"幂等拦截：request_id={batch_meta['request_id']} 已存在 "
                f"batch_id={row[0]} status={row[1]}；不得重复写入，如需重新生成请更换 request_id"
            )
        self.cur.execute(
            """
            INSERT INTO t_rec_batch
            (batch_id, request_id, target_scope, user_id, user_id_type, model_id,
             model_version, candidate_source, recommendation_type,
             recommendation_status, source_data_version, generation_config_json,
             model_snapshot_json, top_k, created_by, created_at, updated_at)
            VALUES (%s,%s,%s,NULL,%s,%s,%s,%s,%s,'generating',%s,%s,%s,%s,'p4_3_worker',%s,%s)
            """,
            (
                batch_meta["batch_id"], batch_meta["request_id"],
                batch_meta["target_scope"], batch_meta["user_id_type"],
                batch_meta["model_id"], batch_meta["model_version"],
                batch_meta["candidate_source"], batch_meta["recommendation_type"],
                batch_meta["source_data_version"],
                json.dumps(batch_meta["generation_config"], ensure_ascii=False),
                json.dumps(batch_meta.get("model_snapshot"), ensure_ascii=False),
                batch_meta["top_k"], self.now, self.now,
            ),
        )
        self.conn.commit()

    def add_item(self, item_row, reason_code, reason_text, reason_source, evidence_json):
        """item_row = (user_id, user_id_type, rank_no, book_id, book_id_type,
                       score, score_type, source_model_id, source_model_version,
                       candidate_source, recommendation_type, is_fallback,
                       fallback_reason, reason_available, source_rank)"""
        self.item_buf.append((item_row, reason_code, reason_text, reason_source, evidence_json))
        if len(self.item_buf) >= CHUNK_SIZE:
            self.flush()

    def flush(self):
        if not self.item_buf:
            return
        item_rows = []
        for (r, code, text, src, ev) in self.item_buf:
            item_rows.append(
                (self.meta["batch_id"],) + r + (self.now,))
        self.cur.executemany(self.ITEM_SQL, item_rows)
        # 用唯一键 (batch_id, user_id, rank_no) 反查 rec_id（executemany 的
        # lastrowid 不保证指向首行，禁止用于推导）
        pairs = [(r[0], r[2]) for (r, _c, _t, _s, _e) in self.item_buf]
        ph = ",".join(["(%s,%s)"] * len(pairs))
        params = [self.meta["batch_id"]]
        for u, rk in pairs:
            params.extend([u, rk])
        self.cur.execute(
            "SELECT rec_id, user_id, rank_no FROM t_rec_item "
            f"WHERE batch_id=%s AND (user_id, rank_no) IN ({ph})", params)
        id_map = {}
        for rid, u, rk in self.cur.fetchall():
            id_map[(u, rk)] = rid
        reason_rows = []
        for (r, code, text, src, ev) in self.item_buf:
            rid = id_map.get((r[0], r[2]))
            if rid is None:
                raise RuntimeError(f"未能反查 rec_id: user={r[0]} rank={r[2]}")
            reason_rows.append((rid, self.meta["batch_id"], r[0], r[1], r[2],
                                code, text, src, ev, self.now))
        self.cur.executemany(self.REASON_SQL, reason_rows)
        self.n_items += len(item_rows)
        self.n_reasons += len(reason_rows)
        self.conn.commit()
        self.item_buf = []

    def finish(self, extra_snapshot=None):
        self.flush()
        self.cur.execute(
            """
            SELECT COUNT(*) FROM t_rec_item WHERE batch_id=%s
            """,
            (self.meta["batch_id"],),
        )
        db_count = self.cur.fetchone()[0]
        if db_count != self.n_items:
            raise RuntimeError(f"写入数不一致：DB={db_count} generated={self.n_items}")
        snap = dict(self.meta.get("model_snapshot") or {})
        if extra_snapshot:
            snap.update(extra_snapshot)
        self.cur.execute(
            """
            UPDATE t_rec_batch SET recommendation_status='ready',
              generated_at=%s, item_count=%s, user_count=%s,
              model_snapshot_json=%s, updated_at=%s
            WHERE batch_id=%s
            """,
            (
                self.now, self.n_items, self.meta.get("user_count"),
                json.dumps(snap, ensure_ascii=False), utcnow(),
                self.meta["batch_id"],
            ),
        )
        self.conn.commit()
        return {"batch_id": self.meta["batch_id"], "item_count": self.n_items,
                "db_count": db_count}

    def fail(self, err_code, err_msg):
        try:
            # 先回滚未提交的半提交明细，避免失败批次携带孤儿明细
            self.conn.rollback()
            self.cur.execute(
                """
                UPDATE t_rec_batch SET recommendation_status='failed',
                  error_code=%s, error_message=%s, updated_at=%s
                WHERE batch_id=%s
                """,
                (err_code, str(err_msg)[:512], utcnow(), self.meta["batch_id"]),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
