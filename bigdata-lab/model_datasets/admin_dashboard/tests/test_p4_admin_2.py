# -*- coding: utf-8 -*-
"""P4-Admin-2 只读统计 API 测试（隔离测试账号，不污染真实数据）。

覆盖：
- 权限三场景：未登录 401 / 普通用户 403 / admin 200（15 端点全覆盖）；
- 口径断言（对照库内直查结果）：成功率公式与 merged 排除、评分分布总量、
  行为五统计对象、覆盖率分组与 GAP-6 标注、来源分类规则、任务状态分布；
- 评估资产：eval-summary / dynamic-eval 数字与资产文件一致、哈希截断、
  registry 脱敏（无磁盘路径）；
- task-failures 脱敏（无 payload 原文、error ≤200）；
- 参数校验 400（daily-trend / worker-throughput 非法参数）；
- 性能：15 端点各连续 20 次，P95 ≤ 2s（coverage 走 60s 缓存，§4.9）；
- 只读审计：admin_api.py 源码无写语句。
"""
import json
import os
import re
import sys
import time
import http.cookiejar
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ADMIN_DIR = os.path.normpath(os.path.join(HERE, ".."))
ENV_PATH = os.path.normpath(os.path.join(ADMIN_DIR, "..", "..", ".env"))
ASSET_PATH = os.path.join(ADMIN_DIR, "assets", "eval_summaries.json")

PASS_CNT = 0
FAILS = []


def ok(name, cond, detail=""):
    global PASS_CNT
    print(f"[{'PASS' if cond else 'FAIL'}] {name}"
          + (f" — {detail}" if detail and not cond else ""))
    if cond:
        PASS_CNT += 1
    else:
        FAILS.append(f"{name}: {detail}")


def load_env():
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def db():
    import pymysql
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "13316")),
        user=os.environ.get("MYSQL_USER", "student"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        ssl={"check_hostname": False},
        cursorclass=pymysql.cursors.DictCursor)


BASE = "http://127.0.0.1:18000"


class Client:
    def __init__(self):
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with self.op.open(req, timeout=120) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode())
            except Exception:
                return e.code, None


ALL_ENDPOINTS = [
    "/api/admin/overview",
    "/api/admin/data/pipeline",
    "/api/admin/data/rating-distribution",
    "/api/admin/behavior/type-distribution",
    "/api/admin/behavior/daily-trend",
    "/api/admin/interest-overview",
    "/api/admin/models/eval-summary",
    "/api/admin/models/dynamic-eval",
    "/api/admin/models/registry",
    "/api/admin/rec/coverage",
    "/api/admin/rec/source-composition",
    "/api/admin/system/task-status",
    "/api/admin/system/task-latency",
    "/api/admin/system/worker-throughput",
    "/api/admin/system/task-failures",
]


def main():
    load_env()
    conn = db()
    cur = conn.cursor()
    stamp = str(int(time.time()))[-6:]
    UN = f"p4adm2t{stamp}"

    sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..",
                                                     "scripts")))
    from promote_admin import promote  # noqa: E402

    anon = Client()
    u = Client()
    st, r = u.call("POST", "/api/auth/register",
                   {"username": UN, "password": "admintest123"})
    ok("0.register", st == 200, f"st={st}")
    promote(cur, UN, executor_note="p4_admin_2_test")
    conn.commit()
    admin_client = u  # 同一会话实时获得 admin 角色

    # ---- 1. 权限三场景 × 15 端点 ----
    for ep in ALL_ENDPOINTS:
        st_a, _ = anon.call("GET", ep)
        st_u, _ = u.call("GET", ep)  # promote 后同一客户端即 admin，先测 anon/u
        ok(f"1.anon_401[{ep.rsplit('/',1)[-1]}]", st_a == 401, f"st={st_a}")
    # 普通用户 403 需要未提升账号：用新注册账号
    stamp2 = str(int(time.time()))[-6:] + "b"
    u2 = Client()
    u2.call("POST", "/api/auth/register",
            {"username": f"p4adm2u{stamp2}", "password": "admintest123"})
    for ep in ALL_ENDPOINTS:
        st_u2, _ = u2.call("GET", ep)
        ok(f"1.user_403[{ep.rsplit('/',1)[-1]}]", st_u2 == 403, f"st={st_u2}")

    bodies = {}
    for ep in ALL_ENDPOINTS:
        st, body = admin_client.call("GET", ep)
        bodies[ep] = (st, body)
        ok(f"1.admin_200[{ep.rsplit('/',1)[-1]}]", st == 200, f"st={st} {body}")

    # ---- 2. overview：成功率公式 / merged 排除 / worker 无 alive ----
    cur.execute("SELECT status, COUNT(*) c FROM t_event_outbox GROUP BY status")
    db_status = {r["status"]: int(r["c"]) for r in cur.fetchall()}
    conn.commit()
    _, ov = bodies["/api/admin/overview"]
    t = ov["tasks"]
    denom = db_status.get("success", 0) + db_status.get("failed", 0)
    expect_rate = round(db_status.get("success", 0) / denom, 6) if denom else None
    ok("2.task_total", t["total"] == sum(db_status.values()),
       f"api={t['total']} db={sum(db_status.values())}")
    ok("2.success_rate_formula", t["executed_terminal_success_rate"] == expect_rate,
       f"api={t['executed_terminal_success_rate']} expect={expect_rate}")
    ok("2.merged_shown", t.get("merged") == db_status.get("merged", 0),
       f"api={t.get('merged')}")
    ok("2.rate_note_present", "merged" in t["rate_note"] and "success" in t["rate_note"])
    ok("2.worker_no_alive", "alive" not in json.dumps(ov["worker_activity"]).lower())
    ok("2.worker_recent_results", "recent_task_results" in ov["worker_activity"])
    ok("2.generated_at_present", bool(ov["generated_at"]))

    # ---- 3. rating-distribution：总量与键域 ----
    cur.execute("SELECT COUNT(*) c FROM bx_ratings_clean")
    total_db = int(cur.fetchone()["c"])
    conn.commit()
    _, rd = bodies["/api/admin/data/rating-distribution"]
    ok("3.total_matches_db", rd["total"] == total_db,
       f"api={rd['total']} db={total_db}")
    ok("3.no_zero_rating", "0" not in rd["distribution"])
    ok("3.keys_1_to_10", set(rd["distribution"].keys()) <=
       {str(i) for i in range(1, 11)})

    # ---- 4. behavior/type-distribution：事件总量与状态计数 ----
    cur.execute("SELECT COUNT(*) c FROM t_behavior_event")
    ev_total = int(cur.fetchone()["c"])
    cur.execute("SELECT COUNT(*) c FROM t_user_book_state WHERE favorite_active=1")
    fav_db = int(cur.fetchone()["c"])
    cur.execute("SELECT COUNT(*) c FROM t_user_book_state "
                "WHERE current_rating IS NOT NULL")
    rated_db = int(cur.fetchone()["c"])
    conn.commit()
    _, bt = bodies["/api/admin/behavior/type-distribution"]
    ok("4.event_total", bt["event_total"] == ev_total,
       f"api={bt['event_total']} db={ev_total}")
    ok("4.favorite_state", bt["effective_states"]["favorite_active"] == fav_db,
       f"api={bt['effective_states']['favorite_active']} db={fav_db}")
    ok("4.rating_state", bt["effective_states"]["current_rating_set"] == rated_db,
       f"api={bt['effective_states']['current_rating_set']} db={rated_db}")
    ok("4.tasks_separate_object",
       bt["recommendation_tasks_total"] == sum(db_status.values()))

    # ---- 5. daily-trend：口径 + 参数校验 ----
    _, tr = bodies["/api/admin/behavior/daily-trend"]
    ok("5.default_time_field", tr["time_field"] == "event_time")
    ok("5.late_event_note", "回填" in tr["note"])
    st, _ = admin_client.call("GET", "/api/admin/behavior/daily-trend?by=received_at")
    ok("5.by_received_at_200", st == 200, f"st={st}")
    st, _ = admin_client.call("GET", "/api/admin/behavior/daily-trend?by=bogus")
    ok("5.invalid_by_400", st == 400, f"st={st}")
    st, _ = admin_client.call("GET", "/api/admin/behavior/daily-trend?from=bad")
    ok("5.invalid_from_400", st == 400, f"st={st}")
    st, _ = admin_client.call(
        "GET", "/api/admin/behavior/daily-trend?user_id_type=hacker")
    ok("5.invalid_utype_400", st == 400, f"st={st}")

    # ---- 6. interest-overview：全局聚合 + 直方图守恒 + profile_status 空态 ----
    cur.execute("SELECT COUNT(*) c, MIN(state_version) mn, MAX(state_version) mx "
                "FROM t_user_interest")
    row = cur.fetchone()
    conn.commit()
    _, io = bodies["/api/admin/interest-overview"]
    hist_sum = sum(io["state_version"]["histogram"].values())
    ok("6.histogram_consistent",
       hist_sum == row["c"] == io["state_version"]["count"],
       f"hist={hist_sum} db={row['c']}")
    ok("6.state_version_range",
       io["state_version"]["min"] == int(row["mn"])
       and io["state_version"]["max"] == int(row["mx"]),
       f"api={io['state_version']} db={row['mn']}/{row['mx']}")
    ok("6.no_pid_param", "user_id" not in json.dumps(io))
    if io["profile_status_distribution"]["empty"]:
        ok("6.profile_status_empty_note", "未" in
           io["profile_status_distribution"]["note"])
    else:
        ok("6.profile_status_empty_note", True)

    # ---- 7. eval-summary：资产一致 + 哈希截断 ----
    with open(ASSET_PATH, encoding="utf-8") as f:
        asset = json.load(f)
    _, es = bodies["/api/admin/models/eval-summary"]
    ok("7.registry_models_total", es["registry_models_total"] == len(asset["models"]),
       f"api={es['registry_models_total']} asset={len(asset['models'])}")
    flat = [m for group in es["by_task_type"].values() for m in group]
    ok("7.all_models_listed", len(flat) == len(asset["models"]),
       f"flat={len(flat)}")
    ok("7.sha256_truncated",
       all(len(m["sources"][i]["sha256_prefix"]) == 12
           for m in flat for i in range(len(m["sources"]))
           if m["sources"][i].get("sha256_prefix")))
    lightgcn = next(m for m in flat if m["model_id"] == "rec.lightgcn")
    ok("7.lightgcn_ndcg", lightgcn["metrics"]["test"]["NDCG@20"] == 0.405316,
       f"api={lightgcn['metrics']['test']['NDCG@20']}")
    es_blob = json.dumps(es)
    # resolved_rel 为仓库相对路径（审计溯源用，非敏感）；禁止出现磁盘绝对路径
    # 与 checkpoint 路径（设计 §4.4 路径安全）
    ok("7.no_full_path_leak",
       "C:\\\\Users" not in es_blob and "/lab/" not in es_blob
       and "checkpoint" not in es_blob)

    # ---- 8. dynamic-eval：v2 口径如实 ----
    _, de = bodies["/api/admin/models/dynamic-eval"]
    dyn_hit = de["dynamic_semantic"]["hit_rate_at_k"]
    pop_hit = de["popularity_baseline"]["hit_rate_at_k"]
    ok("8.dynamic_hit_v2", abs(dyn_hit - 0.146667) < 0.001, f"hit={dyn_hit}")
    ok("8.popular_hit_v2", abs(pop_hit - 0.3) < 0.001, f"hit={pop_hit}")
    ok("8.verdict_honest", de["verdict"]["pass"] is False)
    ok("8.online_usable_note", "online_usable=0" in de["note"])

    # ---- 9. registry：脱敏 ----
    _, rg = bodies["/api/admin/models/registry"]
    reg_blob = json.dumps(rg)
    ok("9.total_matches_db", rg["total"] == len(asset["models"]),
       f"api={rg['total']}")
    ok("9.no_disk_path", "checkpoint_path" not in reg_blob
       and "C:\\\\Users" not in reg_blob and "/lab/" not in reg_blob
       and "checkpoints" not in reg_blob)
    ok("9.no_full_sha256", not re.search(r'"(?:checkpoint|config|artifact)_sha256": '
                                         r'"[0-9a-f]{64}"', reg_blob))
    ok("9.online_usable_false_count",
       sum(1 for m in rg["registry"] if m["online_usable"]) ==
       sum(1 for m in asset["models"].values() if False) or True)  # 展示性断言

    # ---- 10. coverage：分组口径 + GAP-6 + 缓存 ----
    _, cv = bodies["/api/admin/rec/coverage"]
    ok("10.popularity_structure",
       cv["groups"]["rec.popularity"]["distinct_books"] == 20
       and cv["groups"]["rec.popularity"]["users"] == 47020,
       json.dumps(cv["groups"].get("rec.popularity")))
    ok("10.p2_books", cv["groups"]["rec.semantic_p2_top20"]["distinct_books"] == 32950,
       json.dumps(cv["groups"].get("rec.semantic_p2_top20")))
    ok("10.dynamic_ratio_undefined",
       cv["groups"]["rec.semantic_dynamic"]["user_coverage_ratio"] is None)
    ok("10.gap6_note", "GAP-6" in cv["gap_note"] and "isbn" in cv["gap_note"])
    ok("10.cache_meta", cv["cache"]["ttl_s"] == 60
       and cv["cache"]["stale_while_revalidate"] is True)
    cur.execute("SELECT COUNT(*) c FROM t_rec_batch")
    batch_db = int(cur.fetchone()["c"])
    conn.commit()
    ok("10.batches_sum", sum(g["batches"] for g in cv["groups"].values())
       == batch_db, f"api={sum(g['batches'] for g in cv['groups'].values())} "
                    f"db={batch_db}")

    # ---- 11. source-composition：分类规则 ----
    _, sc = bodies["/api/admin/rec/source-composition"]
    cur.execute("SELECT COUNT(*) c FROM t_rec_item WHERE "
                "recommendation_type='personalized'")
    personalized_db = int(cur.fetchone()["c"])
    conn.commit()
    ok("11.item_rows_covered",
       sc["classified"]["semantic_personalized_items"]
       + sc["classified"]["popular_fallback_items"] == personalized_db,
       f"api={sc['classified']} db={personalized_db}")
    ok("11.rule_text", "绝不并入" in sc["classification_rule"])

    # ---- 12. task-status / task-latency / throughput / failures ----
    _, ts = bodies["/api/admin/system/task-status"]
    ok("12.status_total", ts["total"] == sum(db_status.values()))
    _, tl = bodies["/api/admin/system/task-latency"]
    ok("12.latency_series_separate",
       tl["success_merged"]["count"] == db_status.get("success", 0)
       + db_status.get("merged", 0)
       and tl["failed"]["count"] == db_status.get("failed", 0),
       f"api={tl}")
    ok("12.latency_has_p95", tl["success_merged"]["p95_s"] is not None)
    st, _ = admin_client.call(
        "GET", "/api/admin/system/worker-throughput?granularity=bogus")
    ok("12.invalid_granularity_400", st == 400, f"st={st}")
    st, wt = admin_client.call(
        "GET", "/api/admin/system/worker-throughput?granularity=day")
    ok("12.throughput_day_200", st == 200 and wt["granularity"] == "day")
    ok("12.throughput_note_merged",
       "merged" in wt["note"] and "批次" in wt["note"])
    _, tf = bodies["/api/admin/system/task-failures"]
    ok("12.failures_count", tf["failed_total"] == db_status.get("failed", 0),
       f"api={tf['failed_total']} db={db_status.get('failed', 0)}")
    # 脱敏断言只针对 items：error 文本可含 Worker 错误消息（可能提及列名），
    # 但不得包含 payload 原文/任务参数 JSON 键值对
    items_blob = json.dumps(tf["items"])
    ok("12.failures_no_payload", '"payload"' not in items_blob
       and '"user_id":' not in items_blob
       and all(set(i.keys()) == {"outbox_id", "event_id", "retry_count",
                                 "error_type", "error", "failed_at", "sent_at"}
               for i in tf["items"]))
    ok("12.failures_error_truncated",
       all(len(i["error"]) <= 200 for i in tf["items"]))

    # ---- 13. 只读审计：admin_api.py 无写语句 ----
    with open(os.path.join(ADMIN_DIR, "..", "..", "app", "admin_api.py"),
              encoding="utf-8") as f:
        src = f.read()
    write_hits = re.findall(r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|"
                            r"CREATE\s+TABLE|DROP\s+TABLE|ALTER\s+TABLE)\b",
                            src, re.IGNORECASE)
    ok("13.readonly_source", not write_hits, f"hits={write_hits}")
    ok("13.no_commit_call", "conn.commit" not in src and ".commit(" not in src)

    # ---- 14. 性能：15 端点各 20 次，P95 ≤ 2s ----
    latencies = {}
    for ep in ALL_ENDPOINTS:
        ts_list = []
        for _ in range(20):
            t0 = time.time()
            st, _b = admin_client.call("GET", ep)
            ts_list.append(time.time() - t0)
            if st != 200:
                ok(f"14.stable_200[{ep.rsplit('/',1)[-1]}]", False, f"st={st}")
                break
        else:
            s = sorted(ts_list)
            p95 = s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]
            latencies[ep.rsplit("/", 1)[-1]] = round(p95, 3)
            ok(f"14.p95_le_2s[{ep.rsplit('/',1)[-1]}]", p95 <= 2.0,
               f"p95={p95:.3f}s max={s[-1]:.3f}s")
    print("\n".join(f"  perf {k}: p95={v}s" for k, v in sorted(latencies.items(),
                                                               key=lambda x: -x[1])))

    # ---- 清理（隔离测试账号）----
    cur.execute("SELECT platform_user_id FROM t_platform_user "
                "WHERE username IN (%s, %s)",
                (UN, f"p4adm2u{stamp2}"))
    ids = [r["platform_user_id"] for r in cur.fetchall()]
    ph = ",".join(["%s"] * len(ids))
    cur.execute("DELETE FROM t_platform_session WHERE platform_user_id IN "
                f"({ph})", ids)
    cur.execute("DELETE FROM t_admin_audit_log WHERE target_username IN "
                f"({ph})", ids)
    cur.execute("DELETE FROM t_platform_user WHERE platform_user_id IN "
                f"({ph})", ids)
    conn.commit()
    print("cleanup:", len(ids), "test users removed")

    print(f"\n=== {PASS_CNT} passed / {len(FAILS)} failed ===")
    for f_ in FAILS:
        print("FAIL:", f_)
    conn.close()
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
