# -*- coding: utf-8 -*-
"""P4-7 历史资产最终审计 + 隔离测试数据清理。

审计范围（任务书第八部分）：
1. P4-3 两个历史推荐批次行数（Popularity 940,400 / Semantic Static 706,120）
2. 旧 12 张业务表结构与行数（对比 P4-3 前基线快照）
3. P1/P2/P3 关键资产文件哈希
4. 模型 checkpoint 与语义向量文件存在性
5. 模型登记表关键模型状态

清理范围（仅本阶段与 P4-6 验收产生的隔离测试数据，明确前缀）：
  p46e2e* / p47e2e* / p47ui* / p47dbout* 平台用户及其全部关联数据
  （会话、行为事件、图书状态、兴趣、Outbox、推荐批次/条目/理由）。
  不触碰：P4-5 隔离用户 888801-888805 / p45_test_platform（有基线）、
  任何 BX 历史数据、任何历史批次。
"""
import json
import os
import re
import sys
import hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "p4_3"))
from p4_3_common import connect  # noqa: E402

SEMD = os.path.abspath(os.path.join(HERE, "..", ".."))
conn = connect()
cur = conn.cursor()
report = {}

# ---------- 1. P4-3 历史批次 ----------
cur.execute("SELECT batch_id, item_count, user_count, recommendation_status "
            "FROM t_rec_batch WHERE batch_id IN "
            "('3f031fe4-f877-41f3-b766-d9f57b8cd782','c2c1dc74-bd4e-4983-be9d-f800b296fe0b')")
p43 = {r[0]: {"item_count": r[1], "user_count": r[2], "status": r[3]}
       for r in cur.fetchall()}
cur.execute("SELECT COUNT(*) FROM t_rec_item WHERE batch_id="
            "'3f031fe4-f877-41f3-b766-d9f57b8cd782'")
pop_items = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM t_rec_item WHERE batch_id="
            "'c2c1dc74-bd4e-4983-be9d-f800b296fe0b'")
sem_items = cur.fetchone()[0]
report["p4_3_batches"] = {
    "popularity_3f031fe4": {"item_count": p43.get("3f031fe4-f877-41f3-b766-d9f57b8cd782", {})
                            .get("item_count"), "t_rec_item_rows": pop_items,
                            "expected_item_count": 940400},
    "semantic_static_c2c1dc74": {"item_count": p43.get("c2c1dc74-bd4e-4983-be9d-f800b296fe0b", {})
                                 .get("item_count"), "t_rec_item_rows": sem_items,
                                 "expected_item_count": 706120},
    "unchanged": (p43.get("3f031fe4-f877-41f3-b766-d9f57b8cd782", {}).get("item_count") == 940400
                  and p43.get("c2c1dc74-bd4e-4983-be9d-f800b296fe0b", {}).get("item_count") == 706120
                  and pop_items == 940400 and sem_items == 706120),
}
conn.commit()

# ---------- 2. 旧 12 表快照对比 ----------
r = os.popen(f'"{sys.executable}" "{os.path.join(HERE, "..", "p4_2", "p4_2_snapshot.py")}" '
             f'"{os.path.join(HERE, "results", "db_snapshot_after_p47.json")}"').read()
b = json.load(open(os.path.join(HERE, "..", "p4_3", "results",
                                "db_snapshot_before_p4_3.json"), encoding="utf-8"))
a = json.load(open(os.path.join(HERE, "results", "db_snapshot_after_p47.json"),
                   encoding="utf-8"))
OLD12 = set(b["tables"]) - {"t_model_registry", "t_model_registry_event",
                            "t_model_deployment", "t_rec_batch", "t_rec_item",
                            "t_rec_reason", "t_user_interest", "t_behavior_event",
                            "t_event_outbox", "t_platform_user"}
old12 = {}
diff12 = []
for t in sorted(OLD12):
    same = (b["tables"][t]["row_count"] == a["tables"][t]["row_count"]
            and b["tables"][t]["create_sql_sha256"] == a["tables"][t]["create_sql_sha256"])
    old12[t] = {"rows_before": b["tables"][t]["row_count"],
                "rows_now": a["tables"][t]["row_count"], "unchanged": same}
    if not same:
        diff12.append(t)
report["old_12_tables"] = {"tables": old12, "unchanged": not diff12, "diff": diff12}

# ---------- 3. P1/P2/P3 哈希 ----------
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

hash_checks = {
    "P1_book_embeddings.npy": (os.path.join(SEMD, "embeddings", "book_embeddings.npy"),
                               "bfc9fb11"),
    "P2_user_semantic_embeddings.npy": (os.path.join(SEMD, "embeddings",
                                                     "user_semantic_embeddings.npy"), "48e9d3b7"),
    "P2_semantic_recommendations_top20.csv": (os.path.join(SEMD, "predictions",
                                                           "semantic_recommendations_top20.csv"),
                                              "fd023a5d"),
    "stage5_train_positive.csv": (os.path.join(SEMD, "..", "stage5_lightgcn", "data",
                                               "train_positive.csv"), "eb9f8c1f"),
}
hashes = {}
bad = []
for k, (p, exp) in hash_checks.items():
    h = sha(os.path.normpath(p)) if os.path.exists(p) else None
    hashes[k] = {"sha256_prefix": (h or "")[:8], "expected_prefix": exp,
                 "exists": h is not None, "unchanged": bool(h) and h.startswith(exp)}
    if not hashes[k]["unchanged"]:
        bad.append(k)
report["p1p2p3_files"] = {"files": hashes, "unchanged": not bad}

# ---------- 4. checkpoint / 向量文件存在性 + 登记哈希校验 ----------
MD_ROOT = os.path.abspath(os.path.join(SEMD, ".."))
ckpts = []
for root_dir, _dirs, files in os.walk(MD_ROOT):
    for fn in files:
        if fn.endswith((".pt", ".pth")):
            ckpts.append(os.path.normpath(os.path.join(root_dir, fn)))
report["checkpoints"] = {"count": len(ckpts),
                         "sample": [os.path.relpath(p, MD_ROOT) for p in sorted(ckpts)[:10]]}

# 登记表中带 checkpoint_sha256 的模型：校验文件哈希仍一致
cur.execute("SELECT model_id, checkpoint_path, checkpoint_sha256 FROM t_model_registry "
            "WHERE checkpoint_path IS NOT NULL AND checkpoint_sha256 IS NOT NULL")
rows = cur.fetchall()
conn.commit()
REPO_ROOT = os.path.abspath(os.path.join(MD_ROOT, "..", ".."))
ck_ok, ck_bad = [], []
for mid, cpath, csha in rows:
    fp = os.path.join(REPO_ROOT, cpath.replace("\\", "/"))
    if os.path.exists(fp):
        actual = sha(fp)
        (ck_ok if actual == csha else ck_bad).append(mid)
    else:
        ck_bad.append(mid + "(missing)")
report["checkpoint_hash_check"] = {"checked": len(rows), "ok": ck_ok, "mismatch": ck_bad}

# ---------- 5. 模型登记状态 ----------
cur.execute("SELECT model_id, MAX(version), MAX(offline_usable), MAX(online_usable) "
            "FROM t_model_registry GROUP BY model_id ORDER BY model_id")
report["model_registry"] = {
    r[0]: {"version": r[1], "offline_usable": bool(r[2]), "online_usable": bool(r[3])}
    for r in cur.fetchall()}
conn.commit()
dyn = report["model_registry"].get("rec.semantic_dynamic", {})
report["model_registry"]["_dynamic_status_ok"] = (
    dyn.get("offline_usable") is True and dyn.get("online_usable") is False)

# ---------- 6. 隔离测试数据清理 ----------
TEST_PREFIXES = ("p46e2e%", "p47e2e%", "p47ui%", "p47dbout%", "p46ui%")
def test_user_ids():
    cur.execute("SELECT platform_user_id, username FROM t_platform_user WHERE "
                + " OR ".join(["username LIKE %s"] * len(TEST_PREFIXES)),
                tuple(p.replace("%", "%") for p in TEST_PREFIXES))
    return cur.fetchall()

users_before = test_user_ids()
report["test_cleanup"] = {"users_before": len(users_before),
                          "usernames": [u[1] for u in users_before]}

if "--cleanup" in sys.argv:
    uids = [u[0] for u in users_before]
    if uids:
        ph = ",".join(["%s"] * len(uids))
        # FK 顺序：rec_reason → rec_item → rec_batch → outbox → interest →
        # book_state → behavior_event → session → user
        cur.execute(f"SELECT batch_id FROM t_rec_batch WHERE user_id IN ({ph})", uids)
        bids = [r[0] for r in cur.fetchall()]
        if bids:
            phb = ",".join(["%s"] * len(bids))
            cur.execute(f"DELETE FROM t_rec_reason WHERE batch_id IN ({phb})", bids)
            cur.execute(f"DELETE FROM t_rec_item WHERE batch_id IN ({phb})", bids)
            cur.execute(f"DELETE FROM t_rec_batch WHERE batch_id IN ({phb})", bids)
        # t_event_outbox 无 user_id 列：经 t_behavior_event 的 event_id 关联删除
        cur.execute(f"SELECT DISTINCT event_id FROM t_behavior_event "
                    f"WHERE user_id IN ({ph})", uids)
        eids = [r[0] for r in cur.fetchall()]
        if eids:
            phe = ",".join(["%s"] * len(eids))
            cur.execute(f"DELETE FROM t_event_outbox WHERE event_id IN ({phe})", eids)
        cur.execute(f"DELETE FROM t_user_interest WHERE user_id IN ({ph})", uids)
        cur.execute(f"DELETE FROM t_user_book_state WHERE user_id IN ({ph})", uids)
        cur.execute(f"DELETE FROM t_behavior_event WHERE user_id IN ({ph})", uids)
        cur.execute(f"DELETE FROM t_platform_session WHERE platform_user_id IN ({ph})", uids)
        cur.execute(f"DELETE FROM t_platform_user WHERE platform_user_id IN ({ph})", uids)
        conn.commit()
    after = test_user_ids()
    # outbox 残留检查：事件 payload 引用已删用户的任务
    cur.execute("SELECT COUNT(*) FROM t_event_outbox WHERE event_id LIKE 'p46e2e%' "
                "OR event_id LIKE 'p47e2e%' OR event_id LIKE 'p47ui%' "
                "OR event_id LIKE 'p47dbout%'")
    ob_left = cur.fetchone()[0]
    conn.commit()
    report["test_cleanup"].update({"users_after": len(after), "outbox_left": ob_left,
                                   "cleaned": len(after) == 0 and ob_left == 0})
else:
    report["test_cleanup"]["note"] = "dry-run（加 --cleanup 执行清理）"

report["_overall_ok"] = (report["p4_3_batches"]["unchanged"]
                         and report["old_12_tables"]["unchanged"]
                         and report["p1p2p3_files"]["unchanged"]
                         and report["model_registry"]["_dynamic_status_ok"]
                         and not report["checkpoint_hash_check"]["mismatch"])

out = os.path.join(HERE, "results")
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "p4_7_asset_integrity.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=2, default=str)

print(json.dumps(report, ensure_ascii=False, indent=2, default=str)[:3000])
print("\nOVERALL:", "OK" if report["_overall_ok"] else "ISSUES FOUND")
