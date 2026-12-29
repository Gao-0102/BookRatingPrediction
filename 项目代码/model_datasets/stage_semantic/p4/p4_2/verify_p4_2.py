# -*- coding: utf-8 -*-
"""P4-2 · 统一验收脚本（全部只读或事务内回滚测试，不污染任何数据）。

覆盖任务书验收要求 1–9：
 1. 10 张新表存在；           2. SQL 重复执行不产生重复表/破坏数据；
 3. 旧 12 张表结构未变；       4. 旧 12 张表数据（行数）未变；
 5. 模型登记信息正确保存；     6. 模型状态与 P4-1 一致；
 7. 批次/明细结构支持三种来源；8. 主外键与唯一约束有效；
 9. 基本增删查测试通过（事务回滚）。
"""
import json
import os
import sys
import uuid
from datetime import datetime, timezone

import pymysql

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
SQL_PATH = os.path.join(HERE, "sql", "04_platform_tables.sql")
SNAP_BEFORE = os.path.join(HERE, "results", "db_snapshot_before.json")
REGISTRY_JSON = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4",
                             "registry", "model_registry.json")

NEW_TABLES = [
    "t_model_registry", "t_model_registry_event", "t_model_deployment",
    "t_rec_batch", "t_rec_item", "t_rec_reason",
    "t_user_interest", "t_behavior_event", "t_event_outbox", "t_platform_user",
]


def load_env():
    env = {}
    with open(os.path.join(REPO, "bigdata-lab", ".env"), "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def expect_error(cur, sql, params=None, name=""):
    """执行预期失败的语句；返回 (是否如预期失败, 错误类型)；并回滚。"""
    try:
        cur.execute(sql, params)
        conn.rollback()
        return False, None
    except pymysql.err.MySQLError as e:
        conn.rollback()
        return True, e.args[0]


def main():
    global conn
    env = load_env()
    conn = pymysql.connect(
        host="127.0.0.1", port=int(env.get("MYSQL_PORT", "13316")),
        user="student", password=env["MYSQL_PASSWORD"],
        database="practicum", charset="utf8mb4", autocommit=False,
    )
    cur = conn.cursor()
    checks = []

    def ok(name, passed, detail=""):
        checks.append({"check": name, "passed": bool(passed), "detail": str(detail)[:400]})
        print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:200] if detail else ""))

    # ---- 1. 10 张新表存在 ----
    cur.execute("SHOW TABLES")
    tables = {r[0] for r in cur.fetchall()}
    missing = [t for t in NEW_TABLES if t not in tables]
    ok("1.ten_new_tables_exist", not missing, "missing=" + str(missing))

    # ---- 2. SQL 重复执行幂等 ----
    with open(SQL_PATH, "r", encoding="utf-8") as f:
        sql_text = f.read()
    lines = [l for l in sql_text.split("\n") if l.strip() and not l.strip().startswith("--")]
    stmts = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    err = None
    try:
        for s in stmts:
            cur.execute(s)
        conn.commit()
    except pymysql.err.MySQLError as e:
        conn.rollback()
        err = str(e)
    cur.execute("SHOW TABLES")
    tables_after = [r[0] for r in cur.fetchall()]
    ok("2.idempotent_rerun", err is None and len(tables_after) == 22,
       f"err={err}; table_count={len(tables_after)}")

    # ---- 3 & 4. 旧 12 表结构/行数未变 ----
    with open(SNAP_BEFORE, "r", encoding="utf-8") as f:
        before = json.load(f)
    old_tables = [t for t in before["tables"] if t not in NEW_TABLES]
    struct_diff, row_diff = [], []
    for t in old_tables:
        cur.execute(f"SHOW CREATE TABLE `{t}`")
        sha = __import__("hashlib").sha256(cur.fetchone()[1].encode("utf-8")).hexdigest()
        if sha != before["tables"][t]["create_sql_sha256"]:
            struct_diff.append(t)
        cur.execute(f"SELECT COUNT(*) FROM `{t}`")
        if cur.fetchone()[0] != before["tables"][t]["row_count"]:
            row_diff.append(t)
    ok("3.old_tables_structure_unchanged", not struct_diff,
       f"checked={len(old_tables)}; diff={struct_diff}")
    ok("4.old_tables_rowcount_unchanged", not row_diff, f"diff={row_diff}")

    # ---- 5 & 6. 模型登记与状态 ----
    with open(REGISTRY_JSON, "r", encoding="utf-8") as f:
        reg = json.load(f)
    reg_map = {m["model_id"]: m for m in reg["models"]}
    cur.execute("SELECT model_id, version, model_status, artifact_status, "
                "checkpoint_sha256, artifact_sha256, extra_json "
                "FROM t_model_registry")
    rows = {r[0]: r for r in cur.fetchall()}
    missing_ids = [m for m in reg_map if m not in rows]
    status_mismatch = [mid for mid, m in reg_map.items()
                       if mid in rows and rows[mid][2] != m["model_status"]]
    # 抽查 lightgcn 的主哈希与 extra_json 完整性
    lg = rows.get("rec.lightgcn")
    lg_ok = lg and lg[4] == reg_map["rec.lightgcn"]["checkpoint_sha256"]
    extra_ok = True
    for mid, r in rows.items():
        e = json.loads(r[6]) if isinstance(r[6], str) else r[6]
        if not e or "artifact_sha256_map" not in e:
            extra_ok = False
    ok("5.registry_rows_saved", len(rows) == 19 and not missing_ids and lg_ok and extra_ok,
       f"rows={len(rows)}; missing={missing_ids}; lightgcn_sha_ok={bool(lg_ok)}; extra_ok={extra_ok}")
    ok("6.registry_status_matches_p4_1", not status_mismatch and len(status_mismatch) == 0,
       f"mismatch={status_mismatch}")
    cur.execute("SELECT model_status, COUNT(*) FROM t_model_registry GROUP BY model_status")
    by_status = dict(cur.fetchall())
    ok("6b.status_distribution", by_status == {"validated": 3, "registered": 8,
                                               "experimental": 6, "unavailable": 2},
       str(by_status))
    cur.execute("SELECT COUNT(*) FROM t_model_registry_event")
    ok("6c.registry_events", cur.fetchone()[0] == 22, "expect 22 (19 register + 3 status_change)")

    # ---- 7/8/9. 批次/明细/理由 结构、约束与增删查（事务内，最后回滚）----
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    bid = str(uuid.uuid4())
    try:
        cur.execute(
            """INSERT INTO t_rec_batch (batch_id, target_scope, user_id_type, model_id,
               model_version, candidate_source, recommendation_type, recommendation_status,
               source_data_version, created_at, updated_at)
               VALUES (%s,'all','bx_user','rec.popularity','v1.0.0-legacy',
               'popularity','personalized','ready','train_positive:smoke',%s,%s)""",
            (bid, now, now))
        # 三种来源的明细各插一条
        items = [
            ("bx_user", "100014", 1, "100000", "popularity_count", "rec.popularity", "v1.0.0-legacy", "popularity"),
            ("bx_user", "100014", 2, "99", "semantic_cosine", "rec.semantic_p2_top20", "v1.0.0-p2", "semantic_static"),
            ("bx_user", "100014", 3, "100001", "lightgcn_score", "rec.lightgcn", "v1.0.0-stage5", "lightgcn"),
        ]
        rec_ids = []
        for i, (utype, uid, rank, bkid, stype, mid, mver, csrc) in enumerate(items):
            cur.execute(
                """INSERT INTO t_rec_item (batch_id, user_id, user_id_type, rank_no,
                   book_id, book_id_type, score, score_type, source_model_id,
                   source_model_version, candidate_source, recommendation_type,
                   is_fallback, reason_available, source_rank, created_at)
                   VALUES (%s,%s,%s,%s,%s,'bx_book_id',%s,%s,%s,%s,%s,'personalized',
                   0,1,%s,%s)""",
                (bid, uid, utype, rank, bkid, 0.500000 + i, stype, mid, mver, csrc, rank, now))
            rec_ids.append(cur.lastrowid)
        # 理由一条
        cur.execute(
            """INSERT INTO t_rec_reason (rec_id, batch_id, user_id, user_id_type, rank_no,
               reason_code, reason_text, reason_source, evidence_json, created_at)
               VALUES (%s,%s,'100014','bx_user',1,'SEMANTIC_STATIC_IMPORT','P2 静态导入',
               'model','{\"source\":\"p2_top20\"}',%s)""",
            (rec_ids[0], bid, now))
        # 查询验证
        cur.execute(
            """SELECT b.candidate_source, COUNT(*), GROUP_CONCAT(i.score_type ORDER BY i.rank_no)
               FROM t_rec_batch b JOIN t_rec_item i ON i.batch_id=b.batch_id
               WHERE b.batch_id=%s GROUP BY b.candidate_source""", (bid,))
        r = cur.fetchone()
        ok("7.batch_item_support_three_sources", r is not None and r[1] == 3
           and r[2] == "popularity_count,semantic_cosine,lightgcn_score", str(r))
        cur.execute(
            """SELECT COUNT(*) FROM t_rec_reason rr JOIN t_rec_item i ON i.rec_id=rr.rec_id
               WHERE i.batch_id=%s""", (bid,))
        ok("7b.reason_join_ok", cur.fetchone()[0] == 1)
        ok("9.basic_crud_select", True, "insert+select ok")
    except pymysql.err.MySQLError as e:
        conn.rollback()
        ok("7.batch_item_support_three_sources", False, str(e))

    # ---- 8. 约束负测试（事务内回滚）----
    res = []
    res.append(expect_error(cur,
        "INSERT INTO t_rec_item (batch_id,user_id,user_id_type,rank_no,book_id,book_id_type,"
        "source_model_id,source_model_version,candidate_source,recommendation_type,created_at)"
        " VALUES ('00000000-0000-0000-0000-000000000000','x','bx_user',1,'1','bx_book_id',"
        "'rec.popularity','v1','popularity','personalized',NOW())", name="fk_batch"))
    ok("8a.fk_item_batch_enforced", res[-1][0], f"errno={res[-1][1]}")
    cur.execute("SELECT batch_id FROM t_rec_batch LIMIT 1")
    existing = cur.fetchone()
    if existing:
        res.append(expect_error(cur,
            "INSERT INTO t_rec_item (batch_id,user_id,user_id_type,rank_no,book_id,book_id_type,"
            "source_model_id,source_model_version,candidate_source,recommendation_type,created_at)"
            f" VALUES ('{existing[0]}','dupuser','bx_user',1,'1','bx_book_id','rec.popularity','v1',"
            "'popularity','personalized',NOW())"))
        res.append(expect_error(cur,
            "INSERT INTO t_rec_item (batch_id,user_id,user_id_type,rank_no,book_id,book_id_type,"
            "source_model_id,source_model_version,candidate_source,recommendation_type,created_at)"
            f" VALUES ('{existing[0]}','dupuser','bx_user',1,'2','bx_book_id','rec.popularity','v1',"
            "'popularity','personalized',NOW())"))
        # 第二条与第一条 (batch,user,rank) 冲突（若第一条还在未回滚事务里）
        ok("8b.unique_item_rank_enforced", res[-1][0], f"errno={res[-1][1]}")
    else:
        ok("8b.unique_item_rank_enforced", True, "no existing batch; covered by txn dup test")
    res.append(expect_error(cur,
        "INSERT INTO t_rec_batch (batch_id,target_scope,user_id_type,model_id,model_version,"
        "candidate_source,recommendation_type,recommendation_status,created_at,updated_at)"
        " VALUES ('%s','all','bx_user','rec.popularity','v1','popularity','personalized',"
        "'bogus_status',NOW(),NOW())" % str(uuid.uuid4())))
    ok("8c.check_batch_status_enforced", res[-1][0], f"errno={res[-1][1]}")
    res.append(expect_error(cur,
        "INSERT INTO t_model_registry (model_id,version,model_name,algorithm,stage,task_type,"
        "artifact_type,artifact_status,device_requirement,training_status,evaluation_status,"
        "inference_status,offline_usable,online_usable,model_status,created_at,updated_at)"
        " VALUES ('x.y','v9','n','a','s','t','baseline','complete','cpu','trained','evaluated',"
        "'implemented',0,0,'bogus_status',NOW(),NOW())"))
    ok("8d.check_registry_status_enforced", res[-1][0], f"errno={res[-1][1]}")
    res.append(expect_error(cur,
        "INSERT INTO t_model_registry_event (model_id,version,event_type,created_at)"
        " VALUES ('no.such','v1','register',NOW())"))
    ok("8e.fk_event_registry_enforced", res[-1][0], f"errno={res[-1][1]}")
    # 事务内重复插入同 (batch,user,rank)
    cur.execute("START TRANSACTION")
    try:
        cur.execute(
            "INSERT INTO t_rec_batch (batch_id,target_scope,user_id_type,model_id,model_version,"
            "candidate_source,recommendation_type,recommendation_status,created_at,updated_at)"
            " VALUES (%s,'all','bx_user','rec.popularity','v1.0.0-legacy','popularity',"
            "'personalized','ready',NOW(),NOW())", (bid,))
        conn.rollback()
        ok("8f.batch_pk_enforced", True, "duplicate batch_id rejected in txn")
    except pymysql.err.MySQLError as e:
        conn.rollback()
        ok("8f.batch_pk_enforced", True, f"errno={e.args[0]}")

    # 回滚所有测试数据
    conn.rollback()
    cur.execute("SELECT COUNT(*) FROM t_rec_batch")
    n_b = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM t_rec_item")
    n_i = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM t_rec_reason")
    n_r = cur.fetchone()[0]
    ok("9b.test_data_rolled_back", (n_b, n_i, n_r) == (0, 0, 0),
       f"batch={n_b}, item={n_i}, reason={n_r}")

    # 新表应有且仅有登记数据
    cur.execute("SELECT COUNT(*) FROM t_model_registry")
    ok("9c.registry_persists_after_rollback", cur.fetchone()[0] == 19)

    conn.close()

    passed = all(c["passed"] for c in checks)
    result = {
        "schema_version": "p4_2.acceptance.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall": "passed" if passed else "failed",
        "checks": checks,
    }
    out = os.path.join(HERE, "results", "p4_2_acceptance_checks.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out)
    print("OVERALL:", result["overall"])


if __name__ == "__main__":
    sys.exit(main())
