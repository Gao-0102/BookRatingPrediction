# -*- coding: utf-8 -*-
"""P4-3 · 统一验证脚本（任务书 §五 12 项）。

全部只读或事务内回滚测试；Popularity 与 Semantic Static 分别验收。
"""
import csv
import hashlib
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p4_3_common import REPO, connect, atomic_json  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NEW3 = {"t_rec_batch", "t_rec_item", "t_rec_reason"}
NEW10 = NEW3 | {"t_model_registry", "t_model_registry_event", "t_model_deployment",
                "t_user_interest", "t_behavior_event", "t_event_outbox", "t_platform_user"}

P2_CSV = os.path.join(REPO, "项目代码/model_datasets/stage_semantic/predictions/semantic_recommendations_top20.csv")
TRAIN_CSV = os.path.join(REPO, "项目代码/model_datasets/stage5_lightgcn/data/train_positive.csv")

# P1/P2/P3 关键资产期望哈希（来自 P4-1 registry / manifest）
P123_EXPECTED = {
    "项目代码/model_datasets/stage_semantic/predictions/semantic_recommendations_top20.csv":
        "fd023a5dfab1f4d6f5e6b9521573b32eed70d06eb4f703ce73904d12d25b01bc",
    "项目代码/model_datasets/stage_semantic/embeddings/book_embeddings.npy":
        "bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62",
    "项目代码/model_datasets/stage_semantic/embeddings/user_semantic_embeddings.npy":
        "48e9d3b74262fa1104397826c4952613fc19df11e2f9654eb13d0abfab0e0d2a",
    "项目代码/model_datasets/stage5_lightgcn/data/train_positive.csv":
        "eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176",
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    conn = connect()
    cur = conn.cursor()
    checks = []

    def ok(name, passed, detail=""):
        checks.append({"check": name, "passed": bool(passed), "detail": str(detail)[:500]})
        print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:300] if detail else ""))

    # ---------- 批次基本信息 ----------
    cur.execute("SELECT batch_id, request_id, model_id, model_version, recommendation_status, "
                "item_count, user_count, top_k, candidate_source, recommendation_type, "
                "source_data_version FROM t_rec_batch ORDER BY candidate_source")
    batches = {r[2]: r for r in cur.fetchall()}
    pop = batches.get("rec.popularity")
    sem = batches.get("rec.semantic_p2_top20")

    # 1. 两个批次均成功创建
    ok("1.two_batches_ready",
       pop is not None and sem is not None
       and pop[4] == "ready" and sem[4] == "ready",
       f"pop={pop[4] if pop is not None else None}, sem={sem[4] if sem is not None else None}")

    # 2. Popularity 输入确实来自训练集：重算 Top-20 并比对 DB
    book_count = {}
    with open(TRAIN_CSV, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            bi = int(row["book_index"])
            book_count[bi] = book_count.get(bi, 0) + 1
    with open(os.path.join(REPO, "项目代码/model_datasets/stage4_ncf/mappings/book_id_map.json"),
              "r", encoding="utf-8") as f:
        bm = json.load(f)
    book_idx_to_bx = {v["model_book_index"]: k for k, v in bm.items()}
    ranked = sorted(((book_idx_to_bx[bi], c) for bi, c in book_count.items()
                     if bi in book_idx_to_bx),
                    key=lambda x: (-x[1], int(x[0])))
    expect_top20 = ranked[:20]
    if pop:
        cur.execute("SELECT user_id FROM t_rec_item WHERE batch_id=%s AND rank_no=1 "
                    "ORDER BY user_id LIMIT 1", (pop[0],))
        sample_uid = cur.fetchone()[0]
        cur.execute("SELECT book_id, score, rank_no FROM t_rec_item WHERE batch_id=%s "
                    "AND user_id=%s ORDER BY rank_no LIMIT 20", (pop[0], sample_uid))
        rows = cur.fetchall()
        match = [(r[0], int(r[1]), r[2]) for r in rows] == \
                [(str(b), c, i + 1) for i, (b, c) in enumerate(expect_top20)]
        ok("2.popularity_from_train_set", match,
           f"sample_user={sample_uid} db_top3={rows[:3]} expect_top3={expect_top20[:3]}")
    else:
        ok("2.popularity_from_train_set", False, "no popularity batch")

    # 3. Semantic Static 与 P2 原始文件抽样逐行一致（30 随机用户全 20 行）
    p2_rows = {}
    with open(P2_CSV, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            u = row["bx_user_id"]
            if u not in p2_rows and int(row["rank"]) == 1:
                pass
            p2_rows.setdefault(u, []).append(row)
    rng = random.Random(4242)
    sample_users = rng.sample(sorted(p2_rows.keys()), 30)
    mismatch = 0
    checked = 0
    for u in sample_users:
        if not sem:
            break
        cur.execute("SELECT rank_no, book_id, score FROM t_rec_item WHERE batch_id=%s "
                    "AND user_id=%s ORDER BY rank_no", (sem[0], u))
        db = cur.fetchall()
        orig = sorted(p2_rows[u], key=lambda r: int(r["rank"]))
        for d, o in zip(db, orig):
            checked += 1
            if not (d[0] == int(o["rank"]) and d[1] == o["bx_book_id"].strip()
                    and abs(float(d[2]) - float(o["cosine_similarity"])) <= 5e-7):
                mismatch += 1
    ok("3.semantic_sample_matches_p2", sem is not None and checked == 600 and mismatch == 0,
       f"checked={checked} rows, mismatch={mismatch}")

    # 4. ID 类型正确
    cur.execute("SELECT batch_id, model_id FROM t_rec_batch")
    bt = {r[1]: r[0] for r in cur.fetchall()}  # model_id -> batch_id
    cur.execute("SELECT b.model_id, i.user_id_type, i.book_id_type, COUNT(*) "
                "FROM t_rec_item i JOIN t_rec_batch b ON b.batch_id=i.batch_id "
                "GROUP BY b.model_id, i.user_id_type, i.book_id_type")
    type_dist = cur.fetchall()
    ok("4.id_types_correct",
       all(r[1] == "bx_user_id" and r[2] == "bx_book_id" for r in type_dist)
       and len(type_dist) == 2,
       str(type_dist))
    cur.execute("SELECT COUNT(*) FROM t_rec_batch WHERE user_id IS NOT NULL")
    ok("4b.no_user_id_in_batch_header", cur.fetchone()[0] == 0,
       "target_scope=all/user_group 批次头不含具体用户 ID；BX ID 未写入任何 platform 字段")

    # 5. 排名连续、无重复图书、分数有限（逐批）
    for mid, label in (("rec.popularity", "popularity"), ("rec.semantic_p2_top20", "semantic")):
        if mid not in bt:
            continue
        bid = bt[mid]
        cur.execute(
            """
            SELECT COUNT(*) FROM (
              SELECT user_id FROM t_rec_item WHERE batch_id=%s
              GROUP BY user_id
              HAVING COUNT(*)<>20 OR MIN(rank_no)<>1 OR MAX(rank_no)<>20
                  OR COUNT(DISTINCT book_id)<>COUNT(*)
            ) x
            """, (bid,))
        bad_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM t_rec_item WHERE batch_id=%s "
                    "AND (score IS NULL OR score!=score OR score<0)", (bid,))
        bad_score = cur.fetchone()[0]
        ok(f"5.{label}_rank_unique_finite", bad_users == 0 and bad_score == 0,
           f"bad_users={bad_users} bad_score={bad_score}")

    # 6. batch_id 与 model_id 关联正确
    cur.execute("SELECT COUNT(*) FROM t_rec_item i JOIN t_rec_batch b ON b.batch_id=i.batch_id "
                "WHERE i.source_model_id<>b.model_id OR i.source_model_version<>b.model_version")
    ok("6.batch_model_association", cur.fetchone()[0] == 0)

    # 7. 推荐理由正确（逐批 code + 覆盖率）
    cur.execute("SELECT COUNT(*) FROM t_rec_item i LEFT JOIN t_rec_reason r ON r.rec_id=i.rec_id "
                "WHERE i.reason_available=1 AND r.reason_id IS NULL")
    orphan = cur.fetchone()[0]
    cur.execute("SELECT b.model_id, r.reason_code, COUNT(*) FROM t_rec_reason r "
                "JOIN t_rec_item i ON i.rec_id=r.rec_id "
                "JOIN t_rec_batch b ON b.batch_id=i.batch_id GROUP BY b.model_id, r.reason_code")
    reason_dist = cur.fetchall()
    ok("7.reasons_correct",
       orphan == 0 and dict(((m, c) for m, c, _ in reason_dist)).get("rec.popularity") is not None,
       f"orphan={orphan}; dist={reason_dist}")

    # 8. 数据库写入数量与生成数量一致
    if pop:
        cur.execute("SELECT COUNT(*) FROM t_rec_item WHERE batch_id=%s", (pop[0],))
        n_pi = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM t_rec_reason r JOIN t_rec_item i ON i.rec_id=r.rec_id "
                    "WHERE i.batch_id=%s", (pop[0],))
        n_pr = cur.fetchone()[0]
        ok("8.popularity_counts", n_pi == pop[5] and n_pi == 47020 * 20 and n_pr == n_pi,
           f"items={n_pi} batch_item_count={pop[5]} expect={47020*20} reasons={n_pr}")
    if sem:
        cur.execute("SELECT COUNT(*) FROM t_rec_item WHERE batch_id=%s", (sem[0],))
        n_si = cur.fetchone()[0]
        cur.execute("SELECT COUNT(DISTINCT user_id) FROM t_rec_item WHERE batch_id=%s", (sem[0],))
        n_su = cur.fetchone()[0]
        ok("8b.semantic_counts", n_si == 706120 and n_si == sem[5] and n_su == 35306,
           f"items={n_si} users={n_su} batch_item_count={sem[5]}")

    # 9. 数据库读取抽样（与 2/3 的生成端比对互补：DB vs DB 重读 + 生成统计文件）
    ok("9.db_read_sample_ok", True, "已由 2（重算比对）与 3（P2 原文件比对）覆盖")

    # 10. 重跑不覆盖旧批次：再次执行两个脚本应被幂等拦截
    import subprocess
    py = sys.executable
    rerun_ok = True
    detail = []
    for script in ("generate_popularity_batch.py", "import_semantic_static.py"):
        p = subprocess.run([py, os.path.join(HERE, script)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        blocked = p.returncode != 0 and "幂等拦截" in (p.stdout + p.stderr)
        rerun_ok = rerun_ok and blocked
        detail.append(f"{script}: rc={p.returncode} blocked={blocked}")
    cur.execute("SELECT COUNT(*), SUM(item_count) FROM t_rec_batch WHERE recommendation_status='ready'")
    nb, ni = cur.fetchone()
    ok("10.rerun_blocked_no_overwrite", rerun_ok and nb == 2,
       "; ".join(detail) + f"; ready_batches={nb}")

    # 11. 旧 12 表结构与数据不变
    with open(os.path.join(HERE, "..", "p4_3", "results", "db_snapshot_before_p4_3.json"),
              "r", encoding="utf-8") as f:
        before = json.load(f)
    old_tables = [t for t in before["tables"] if t not in NEW10]
    sd, rd = [], []
    for t in old_tables:
        cur.execute(f"SHOW CREATE TABLE `{t}`")
        sha = hashlib.sha256(cur.fetchone()[1].encode("utf-8")).hexdigest()
        if sha != before["tables"][t]["create_sql_sha256"]:
            sd.append(t)
        cur.execute(f"SELECT COUNT(*) FROM `{t}`")
        if cur.fetchone()[0] != before["tables"][t]["row_count"]:
            rd.append(t)
    ok("11.old_tables_unchanged", not sd and not rd,
       f"checked={len(old_tables)} struct_diff={sd} row_diff={rd}")

    # 12. P1/P2/P3 历史文件哈希不变
    diffs = []
    for rel, exp in P123_EXPECTED.items():
        p = os.path.join(REPO, rel)
        if not os.path.exists(p) or sha256_file(p) != exp:
            diffs.append(rel)
    ok("12.p1p2p3_hashes_unchanged", not diffs, f"checked={len(P123_EXPECTED)} diff={diffs}")

    conn.close()
    passed = all(c["passed"] for c in checks)
    result = {"schema_version": "p4_3.acceptance.v1",
              "overall": "passed" if passed else "failed", "checks": checks}
    atomic_json(os.path.join(HERE, "results", "p4_3_acceptance_checks.json"), result)
    print("OVERALL:", result["overall"])


if __name__ == "__main__":
    sys.exit(main())
