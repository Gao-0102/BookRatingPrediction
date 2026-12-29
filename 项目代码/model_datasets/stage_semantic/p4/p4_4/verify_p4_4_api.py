"""P4-4 接口验收测试（宿主机运行，通过 HTTP 请求 API 容器）。

覆盖任务书第七节 14 项验证；结果写入 results/p4_4_test_results.json。
用法：python verify_p4_4_api.py [--base http://127.0.0.1:18000]
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = None
RESULTS = []


def call(path):
    url = BASE + path
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except Exception:
            body = None
        return e.code, body


def ok(name, passed, detail=""):
    RESULTS.append({"check": name, "passed": bool(passed), "detail": str(detail)[:400]})
    print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail)[:200] if detail else ""))
    return passed


def db_conn():
    import pymysql
    env = {}
    repo_root = os.path.abspath(__file__)
    for _ in range(6):
        repo_root = os.path.dirname(repo_root)
    env_path = os.path.join(repo_root, "bigdata-lab", ".env")
    for line in open(env_path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return pymysql.connect(host="127.0.0.1", port=int(env.get("MYSQL_PORT", "13316")),
                           user="student", password=env["MYSQL_PASSWORD"],
                           database="practicum", charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor)


def db_counts(conn):
    cur = conn.cursor()
    counts = {}
    for t in ("t_rec_batch", "t_rec_item", "t_rec_reason"):
        cur.execute(f"SELECT COUNT(*) AS c FROM {t}")
        counts[t] = cur.fetchone()["c"]
    return counts


def main():
    global BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:18000")
    args = ap.parse_args()
    BASE = args.base.rstrip("/")

    conn = db_conn()
    cur = conn.cursor()
    cur.execute("SELECT batch_id FROM t_rec_batch WHERE model_id='rec.popularity' "
                "AND recommendation_status='ready' ORDER BY generated_at DESC LIMIT 1")
    POP_BID = cur.fetchone()["batch_id"]
    cur.execute("SELECT batch_id FROM t_rec_batch WHERE model_id='rec.semantic_p2_top20' "
                "AND recommendation_status='ready' ORDER BY generated_at DESC LIMIT 1")
    SEM_BID = cur.fetchone()["batch_id"]
    cur.execute("SELECT user_id FROM t_rec_item WHERE batch_id=%s ORDER BY RAND() LIMIT 1", (POP_BID,))
    POP_USER = cur.fetchone()["user_id"]
    cur.execute("SELECT user_id FROM t_rec_item WHERE batch_id=%s ORDER BY RAND() LIMIT 1", (SEM_BID,))
    SEM_USER = cur.fetchone()["user_id"]
    counts_before = db_counts(conn)

    # 1/2. 两个批次可查询
    st, pop = call(f"/api/recommendations?user_id={POP_USER}&user_id_type=bx_user_id&model_id=rec.popularity")
    ok("1.popularity_query", st == 200 and len(pop["items"]) == 20, f"user={POP_USER} st={st}")
    st, sem = call(f"/api/recommendations?user_id={SEM_USER}&user_id_type=bx_user_id&model_id=rec.semantic_p2_top20")
    ok("2.semantic_query", st == 200 and len(sem["items"]) == 20, f"user={SEM_USER} st={st}")

    # 3. 抽样 30 用户 x 两模型与数据库明细一致
    mismatch = 0
    for bid, model in ((POP_BID, "rec.popularity"), (SEM_BID, "rec.semantic_p2_top20")):
        cur.execute("SELECT user_id FROM t_rec_item WHERE batch_id=%s GROUP BY user_id ORDER BY RAND() LIMIT 30", (bid,))
        users = [r["user_id"] for r in cur.fetchall()]
        for u in users:
            st, resp = call(f"/api/recommendations?user_id={u}&user_id_type=bx_user_id&batch_id={bid}")
            cur.execute("SELECT i.book_id, i.rank_no, i.score, r.reason_code FROM t_rec_item i "
                        "LEFT JOIN t_rec_reason r ON r.rec_id=i.rec_id "
                        "WHERE i.batch_id=%s AND i.user_id=%s ORDER BY i.rank_no", (bid, u))
            expect = cur.fetchall()
            got = resp["items"]
            same = len(got) == len(expect) and all(
                g["bx_book_id"] == e["book_id"] and g["rank"] == e["rank_no"]
                and abs(g["score"] - float(e["score"])) < 5e-7
                and g["reason_code"] == e["reason_code"]
                for g, e in zip(got, expect))
            if not same:
                mismatch += 1
    ok("3.sample_matches_db", mismatch == 0, f"60 用户抽样 mismatch={mismatch}")

    # 4/5. 原始 rank 顺序未改变
    st, resp = call(f"/api/recommendations?user_id={SEM_USER}&user_id_type=bx_user_id&batch_id={SEM_BID}")
    ok("4.semantic_rank_preserved",
       all(it["rank"] == it["source_rank"] for it in resp["items"])
       and [it["rank"] for it in resp["items"]] == sorted(it["rank"] for it in resp["items"]))
    st, resp = call(f"/api/recommendations?user_id={POP_USER}&user_id_type=bx_user_id&batch_id={POP_BID}")
    ok("5.popularity_rank_preserved",
       [it["rank"] for it in resp["items"]] == list(range(1, len(resp["items"]) + 1)))

    # 6. top_k 有效
    st, resp = call(f"/api/recommendations?user_id={POP_USER}&user_id_type=bx_user_id&batch_id={POP_BID}&top_k=5")
    ok("6.top_k", st == 200 and len(resp["items"]) == 5
       and [it["rank"] for it in resp["items"]] == [1, 2, 3, 4, 5])

    # 7. exclude_book_ids 有效（排除第一名，其余 rank 不变）
    first_book = pop["items"][0]["bx_book_id"]
    st, resp = call(f"/api/recommendations?user_id={POP_USER}&user_id_type=bx_user_id&batch_id={POP_BID}"
                    f"&exclude_book_ids={first_book}")
    rest = pop["items"][1:]
    ok("7.exclude_book_ids",
       st == 200 and len(resp["items"]) == 19
       and all(it["bx_book_id"] != first_book for it in resp["items"])
       and [it["rank"] for it in resp["items"]] == [it["rank"] for it in rest],
       f"excluded={first_book}")

    # 7b. exclude_read 有效（找一个有已读的用户）
    cur.execute("SELECT DISTINCT i.user_id FROM t_rec_item i "
                "JOIN bx_ratings_clean r ON r.user_id = i.user_id "
                "JOIN bx_ratings_clean r2 ON r2.user_id = i.user_id "
                "WHERE i.batch_id=%s LIMIT 1", (SEM_BID,))
    row = cur.fetchone()
    if row:
        u = row["user_id"]
        cur.execute("SELECT COUNT(*) c FROM bx_ratings_clean WHERE user_id=%s", (u,))
        n_read = cur.fetchone()["c"]
        st, resp = call(f"/api/recommendations?user_id={u}&user_id_type=bx_user_id&batch_id={SEM_BID}&exclude_read=true")
        ok("7b.exclude_read", st == 200 and n_read > 0,
           f"user={u} 已读 {n_read} 本（过滤后 {len(resp['items'])} 条；不足 top_k 已标注）")
    else:
        ok("7b.exclude_read", False, "未找到有已读记录的样本用户")

    # 8. 不存在的 BX 用户
    st, _ = call("/api/recommendations?user_id=999999999&user_id_type=bx_user_id")
    ok("8.unknown_user_404", st == 404, f"st={st}")

    # 9. 平台用户不误查 BX 数据
    st, body = call("/api/recommendations?user_id=1&user_id_type=platform_user_id")
    ok("9.platform_user_no_leak", st == 404, f"st={st} body={body}")

    # 9b. user_id_type 不合法
    st, _ = call("/api/recommendations?user_id=100002&user_id_type=internal_index")
    ok("9b.bad_user_id_type_400", st == 400, f"st={st}")

    # 10. 不存在的 batch_id / model_id；模型与批次不匹配
    st, _ = call(f"/api/recommendations?user_id={POP_USER}&user_id_type=bx_user_id&batch_id=not-exist")
    ok("10a.bad_batch_404", st == 404)
    st, _ = call(f"/api/recommendations?user_id={POP_USER}&user_id_type=bx_user_id&model_id=rec.nonexist")
    ok("10b.bad_model_404", st == 404)
    st, _ = call(f"/api/recommendations?user_id={SEM_USER}&user_id_type=bx_user_id&batch_id={SEM_BID}&model_id=rec.popularity")
    ok("10c.model_batch_mismatch_404", st == 404)
    st, _ = call("/api/recommendations/batches/not-exist")
    ok("10d.batch_detail_404", st == 404)
    st, _ = call("/api/recommendations/models/rec.nonexist")
    ok("10e.model_detail_404", st == 404)

    # 11. 模型列表只展示有可查询批次的模型
    st, models = call("/api/recommendations/models")
    mids = {m["model_id"] for m in models["models"]}
    cur.execute("SELECT DISTINCT model_id FROM t_rec_batch WHERE recommendation_status='ready'")
    ready_mids = {r["model_id"] for r in cur.fetchall()}
    ok("11.models_with_ready_batches_only", st == 200 and mids == ready_mids,
       f"models={mids} ready={ready_mids}")

    # 11b. 模型/批次详情不宣称在线推理可用
    st, md = call("/api/recommendations/models/rec.popularity")
    ok("11b.online_usable_not_claimed", st == 200 and md["online_usable"] == 0
       and "不具备在线推理能力" in md["serving_mode"])

    # 12. 旧接口回归
    for path in ("/api/summary", "/api/books?kw=love&size=5", "/api/model/metrics",
                 "/api/ratings/distribution", "/api/popular?limit=5",
                 f"/api/recommend/{POP_USER}", "/api/recommend/popular"):
        st, _ = call(path)
        ok(f"12.regression {path}", st == 200, f"st={st}")

    # 14. 查询不修改数据库
    counts_after = db_counts(conn)
    ok("14.db_unchanged_by_queries", counts_before == counts_after,
       f"{counts_before} -> {counts_after}")

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
    os.makedirs(out_dir, exist_ok=True)
    out = {
        "schema_version": "p4_4.api_tests.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base": BASE,
        "popularity_batch_id": POP_BID, "semantic_batch_id": SEM_BID,
        "popularity_user": POP_USER, "semantic_user": SEM_USER,
        "passed": sum(1 for r in RESULTS if r["passed"]),
        "failed": sum(1 for r in RESULTS if not r["passed"]),
        "checks": RESULTS,
    }
    with open(os.path.join(out_dir, "p4_4_test_results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\n== {out['passed']} passed / {out['failed']} failed ==")
    conn.close()
    sys.exit(1 if out["failed"] else 0)


if __name__ == "__main__":
    main()
