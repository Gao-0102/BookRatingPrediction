"""P4-Admin-2 管理员端只读统计 API（15 端点）。

实现依据：admin_api_design.md v2（含 v2.1 修订），设计约束：
- 全部端点 GET /api/admin/*，路由组级 require_admin（实时查库授权）；
- **本文件禁止任何写语句**（代码审查项）——只有 SELECT/GROUP BY 聚合；
- 口径纪律：
  - 任务 ≠ 批次：任务 = t_event_outbox 行，批次 = t_rec_batch 行；
  - 成功率 = 已执行终态任务成功率 success/(success+failed)，merged 与
    pending/processing 不入分母，五状态数量分别展示；
  - Worker 活动性只返回可证实事实（last_sent_at / last_success_at /
    recent_task_results），**不返回 alive 布尔**（库内无心跳证据）；
  - 评估文件读取：固定服务端白名单资产文件（§4.4 方案 B），不接受客户端
    路径参数，Path.resolve() 前缀校验防穿越；
  - 图书覆盖率比率（GAP-6）与 orphan_count 当前不可算，只返回绝对值；
  - t_user_book_state 状态行几乎全部来自 BX 内部测试链路（GAP-5），标注。
- 空态：聚合无数据返回 empty:true；比率无分母返回 null，不虚造 0/100%。
"""
import json
import math
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime

import pymysql
import pymysql.cursors
from fastapi import APIRouter, Depends, HTTPException, Query

from .auth_api import require_admin
from .db import connect

router = APIRouter(prefix="/api/admin", tags=["admin"],
                   dependencies=[Depends(require_admin)])

# 已知 outbox 状态（未知新值归入 other 并如实展示）
KNOWN_TASK_STATUS = ("success", "failed", "merged", "pending", "processing")

# 评估资产白名单目录（§4.4 方案 B：容器内 /lab/model_datasets/admin_dashboard/assets，
# 宿主机 bigdata-lab/model_datasets/admin_dashboard/assets —— 由 __file__ 推导双端一致）
_ASSETS_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "..", "model_datasets", "admin_dashboard", "assets"))
_EVAL_ASSET_NAME = "eval_summaries.json"


@contextmanager
def _cur(dictionary: bool = True):
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor if dictionary else None)
        yield cur
        cur.close()
    finally:
        conn.close()


def _all(cur, sql, args=()):
    cur.execute(sql, args)
    return cur.fetchall()


def _one(cur, sql, args=()):
    cur.execute(sql, args)
    return cur.fetchone()


def _plain(value):
    if isinstance(value, (datetime,)):
        return value.isoformat(sep=" ")
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def _clean(rows):
    return [{k: _plain(v) for k, v in r.items()} for r in rows]


def _pct(numerator, denominator):
    """安全比率：分母为 0 返回 None（设计 §4.1 空态，不虚造 0/100%）。"""
    if not denominator:
        return None
    return round(numerator / denominator, 6)


def _percentile(sorted_values, q):
    """线性插值分位数；输入需已升序排序。"""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return round(sorted_values[0], 4)
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return round(sorted_values[lo], 4)
    return round(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo), 4)


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _load_eval_asset():
    """读取评估资产摘要（§4.4：固定文件名 + resolve 前缀白名单校验）。

    错误约定：文件缺失 404「评估资产缺失」；JSON 损坏 502「评估资产格式错误」。
    绝不把缺失解释为指标 0。
    """
    whitelist = os.path.normpath(_ASSETS_DIR)
    path = os.path.normpath(os.path.join(whitelist, _EVAL_ASSET_NAME))
    real = os.path.realpath(path)
    if os.path.realpath(whitelist) not in real:
        raise HTTPException(status_code=403, detail="评估资产路径越界")
    if not os.path.isfile(real):
        raise HTTPException(status_code=404,
                            detail=f"评估资产缺失: {_EVAL_ASSET_NAME}")
    try:
        with open(real, encoding="utf-8") as f:
            return json.load(f)
    except (ValueError, UnicodeDecodeError) as e:
        raise HTTPException(status_code=502,
                            detail=f"评估资产格式错误: {type(e).__name__}")


def _task_status_counts(cur):
    rows = _all(cur, "SELECT status, COUNT(*) AS c FROM t_event_outbox "
                     "GROUP BY status")
    counts = {}
    for r in rows:
        counts[r["status"]] = int(r["c"])
    known = {s: counts.get(s, 0) for s in KNOWN_TASK_STATUS}
    other = {s: c for s, c in counts.items() if s not in KNOWN_TASK_STATUS}
    total = sum(counts.values())
    denom = known["success"] + known["failed"]
    return {
        "total": total,
        **known,
        "other": other or None,
        "executed_terminal_success_rate": _pct(known["success"], denom),
        "rate_empty": denom == 0,
        "rate_note": "已执行终态任务成功率 = success/(success+failed)；"
                     "merged（正常去重终态）与未终态 pending/processing 不计入，"
                     "不得描述为全部任务完成率",
    }


def _worker_activity(cur):
    last_sent = _one(cur, "SELECT MAX(sent_at) AS m FROM t_event_outbox "
                          "WHERE sent_at IS NOT NULL")["m"]
    last_success = _one(cur, "SELECT MAX(sent_at) AS m FROM t_event_outbox "
                             "WHERE status='success' AND sent_at IS NOT NULL")["m"]
    recent = _all(cur, "SELECT outbox_id, status, sent_at FROM t_event_outbox "
                       "WHERE sent_at IS NOT NULL ORDER BY sent_at DESC, "
                       "outbox_id DESC LIMIT 5")
    return {"last_sent_at": _plain(last_sent),
            "last_success_at": _plain(last_success),
            "recent_task_results": _clean(recent),
            "note": "仅展示可证实事实（最近处理/成功时间），系统无 Worker 心跳"
                    "字段，不提供运行中/已停止判断（设计 §4.3）"}


# ---------------------------------------------------------------- 1. overview

@router.get("/bootstrap")
def bootstrap(admin: dict = Depends(require_admin)):
    """P4-Admin-1 基础框架端点：验证权限链路可用（契约保留，向后兼容）。"""
    return {
        "module": "admin",
        "stage": "P4-Admin-2",
        "statistics_implemented": True,
        "admin_username": admin["username"],
    }


@router.get("/overview")
def overview(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        platform_users = _one(cur, "SELECT COUNT(*) AS c FROM t_platform_user")["c"]
        bx_books = _one(cur, "SELECT COUNT(*) AS c FROM bx_books_clean")["c"]
        behavior_total = _one(cur, "SELECT COUNT(*) AS c FROM t_behavior_event")["c"]
        by_user_type = {r["user_id_type"]: int(r["c"]) for r in _all(
            cur, "SELECT user_id_type, COUNT(*) AS c FROM t_behavior_event "
                 "GROUP BY user_id_type")}
        rec_batches = _one(cur, "SELECT COUNT(*) AS c FROM t_rec_batch")["c"]
        tasks = _task_status_counts(cur)
        worker = _worker_activity(cur)
    return {
        "generated_at": _now_iso(),
        "time_range": {"from": None, "to": None, "note": "全量累计"},
        "platform_users": int(platform_users),
        "bx_books": int(bx_books),
        "behavior_events": {"total": int(behavior_total),
                            "by_user_type": by_user_type},
        "rec_batches": int(rec_batches),
        "tasks": tasks,
        "worker_activity": worker,
    }


# ---------------------------------------------------------- 2. data/pipeline

@router.get("/data/pipeline")
def data_pipeline(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        etl_rows = _clean(_all(cur, "SELECT stage, run_id, metric_name, "
                                    "metric_value, created_at FROM etl_metrics "
                                    "ORDER BY metric_name, stage, run_id"))
        counts = {}
        for table in ("bx_ratings_clean", "bx_books_clean", "bx_users_clean",
                      "feat_books"):
            counts[table] = int(_one(cur, f"SELECT COUNT(*) AS c FROM {table}")["c"])
    # C4 三口径（互相独立、不可混用，逐口径标注来源）
    users_lib = counts["bx_users_clean"]
    books_lib = counts["bx_books_clean"]
    ratings = counts["bx_ratings_clean"]
    density = ratings / (users_lib * books_lib) if users_lib and books_lib else None
    asset = None
    try:
        asset = _load_eval_asset()
    except HTTPException as e:
        asset_error = e.detail
    static = (asset or {}).get("static") or {}
    ncf = static.get("stage4_ncf_audit") or {}
    graph = static.get("stage5_lightgcn_graph") or {}
    sparsity = {
        "caliber_library": {
            "users": users_lib, "books": books_lib, "interactions": ratings,
            "density": density,
            "sparsity": round(1 - density, 10) if density is not None else None,
            "source": "bx_users_clean × bx_books_clean × bx_ratings_clean（实时计数）",
        },
        "caliber_ncf_audit": ncf or None,
        "caliber_lightgcn_graph": graph or None,
        "note": "三种 ID 空间口径并列，禁止合成单一密度数字（指标字典 C4）",
    }
    # C5 语义覆盖（GAP-3：库内无语义资产记账表，向量数引用已登记评估文件）
    minilm = ((asset or {}).get("models") or {}).get(
        "semantic.encoder_minilm") or {}
    minilm_metrics = minilm.get("metrics") or {}
    encoded_books = minilm_metrics.get("encoded_books")
    p2 = ((asset or {}).get("models") or {}).get("rec.semantic_p2_top20") or {}
    p2_metrics = p2.get("metrics") or {}
    semantic_coverage = {
        "feat_books": counts["feat_books"],
        "semantic_vectors": encoded_books,
        "ratio_vectors_over_all_books": _pct(encoded_books, books_lib),
        "semantic_profile_users": (p2_metrics.get("users") or {}).get("profile_users"),
        "sources": {"semantic_vectors": "semantic.encoder_minilm 登记评估文件"
                                       "（embedding_metadata.json）",
                    "semantic_profile_users": "rec.semantic_p2_top20 登记评估文件"
                                              "（p2_top20_stats.json）"},
        "feat_books_vector_coverage": None,
        "gap_note": "feat_books 内向量覆盖不可算：库内无 bx_book_id/ISBN→向量映射"
                    "（GAP-3）；覆盖率只反映目录广度，不代表推荐效果",
    }
    resp = {
        "generated_at": _now_iso(),
        "time_range": {"note": "etl_metrics 为阶段四清洗批次静态快照；计数为实时"},
        "pipeline": etl_rows,
        "counts": counts,
        "sparsity_calibers": sparsity,
        "semantic_coverage": semantic_coverage,
    }
    if asset is None:
        resp["asset_warning"] = f"评估资产不可用（{asset_error}），C4 实验口径/C5 缺失"
    return resp


# --------------------------------------------------- 3. data/rating-distribution

@router.get("/data/rating-distribution")
def rating_distribution(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        rows = _all(cur, "SELECT rating, COUNT(*) AS c FROM bx_ratings_clean "
                         "GROUP BY rating ORDER BY rating")
    dist = {str(int(r["rating"])): int(r["c"]) for r in rows}
    return {
        "generated_at": _now_iso(),
        "time_range": {"note": "Book-Crossing 历史数据集全量（静态），非平台实时评分"},
        "distribution": dist,
        "total": sum(dist.values()),
        "empty": not dist,
        "note": "0 分隐式评分已在清洗阶段删除（716,109 条），不在本表内",
    }


# ------------------------------------------------ 4. behavior/type-distribution

@router.get("/behavior/type-distribution")
def behavior_type_distribution(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        rows = _all(cur, "SELECT event_type, user_id_type, COUNT(*) AS c "
                         "FROM t_behavior_event GROUP BY event_type, user_id_type")
        fav = _one(cur, "SELECT COUNT(*) AS c FROM t_user_book_state "
                        "WHERE favorite_active=1")["c"]
        rated = _one(cur, "SELECT COUNT(*) AS c FROM t_user_book_state "
                          "WHERE current_rating IS NOT NULL")["c"]
        state_seq = _one(cur, "SELECT COALESCE(SUM(state_seq),0) AS c "
                              "FROM t_user_book_state")["c"]
        tasks_total = _one(cur, "SELECT COUNT(*) AS c FROM t_event_outbox")["c"]
    events = {}
    for r in rows:
        ev = events.setdefault(r["event_type"], {"total": 0, "by_user_type": {}})
        ev["total"] += int(r["c"])
        ev["by_user_type"][r["user_id_type"]] = int(r["c"])
    return {
        "generated_at": _now_iso(),
        "time_range": {"from": None, "to": None, "note": "全量累计"},
        "event_counts": events,
        "event_total": sum(ev["total"] for ev in events.values()),
        "effective_states": {
            "favorite_active": int(fav),
            "current_rating_set": int(rated),
            "interest_state_changes": int(state_seq),
        },
        "recommendation_tasks_total": int(tasks_total),
        "caliber_note": "五个统计对象严格区分（设计 §4.2）：事件记录次数≠有效状态"
                        "≠状态跳变次数≠任务数；BX 事件来自内部令牌链路（P4-5 验收"
                        "测试流量，GAP-5）",
        "empty": not events,
    }


# --------------------------------------------------- 5. behavior/daily-trend

_DATE_FMT = "%Y-%m-%d"


def _parse_date(name, value):
    try:
        return datetime.strptime(value, _DATE_FMT).date()
    except (ValueError, TypeError):
        raise HTTPException(status_code=400,
                            detail=f"参数 {name} 非法，要求 YYYY-MM-DD")


@router.get("/behavior/daily-trend")
def behavior_daily_trend(
        admin: dict = Depends(require_admin),
        by: str = Query("event_time"),
        from_date: str | None = Query(None, alias="from"),
        to_date: str | None = Query(None, alias="to"),
        types: str | None = Query(None),
        user_id_type: str | None = Query(None)):
    if by not in ("event_time", "received_at"):
        raise HTTPException(status_code=400,
                            detail="参数 by 仅支持 event_time | received_at")
    conds, args = [], []
    if from_date:
        conds.append(f"{by} >= %s")
        args.append(_parse_date("from", from_date))
    if to_date:
        conds.append(f"{by} < DATE_ADD(%s, INTERVAL 1 DAY)")
        args.append(_parse_date("to", to_date))
    if types:
        type_list = [t.strip() for t in types.split(",") if t.strip()]
        if not type_list:
            raise HTTPException(status_code=400, detail="参数 types 为空")
        conds.append("event_type IN (" + ",".join(["%s"] * len(type_list)) + ")")
        args.extend(type_list)
    if user_id_type:
        if user_id_type not in ("bx_user_id", "platform_user_id"):
            raise HTTPException(status_code=400,
                                detail="参数 user_id_type 仅支持 "
                                       "bx_user_id | platform_user_id")
        conds.append("user_id_type = %s")
        args.append(user_id_type)
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    with _cur() as cur:
        rows = _all(cur, f"SELECT DATE({by}) AS d, event_type, COUNT(*) AS c "
                         f"FROM t_behavior_event {where} "
                         f"GROUP BY DATE({by}), event_type ORDER BY d, event_type",
                    args)
        by_day_total = _all(cur, f"SELECT DATE({by}) AS d, COUNT(*) AS c "
                                 f"FROM t_behavior_event {where} "
                                 f"GROUP BY DATE({by}) ORDER BY d", args)
    trend = {}
    for r in rows:
        day = str(_plain(r["d"]))
        trend.setdefault(day, {})[r["event_type"]] = int(r["c"])
    totals = {str(_plain(r["d"])): int(r["c"]) for r in by_day_total}
    return {
        "generated_at": _now_iso(),
        "time_field": by,
        "time_range": {"from": from_date, "to": to_date},
        "trend": trend,
        "daily_totals": totals,
        "note": "按事件发生时间统计（业务语义），晚到事件会回填历史日期，趋势图"
                "不是不可变的；服务端负载分析可传 by=received_at（不可变）互补",
        "empty": not rows,
    }


# ----------------------------------------------------- 6. interest-overview

@router.get("/interest-overview")
def interest_overview(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        fav = _one(cur, "SELECT COUNT(*) AS c FROM t_user_book_state "
                        "WHERE favorite_active=1")["c"]
        rated = _one(cur, "SELECT COUNT(*) AS c FROM t_user_book_state "
                          "WHERE current_rating IS NOT NULL")["c"]
        state_users = _one(cur, "SELECT COUNT(DISTINCT user_id, user_id_type) "
                                "AS c FROM t_user_book_state")["c"]
        profile_rows = _all(cur, "SELECT profile_status, COUNT(*) AS c "
                                 "FROM t_user_interest GROUP BY profile_status")
        sv = _one(cur, "SELECT MIN(state_version) AS mn, MAX(state_version) AS mx, "
                       "COUNT(*) AS c FROM t_user_interest")
        hist_rows = _all(cur, "SELECT state_version FROM t_user_interest")
        source_rows = _all(cur, "SELECT interest_source, COUNT(*) AS c "
                                "FROM t_user_interest GROUP BY interest_source")
        updated = _one(cur, "SELECT MAX(last_recalculated_at) AS m "
                            "FROM t_user_interest")["m"]
    # profile_status 实测全 NULL → 空态并注明「字段未被使用」，不虚构分布
    profile_dist = {}
    for r in profile_rows:
        profile_dist[str(_plain(r["profile_status"]))] = int(r["c"])
    profile_usable = any(k != "None" for k in profile_dist)
    # state_version 直方图（按区间分桶）
    buckets = {"1": 0, "2-5": 0, "6-10": 0, "11-20": 0, "21-50": 0, "51+": 0}

    def _bucket(v):
        if v <= 1:
            return "1"
        if v <= 5:
            return "2-5"
        if v <= 10:
            return "6-10"
        if v <= 20:
            return "11-20"
        if v <= 50:
            return "21-50"
        return "51+"

    for r in hist_rows:
        buckets[_bucket(int(r["state_version"]))] += 1
    return {
        "generated_at": _now_iso(),
        "data_updated_at": _plain(updated),
        "time_range": {"from": None, "to": None, "note": "全量累计"},
        "effective_favorites_total": int(fav),
        "effective_ratings_total": int(rated),
        "state_users": int(state_users),
        "profile_status_distribution": {
            "values": {k: v for k, v in profile_dist.items() if k != "None"},
            "null_rows": profile_dist.get("None", 0),
            "empty": not profile_usable,
            "note": "" if profile_usable else "profile_status 字段当前未被写入"
                                             "（实测全部 NULL），不虚构分布",
        },
        "state_version": {"min": int(sv["mn"]) if sv["mn"] is not None else None,
                          "max": int(sv["mx"]) if sv["mx"] is not None else None,
                          "count": int(sv["c"]),
                          "histogram": buckets},
        "interest_source_distribution": {r["interest_source"]: int(r["c"])
                                         for r in source_rows},
        "scope_note": "全局聚合口径：无单用户画像/行为明细（权限设计 §3.4.5）；"
                      "当前状态行几乎全部来自 BX 内部测试链路（GAP-5），"
                      "含验收测试流量，不代表真实用户规模",
        "empty": int(sv["c"]) == 0,
    }


# ------------------------------------------------------- 7. models/eval-summary

@router.get("/models/eval-summary")
def models_eval_summary(admin: dict = Depends(require_admin)):
    asset = _load_eval_asset()
    models = asset.get("models") or {}
    grouped = {}
    for model_id, m in sorted(models.items()):
        grouped.setdefault(m.get("task_type") or "unknown", []).append({
            "model_id": model_id,
            "version": m.get("version"),
            "metrics": m.get("metrics"),
            "metrics_status": m.get("metrics_status"),
            "sources": [{"resolved_rel": s.get("resolved_rel"),
                         "sha256_prefix": (s.get("sha256") or "")[:12],
                         "status": s.get("status")}
                        for s in m.get("sources", [])],
        })
    return {
        "generated_at": _now_iso(),
        "asset_generated_at": asset.get("generated_at"),
        "data_updated_at": asset.get("generated_at"),
        "time_range": {"note": "评估文件为离线静态快照（生成于对应实验时点）"},
        "schema_version": asset.get("schema_version"),
        "by_task_type": grouped,
        "registry_models_total": len(models),
        "note": "数字来自 t_model_registry 登记的评估文件（§4.4 方案 B 资产摘要，"
                "生成时已记录源文件 sha256）；未提取成功的模型标 not_extracted，"
                "不虚构指标",
    }


# ------------------------------------------------------- 8. models/dynamic-eval

@router.get("/models/dynamic-eval")
def models_dynamic_eval(admin: dict = Depends(require_admin)):
    asset = _load_eval_asset()
    model = (asset.get("models") or {}).get("rec.semantic_dynamic")
    if not model or model.get("metrics_status") != "ok":
        raise HTTPException(status_code=404,
                            detail="评估资产缺失: rec.semantic_dynamic 摘要")
    metrics = model.get("metrics") or {}
    dyn = metrics.get("dynamic_semantic") or {}
    pop = metrics.get("popularity_baseline") or {}
    return {
        "generated_at": _now_iso(),
        "asset_generated_at": asset.get("generated_at"),
        "model_id": "rec.semantic_dynamic",
        "version": model.get("version"),
        "protocol": metrics.get("protocol"),
        "dynamic_semantic": dyn,
        "popularity_baseline": pop,
        "verdict": metrics.get("verdict"),
        "note": "动态语义推荐离线评估（v2 泄漏修正口径）：Hit@20 低于热门基线，"
                "系统按诚实原则保持 online_usable=0，线上为语义优先＋热门回退混合",
    }


# ---------------------------------------------------------- 9. models/registry

_REGISTRY_COLUMNS = (
    "model_id, version, model_name, algorithm, stage, task_type, "
    "artifact_type, artifact_status, training_status, evaluation_status, "
    "inference_status, offline_usable, online_usable, model_status, "
    "checkpoint_sha256, config_sha256, artifact_sha256, device_requirement, "
    "eval_protocol, created_at, updated_at"
)


@router.get("/models/registry")
def models_registry(admin: dict = Depends(require_admin),
                    limit: int = Query(200, ge=1, le=500)):
    with _cur() as cur:
        rows = _all(cur, f"SELECT {_REGISTRY_COLUMNS} FROM t_model_registry "
                         f"ORDER BY model_id LIMIT %s", (limit,))
        events = _all(cur, "SELECT model_id, version, event_type, from_status, "
                           "to_status, created_at FROM t_model_registry_event "
                           "ORDER BY created_at DESC, event_id DESC LIMIT 500")
    def short(h):
        return (h or "")[:12] or None
    registry = []
    for r in rows:
        item = {k: _plain(v) for k, v in r.items()}
        # 脱敏：哈希只留前 12 位，不返回任何磁盘全路径
        for col in ("checkpoint_sha256", "config_sha256", "artifact_sha256"):
            item[col] = short(r.get(col))
        registry.append(item)
    event_stream = {}
    for e in events:
        event_stream.setdefault(e["model_id"], []).append({
            "version": e["version"], "event_type": e["event_type"],
            "from_status": e["from_status"], "to_status": e["to_status"],
            "created_at": _plain(e["created_at"])})
    return {
        "generated_at": _now_iso(),
        "time_range": {"note": "登记表当前状态 + 最近 500 条状态事件"},
        "total": len(registry),
        "registry": registry,
        "events_by_model": event_stream,
        "events_truncated": len(events) >= 500,
        "note": "脱敏输出：仅返回 sha256 前 12 位，不返回 checkpoint/config "
                "磁盘路径",
    }


# ----------------------------------------------------------- 10. rec/coverage

# §4.9 性能补救：popularity 组 94 万行 / semantic_p2 组 70.6 万行的 DISTINCT
# 聚合实测单组 1.5–2.5s，三组合计超出 P95≤2s 预算。按设计文档允许的
# 「60s 内存缓存」方案实施：结果进程内缓存 60s，过期后 stale-while-revalidate
# （立即返回旧值、后台重算），并附 computed_at 供前端标注数据时点。
_COVERAGE_TTL_S = 60.0
_coverage_state = {"data": None, "ts": 0.0, "refreshing": False,
                   "lock": threading.Lock()}


def _compute_coverage():
    with _cur() as cur:
        batch_rows = _all(cur, "SELECT model_id, COUNT(*) AS batches, "
                               "COALESCE(SUM(item_count),0) AS items_hint "
                               "FROM t_rec_batch GROUP BY model_id "
                               "ORDER BY model_id")
        bx_clean_users = _one(cur, "SELECT COUNT(*) AS c FROM bx_users_clean")["c"]
        per_group_scan = {}
        for r in batch_rows:
            # 每组一次扫描：走 idx_item_source 前缀过滤，COUNT + DISTINCT 一次算完
            per_group_scan[r["model_id"]] = _one(cur,
                "SELECT COUNT(*) AS items, "
                "COUNT(DISTINCT user_id, user_id_type) AS users, "
                "COUNT(DISTINCT CASE WHEN user_id_type='bx_user_id' THEN user_id "
                "END) AS bx_users, "
                "COUNT(DISTINCT CASE WHEN user_id_type='platform_user_id' THEN "
                "user_id END) AS platform_users, "
                "COUNT(DISTINCT book_id) AS distinct_books "
                "FROM t_rec_item WHERE source_model_id = %s", (r["model_id"],))
    groups = {}
    for r in batch_rows:
        scan = per_group_scan.get(r["model_id"]) or {}
        users = int(scan.get("users") or 0)
        groups[r["model_id"]] = {
            "batches": int(r["batches"]),
            "items": int(scan.get("items") or 0),
            "users": users,
            "users_by_type": {"bx_user_id": int(scan.get("bx_users") or 0),
                              "platform_user_id": int(scan.get("platform_users") or 0)},
            "items_per_user": _pct(int(scan.get("items") or 0), users),
            "distinct_books": int(scan.get("distinct_books") or 0),
        }
    # 用户覆盖率（口径按组区分；dynamic 组为平台+BX 混合空间，比率不定义）
    asset = None
    try:
        asset = _load_eval_asset()
    except HTTPException:
        pass
    graph_users = (((asset or {}).get("static") or {})
                   .get("stage5_lightgcn_graph") or {}).get("n_users_graph")
    for model_id, g in groups.items():
        if model_id in ("rec.popularity", "rec.semantic_p2_top20"):
            g["user_coverage_ratio"] = _pct(g["users"], graph_users) \
                if graph_users else None
            g["user_coverage_space"] = (f"BX 有交互用户全集（LightGCN 训练图 "
                                        f"{graph_users} 人，来源：登记评估文件）"
                                        if graph_users else None)
        elif model_id == "rec.semantic_dynamic":
            g["user_coverage_ratio"] = None
            g["user_coverage_space"] = ("平台+BX 混合空间，覆盖率比率不定义；"
                                        "含历史批次孤儿推荐（已清理测试账号），"
                                        "如实展示")
        else:
            g["user_coverage_ratio"] = None
            g["user_coverage_space"] = None
    return {
        "generated_at": _now_iso(),
        "computed_at": _now_iso(),
        "time_range": {"note": "t_rec_batch/t_rec_item 全量累计（含历史批次）"},
        "groups": groups,
        "bx_clean_users": int(bx_clean_users),
        "book_coverage_ratio": None,
        "orphan_count": None,
        "gap_note": "图书覆盖率比率与孤儿条目数当前不可算（GAP-6）："
                    "t_rec_item.book_id 为 bx_book_id 数字空间，与书目表 isbn "
                    "主键之间无映射表；只返回 distinct_books 绝对值。覆盖率"
                    "≠推荐效果，仅反映推荐目录广度",
        "empty": not groups,
    }


def _refresh_coverage():
    try:
        data = _compute_coverage()
        with _coverage_state["lock"]:
            _coverage_state["data"] = data
            _coverage_state["ts"] = time.time()
            _coverage_state["refreshing"] = False
    except Exception:
        with _coverage_state["lock"]:
            _coverage_state["refreshing"] = False


def _warm_coverage():
    try:
        _refresh_coverage()
    except Exception:
        pass


# 模块加载即后台预热（容器启动后首请求即命中缓存；预热失败静默，请求路径兜底）
threading.Thread(target=_warm_coverage, daemon=True).start()


@router.get("/rec/coverage")
def rec_coverage(admin: dict = Depends(require_admin)):
    st = _coverage_state
    now = time.time()
    if st["data"] is None:
        # 冷启动兜底：同步计算一次（此后走缓存）
        with st["lock"]:
            if st["data"] is None:
                st["data"] = _compute_coverage()
                st["ts"] = time.time()
        data = st["data"]
    else:
        data = st["data"]
        if now - st["ts"] > _COVERAGE_TTL_S and not st["refreshing"]:
            st["refreshing"] = True
            threading.Thread(target=_refresh_coverage, daemon=True).start()
    resp = dict(data)
    resp["cache"] = {"ttl_s": _COVERAGE_TTL_S,
                     "stale_while_revalidate": True,
                     "note": "60s 内存缓存（设计 §4.9 允许的补救方案），过期后"
                             "后台刷新、立即返回上次结果；computed_at 为数据时点"}
    return resp


# -------------------------------------------------- 11. rec/source-composition

@router.get("/rec/source-composition")
def rec_source_composition(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        batch_rows = _all(cur, "SELECT candidate_source, recommendation_type, "
                               "COUNT(*) AS batches, COALESCE(SUM(item_count),0) "
                               "AS items FROM t_rec_batch "
                               "GROUP BY candidate_source, recommendation_type "
                               "ORDER BY candidate_source, recommendation_type")
        item_rows = _all(cur, "SELECT candidate_source, is_fallback, "
                              "fallback_reason, COUNT(*) AS c FROM t_rec_item "
                              "WHERE recommendation_type='personalized' "
                              "GROUP BY candidate_source, is_fallback, "
                              "fallback_reason")
    batch_view = []
    for r in batch_rows:
        batch_view.append({"candidate_source": r["candidate_source"],
                           "recommendation_type": r["recommendation_type"],
                           "batches": int(r["batches"]),
                           "items": int(r["items"])})
    item_view = []
    semantic_personalized = 0
    popular_fallback = 0
    for r in item_rows:
        c = int(r["c"])
        item_view.append({"candidate_source": r["candidate_source"],
                          "is_fallback": int(r["is_fallback"]),
                          "fallback_reason": r["fallback_reason"],
                          "count": c})
        if r["candidate_source"] == "dynamic_semantic" and not r["is_fallback"]:
            semantic_personalized += c
        elif r["candidate_source"] == "popular_fallback" or r["is_fallback"]:
            popular_fallback += c
    return {
        "generated_at": _now_iso(),
        "time_range": {"note": "全量累计"},
        "batch_level": batch_view,
        "item_level_personalized": item_view,
        "classified": {
            "semantic_personalized_items": semantic_personalized,
            "popular_fallback_items": popular_fallback,
        },
        "classification_rule": "语义个性化 = candidate_source='dynamic_semantic' "
                               "AND is_fallback=0；热门回退 = candidate_source="
                               "'popular_fallback' OR is_fallback=1；热门回退条目"
                               "绝不并入语义个性化（设计 §4.6）",
        "empty": not batch_rows,
    }


# ------------------------------------------------------ 12. system/task-status

@router.get("/system/task-status")
def system_task_status(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        tasks = _task_status_counts(cur)
    return {
        "generated_at": _now_iso(),
        "time_range": {"note": "全量累计"},
        **tasks,
        "merged_note": "merged = 任务需求被后续任务合并执行（正常去重终态），"
                       "既非成功也非失败，单独展示不入成功率",
    }


# ------------------------------------------------------ 13. system/task-latency

@router.get("/system/task-latency")
def system_task_latency(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        ok_rows = _all(cur, "SELECT outbox_id, "
                            "TIMESTAMPDIFF(MICROSECOND, created_at, sent_at)/1e6 "
                            "AS latency_s FROM t_event_outbox "
                            "WHERE sent_at IS NOT NULL "
                            "AND status IN ('success','merged')")
        # failed 行实测 sent_at 可为 NULL（Worker 最终失败时未写 sent_at），
        # 此时代理时间取 payload 内 failed_at（ISO 字符串）
        fail_rows = _all(cur, "SELECT outbox_id, created_at, sent_at, "
                              "JSON_UNQUOTE(JSON_EXTRACT(payload_json, "
                              "'$.failed_at')) AS failed_at "
                              "FROM t_event_outbox WHERE status='failed'")

    def _iso_to_dt(s):
        if not s:
            return None
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f",
                    "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(s[:26], fmt)
            except ValueError:
                continue
        return None

    fail_series_rows = []
    for r in fail_rows:
        end = r["sent_at"] or _iso_to_dt(r["failed_at"])
        if end is None:
            continue
        fail_series_rows.append({
            "outbox_id": int(r["outbox_id"]),
            "latency_s": (end - r["created_at"]).total_seconds()})

    def _series(rows):
        vals = sorted(float(r["latency_s"]) for r in rows if r["latency_s"] is not None)
        over = [{"outbox_id": int(r["outbox_id"]),
                 "latency_s": round(float(r["latency_s"]), 3)}
                for r in rows
                if r["latency_s"] is not None and float(r["latency_s"]) > 60]
        return {"count": len(vals),
                "p50_s": _percentile(vals, 0.50),
                "p95_s": _percentile(vals, 0.95),
                "max_s": round(max(vals), 3) if vals else None,
                "over_60s": over[:50]}

    ok_series = _series(ok_rows)
    fail_series = _series(fail_series_rows)
    return {
        "generated_at": _now_iso(),
        "time_range": {"note": "全量累计"},
        "success_merged": ok_series,
        "failed": fail_series,
        "note": "耗时 = 任务入队(created_at)→Worker 完成出队(sent_at)，含 ≤5s "
                "轮询等待，非纯计算耗时；failed 的 sent_at 实测可为 NULL"
                "（最终失败时 Worker 未写），此时以 payload 内 failed_at 为"
                "终态时刻；failed 单独序列展示不混入成功耗时分布",
        "empty": not ok_rows and not fail_rows,
    }


# -------------------------------------------------- 14. system/worker-throughput

@router.get("/system/worker-throughput")
def system_worker_throughput(
        admin: dict = Depends(require_admin),
        granularity: str = Query("hour")):
    if granularity not in ("hour", "day"):
        raise HTTPException(status_code=400,
                            detail="参数 granularity 仅支持 hour | day")
    fmt = "%Y-%m-%d %H:00" if granularity == "hour" else "%Y-%m-%d"
    with _cur() as cur:
        rows = _all(cur, "SELECT DATE_FORMAT(sent_at, %s) AS bucket, COUNT(*) AS c "
                         "FROM t_event_outbox WHERE sent_at IS NOT NULL "
                         "GROUP BY bucket ORDER BY bucket", (fmt,))
        by_status = _all(cur, "SELECT DATE_FORMAT(sent_at, %s) AS bucket, status, "
                              "COUNT(*) AS c FROM t_event_outbox "
                              "WHERE sent_at IS NOT NULL "
                              "GROUP BY bucket, status", (fmt,))
        last_sent = _one(cur, "SELECT MAX(sent_at) AS m FROM t_event_outbox "
                              "WHERE sent_at IS NOT NULL")["m"]
    series = {}
    for r in by_status:
        b = r["bucket"]
        series.setdefault(b, {})[r["status"]] = int(r["c"])
    return {
        "generated_at": _now_iso(),
        "granularity": granularity,
        "time_range": {"note": "有完成时间(sent_at)的任务全量"},
        "throughput": {r["bucket"]: int(r["c"]) for r in rows},
        "by_status": series,
        "total_processed": sum(int(r["c"]) for r in rows),
        "last_sent_at": _plain(last_sent),
        "note": "吞吐 = Worker 处理事件数（含 merged，Worker 确实处理了它们），"
                "≠生成批次数；无心跳字段，不提供存活判断",
        "empty": not rows,
    }


# ---------------------------------------------------- 15. system/task-failures

@router.get("/system/task-failures")
def system_task_failures(admin: dict = Depends(require_admin)):
    with _cur() as cur:
        rows = _all(cur, "SELECT outbox_id, event_id, retry_count, sent_at, "
                         "JSON_UNQUOTE(JSON_EXTRACT(payload_json, '$.error')) "
                         "AS error, "
                         "JSON_UNQUOTE(JSON_EXTRACT(payload_json, '$.failed_at')) "
                         "AS failed_at "
                         "FROM t_event_outbox WHERE status='failed' "
                         "ORDER BY sent_at DESC LIMIT 100")
    items = []
    type_counts = {}
    for r in rows:
        err = r["error"] or ""
        err_type = err.split(":", 1)[0].strip() if err else "unknown"
        type_counts[err_type] = type_counts.get(err_type, 0) + 1
        items.append({
            "outbox_id": int(r["outbox_id"]),
            "event_id": _plain(r["event_id"]),
            "retry_count": int(r["retry_count"] or 0),
            "error_type": err_type,
            "error": err[:200],
            "failed_at": _plain(r["failed_at"]),
            "sent_at": _plain(r["sent_at"]),
        })
    return {
        "generated_at": _now_iso(),
        "time_range": {"note": "status='failed' 全量（明细 limit 100）"},
        "failed_total": len(items),
        "error_type_counts": type_counts or None,
        "items": items,
        "payload_note": "不返回 payload_json 原文（内含任务参数），仅返回脱敏"
                        "白名单字段；error 服务端二次截断 ≤200 字符",
        "empty": not rows,
    }
