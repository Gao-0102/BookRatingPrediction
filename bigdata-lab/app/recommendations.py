"""P4-4 只读推荐查询接口（阶段七 P4）。

设计原则（与 app/api.py 既有原则一致）：
- API 只查表，不跑模型：读取 P4-3 写入 t_rec_batch / t_rec_item / t_rec_reason
  的已生成推荐批次，不重新计算分数、不生成新推荐结果。
- ID 空间严格隔离：bx_user_id 与 platform_user_id 不互通；
  bx_book_id 通过 unified_books.csv 映射关联 ISBN（仅用于复用既有书目展示），
  不做自动 ID 转换，不将 BX 用户写入平台字段。
- 自动排除已读图书的前提条件已按 P4-4 要求核实：
  bx_user_id 与 bx_ratings_clean.user_id 为同一 ID 空间（抽样 510/510 对命中），
  bx_book_id -> isbn 映射可靠（语义批次图书 500/500 关联成功）。
  该过滤为可选参数（exclude_read，默认关闭），过滤后保留原 rank，可能不足 top_k。

模型状态说明：本接口提供的是"已生成批次的查询服务"。
t_model_registry 中 online_usable=0 的模型不代表具备在线推理能力，
validated 仅代表离线验证标准，与在线可用无关。
"""
import csv
import json
import os
import pymysql
import pymysql.cursors
import threading

from fastapi import APIRouter, HTTPException, Query

from .db import connect

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])

VALID_USER_ID_TYPES = ("bx_user_id", "platform_user_id")

# bx_book_id -> isbn（复用既有书目服务所需的只读映射，懒加载 + 缓存）
# 容器内路径为 /lab/data/...（bigdata-lab 挂载为 /lab）；
# 若映射文件缺失则降级为空映射，仅省略 isbn/标题/作者，不影响推荐返回。
_BOOK_MAP_LOCK = threading.Lock()
_BOOK_MAP: dict | None = None
_BOOK_MAP_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "book_id_isbn_map.csv")


def _book_map() -> dict:
    global _BOOK_MAP
    if _BOOK_MAP is None:
        with _BOOK_MAP_LOCK:
            if _BOOK_MAP is None:
                mapping = {}
                try:
                    with open(_BOOK_MAP_PATH, encoding="utf-8") as f:
                        for row in csv.DictReader(f):
                            mapping[row["bx_book_id"]] = row["isbn"]
                except FileNotFoundError:
                    pass
                _BOOK_MAP = mapping
    return _BOOK_MAP


@router.get("/models")
def list_models():
    """具有可查询（ready）推荐批次的模型列表。"""
    rows = _fetch_all(
        "SELECT r.model_id, r.model_name, r.task_type, r.model_status, "
        "       r.version, r.online_usable, b.ready_batches, b.item_total "
        "FROM t_model_registry r "
        "JOIN (SELECT model_id, COUNT(*) ready_batches, "
        "             COALESCE(SUM(item_count),0) item_total "
        "      FROM t_rec_batch WHERE recommendation_status='ready' "
        "      GROUP BY model_id) b ON b.model_id = r.model_id "
        "ORDER BY r.model_id")
    return {"models": [_model_row(x) for x in rows]}


@router.get("/models/{model_id}")
def model_detail(model_id: str):
    """模型登记详情与当前可查询批次（online_usable=0 不代表在线推理可用）。"""
    m = _fetch_one(
        "SELECT model_id, version, model_name, model_family, task_type, "
        "       model_status, training_status, evaluation_status, "
        "       inference_status, offline_usable, online_usable, notes, "
        "       extra_json "
        "FROM t_model_registry WHERE model_id=%s", (model_id,))
    if not m:
        raise HTTPException(404, f"模型未登记：{model_id}")
    batches = _fetch_all(
        "SELECT batch_id, model_id, model_version, recommendation_status, "
        "       user_id_type, item_count, user_count, top_k, candidate_source, "
        "       generated_at, source_data_version "
        "FROM t_rec_batch WHERE model_id=%s AND recommendation_status='ready' "
        "ORDER BY generated_at DESC", (model_id,))
    d = _model_row(m)
    d["notes"] = m["notes"]
    d["extra_json"] = json.loads(m["extra_json"]) if m["extra_json"] else None
    d["online_usable"] = int(m["online_usable"])
    d["serving_mode"] = "已生成批次查询（非在线推理）" if d["online_usable"] else "仅离线批次查询，不具备在线推理能力"
    d["ready_batches"] = [_batch_row(x) for x in batches]
    return d


@router.get("/batches")
def list_batches(model_id: str | None = None):
    """可用（ready）推荐批次列表，可按模型筛选。"""
    where, args = "WHERE recommendation_status='ready'", ()
    if model_id:
        where, args = where + " AND model_id=%s", (model_id,)
    rows = _fetch_all(
        "SELECT batch_id, model_id, model_version, user_id_type, top_k, "
        "       item_count, user_count, candidate_source, generated_at, "
        "       source_data_version "
        "FROM t_rec_batch " + where + " ORDER BY generated_at DESC", args)
    return {"batches": [_batch_row(x) for x in rows]}


@router.get("/batches/{batch_id}")
def batch_detail(batch_id: str):
    """批次元信息、模型信息与生成配置。"""
    b = _fetch_one(
        "SELECT batch_id, model_id, model_version, user_id_type, "
        "       recommendation_status, item_count, user_count, top_k, "
        "       candidate_source, recommendation_type, generated_at, "
        "       source_data_version, generation_config_json "
        "FROM t_rec_batch WHERE batch_id=%s", (batch_id,))
    if not b:
        raise HTTPException(404, f"批次不存在：{batch_id}")
    out = _batch_row(b)
    m = _fetch_one(
        "SELECT model_name, task_type, model_status, online_usable "
        "FROM t_model_registry WHERE model_id=%s", (b["model_id"],))
    if m:
        out["model_name"] = m["model_name"]
        out["task_type"] = m["task_type"]
        out["model_status"] = m["model_status"]
    out["generation_config"] = json.loads(
        b["generation_config_json"]) if b["generation_config_json"] else None
    out["online_usable"] = int(m["online_usable"]) if m else 0
    return out


@router.get("")
def recommendations(
    user_id: str,
    user_id_type: str = Query("bx_user_id"),
    batch_id: str | None = None,
    model_id: str | None = None,
    top_k: int = Query(20, ge=1, le=100),
    exclude_book_ids: str | None = None,
    exclude_read: bool = False,
):
    """查询某用户在指定/最新批次中的推荐结果（只读，保留原始 rank 与分数）。

    - user_id_type 必须与批次匹配；platform_user_id 当前无可用批次，明确返回。
    - exclude_book_ids：逗号分隔的 bx_book_id 显式排除。
    - exclude_read：排除该用户在 bx_ratings_clean 中已评分图书（默认关闭）。
    - 过滤后保留原始 rank，不重排，因此返回可能不足 top_k（已在响应中标注）。
    """
    if user_id_type not in VALID_USER_ID_TYPES:
        raise HTTPException(400, f"user_id_type 不合法：{user_id_type}，"
                                 f"允许值：{list(VALID_USER_ID_TYPES)}")
    if not user_id.strip():
        raise HTTPException(400, "user_id 不能为空")

    batch = _resolve_batch(user_id_type, user_id, batch_id, model_id)
    if batch is None:
        raise HTTPException(
            404, f"该用户类型暂无可用推荐批次：{user_id_type}"
                 if not (batch_id or model_id) else
                 "指定的批次或模型不存在、未完成或与用户类型不匹配")

    exclude = set()
    if exclude_book_ids:
        exclude = {x.strip() for x in exclude_book_ids.split(",") if x.strip()}
        if not exclude:
            raise HTTPException(400, "exclude_book_ids 格式不合法")

    items = _fetch_all(
        "SELECT i.book_id, i.rank_no, i.source_rank, i.score, i.score_type, "
        "       i.is_fallback, i.fallback_reason, i.candidate_source, "
        "       r.reason_code, r.reason_text, r.evidence_json "
        "FROM t_rec_item i "
        "LEFT JOIN t_rec_reason r ON r.rec_id = i.rec_id "
        "WHERE i.batch_id=%s AND i.user_id=%s AND i.user_id_type=%s "
        "ORDER BY i.rank_no LIMIT %s",
        (batch["batch_id"], user_id, user_id_type, top_k))
    if not items:
        any_row = _fetch_one(
            "SELECT 1 FROM t_rec_item WHERE user_id=%s AND user_id_type=%s "
            "LIMIT 1", (user_id, user_id_type))
        if any_row:
            raise HTTPException(
                404, "该用户在其他批次有推荐记录，但指定批次中无该用户结果")
        raise HTTPException(404, "用户不存在或没有推荐记录")

    # 显式排除 + 可选的已读排除（映射已核实；不重排，保留原 rank）
    if exclude:
        items = [x for x in items if x["book_id"] not in exclude]
    if exclude_read:
        read_isbns = _user_read_isbns(user_id)
        mapping = _book_map()
        items = [x for x in items
                 if mapping.get(x["book_id"]) not in read_isbns]

    mapping = _book_map()
    items = [_item_row(x, mapping) for x in items]
    _attach_book_info(items)
    return {
        "batch_id": batch["batch_id"],
        "model_id": batch["model_id"],
        "model_version": batch["model_version"],
        "user_id": user_id,
        "user_id_type": user_id_type,
        "book_id_type": "bx_book_id",
        "filtered": bool(exclude) or exclude_read,
        "may_return_fewer_than_top_k": bool(exclude) or exclude_read,
        "items": items,
    }


# ---------------------------------------------------------------- 内部工具


def _model_row(x) -> dict:
    return {
        "model_id": x["model_id"],
        "version": x["version"],
        "model_name": x["model_name"],
        "task_type": x["task_type"],
        "status": x["model_status"],
        "online_usable": int(x["online_usable"]),
        "ready_batch_count": x.get("ready_batches"),
        "total_items": x.get("item_total"),
    }


def _batch_row(x) -> dict:
    return {
        "batch_id": x["batch_id"],
        "model_id": x["model_id"],
        "model_version": x["model_version"],
        "status": x["recommendation_status"],
        "user_id_type": x["user_id_type"],
        "book_id_type": "bx_book_id",
        "top_k": x["top_k"],
        "item_count": x["item_count"],
        "user_count": x["user_count"],
        "candidate_source": x["candidate_source"],
        "generated_at": _plain(x["generated_at"]),
        "source_data_version": x["source_data_version"],
    }


def _item_row(x, mapping=None) -> dict:
    out = {
        "bx_book_id": x["book_id"],
        "book_id_type": "bx_book_id",
        "rank": x["rank_no"],
        "source_rank": x["source_rank"],
        "score": _plain(x["score"]),
        "score_type": x["score_type"],
        "is_fallback": int(x["is_fallback"]),
        "candidate_source": x["candidate_source"],
        "reason_code": x["reason_code"],
        "reason_text": x["reason_text"],
        "reason_metadata": json.loads(x["evidence_json"]) if x["evidence_json"] else None,
    }
    isbn = mapping.get(x["book_id"]) if mapping else None
    if isbn:
        out["isbn"] = isbn
    return out


def _resolve_batch(user_id_type: str, user_id: str,
                   batch_id: str | None, model_id: str | None):
    """按类型解析批次：显式 batch_id 优先（校验 ready 与类型匹配），
    否则取该用户类型最新 ready 批次（可按 model_id 过滤）。"""
    if batch_id:
        b = _fetch_one(
            "SELECT batch_id, model_id, model_version, user_id_type, "
            "       recommendation_status FROM t_rec_batch WHERE batch_id=%s",
            (batch_id,))
        if not b or b["recommendation_status"] != "ready" \
                or b["user_id_type"] != user_id_type \
                or (model_id and b["model_id"] != model_id):
            return None
        return b
    where, args = ("WHERE recommendation_status='ready' AND user_id_type=%s "
                   "AND EXISTS (SELECT 1 FROM t_rec_item i WHERE "
                   "i.batch_id=t_rec_batch.batch_id AND i.user_id=%s LIMIT 1)",
                   (user_id_type, user_id))
    if model_id:
        where, args = (where + " AND model_id=%s", (user_id_type, user_id, model_id))
    row = _fetch_one(
        "SELECT batch_id, model_id, model_version, user_id_type, "
        "       recommendation_status FROM t_rec_batch " + where +
        " ORDER BY generated_at DESC LIMIT 1", args)
    if row is not None:
        # 明确的最新批次选择规则：优先"包含该用户"的最新 ready 批次
        # （generated_at 降序，非 batch_id 字符串序）
        return row
    # 该用户无任何批次结果时回退到该类型最新 ready 批次（由上层给出明确 404）
    where2, args2 = ("WHERE recommendation_status='ready' AND user_id_type=%s",
                     (user_id_type,))
    if model_id:
        where2, args2 = (where2 + " AND model_id=%s", (user_id_type, model_id))
    return _fetch_one(
        "SELECT batch_id, model_id, model_version, user_id_type, "
        "       recommendation_status FROM t_rec_batch " + where2 +
        " ORDER BY generated_at DESC LIMIT 1", args2)


def _user_read_isbns(user_id: str) -> set:
    rows = _fetch_all(
        "SELECT isbn FROM bx_ratings_clean WHERE user_id=%s", (user_id,))
    return {r["isbn"] for r in rows}


def _attach_book_info(items: list):
    """复用既有书目数据（bx_books_clean）补充标题/作者；失败不阻断推荐返回。"""
    isbns = {x.get("isbn") for x in items if x.get("isbn")}
    if not isbns:
        return
    ph = ",".join(["%s"] * len(isbns))
    try:
        rows = _fetch_all(
            "SELECT isbn, title, author FROM bx_books_clean "
            f"WHERE isbn IN ({ph})", tuple(isbns))
    except HTTPException:
        return
    info = {r["isbn"]: r for r in rows}
    for x in items:
        b = info.get(x.get("isbn"))
        if b:
            x["title"] = b["title"]
            x["author"] = b["author"]


def _plain(value):
    from decimal import Decimal
    import datetime
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat(sep=" ")
    return value


def _fetch_all(sql, args=()):
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        try:
            cur.execute(sql, args)
            return cur.fetchall()
        except pymysql.err.MySQLError:
            raise
        finally:
            cur.close()
    except pymysql.err.MySQLError as e:
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()


def _fetch_one(sql, args=()):
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        try:
            cur.execute(sql, args)
            return cur.fetchone()
        except pymysql.err.MySQLError:
            raise
        finally:
            cur.close()
    except pymysql.err.MySQLError as e:
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()
