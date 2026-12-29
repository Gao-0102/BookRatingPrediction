"""P4-5 用户行为采集与兴趣状态接口（行为驱动的动态推荐闭环 · 入口侧）。

设计原则：
- API 只做：事件接收（幂等）+ 兴趣状态更新 + Outbox 任务触发，
  不执行任何模型计算（动态推荐由独立 Worker 完成）。
- 事件写入、兴趣更新、Outbox 任务记录在**同一事务**内完成，
  避免"行为已写入但任务永久丢失"。
- event_id 为主键幂等：重复提交返回 duplicate=true，不重复写、不重复累积兴趣。
- ID 空间严格隔离：user_id_type ∈ {bx_user_id, platform_user_id}；
  book_id_type 仅支持 bx_book_id（图书主数据为 BX 图书，不做自动 ID 转换）。
- 认证边界：当前项目未实现登录认证（P4-6 计划项），本接口为**预留认证接入位**的
  内部接口：bx_user_id 仅接受数字串（BX User-ID 为数字），platform_user_id 必须
  已在 t_platform_user 注册。禁止凭用户名/邮箱猜测 BX 映射。

兴趣状态模型（t_user_interest，每用户一行聚合）：
- interest_source='behavior_events'（与 P2 静态画像空间区分）；
- top_interest_json = {"book_weights": {bx_book_id: 权重}, "counters": {...}}；
- 权重语义：favorite +1.5（unfavorite 等量撤销）、rating 8–10 正向
  +(rating-5)/5、rating ≤4 负向 -(5-rating)/5、view +0.3、
  click_recommendation +0.2、search 按文本匹配图书（P4-5 修复项）：
  在 bx_books_clean 书名/作者上做确定性 LOCATE 匹配，isbn 经
  book_id_isbn_map.csv 反查 bx_book_id；全题名相等 0.6 > 题名包含 0.5
  > 题名词元包含 0.3 > 作者包含 0.2，每书取最高权重，最多 5 本；
  匹配不到图书的搜索仅计数（语义向量由 Worker 侧对有向量的书生效）；
- state_version 每次应用事件后 +1，用于任务幂等与旧任务失效判断。
"""
import json
import re
import uuid
from datetime import datetime, timezone

import pymysql
import pymysql.cursors
from fastapi import APIRouter, HTTPException

from .db import connect
from .recommendations import _book_map

router = APIRouter(prefix="/api", tags=["events"])

ALLOWED_EVENT_TYPES = ("view", "rating", "favorite", "unfavorite",
                       "search", "click_recommendation")
ALLOWED_USER_ID_TYPES = ("bx_user_id", "platform_user_id")
BX_USER_ID_RE = re.compile(r"^\d{1,20}$")

ALLOWED_SOURCES = ("web", "api")  # historical_replay/import 为离线导入专用，不走此接口

# 兴趣权重（与模块 docstring 一致；调整需同步 Worker 侧口径说明）
WEIGHT_FAVORITE = 1.5
WEIGHT_VIEW = 0.3
WEIGHT_CLICK = 0.2
RATING_MAX = 10  # Book-Crossing 显式评分范围 1–10

# search 文本→图书映射（P4-5 修复项：确定性 LIKE 匹配，不依赖向量模型）
SEARCH_MAX_QUERY_LEN = 200
SEARCH_MIN_QUERY_LEN = 2
SEARCH_MAX_MATCHES = 5
SEARCH_W_EXACT_TITLE = 0.6
SEARCH_W_TITLE_CONTAIN = 0.5
SEARCH_W_TOKEN_TITLE = 0.3
SEARCH_W_AUTHOR = 0.2


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/events")
def post_event(event: dict):
    """接收用户行为事件（幂等），同事务更新兴趣并登记推荐更新任务。"""
    event_id = (event.get("event_id") or "").strip()
    user_id = str(event.get("user_id") or "").strip()
    user_id_type = (event.get("user_id_type") or "").strip()
    event_type = (event.get("event_type") or "").strip()
    book_id = (event.get("book_id") or "").strip() or None
    book_id_type = (event.get("book_id_type") or "").strip() or None
    source = (event.get("source") or "").strip() or "api"
    if source not in ALLOWED_SOURCES:
        raise HTTPException(400, f"source 不合法：{source}，允许值：{list(ALLOWED_SOURCES)}")
    session_id = (event.get("session_id") or "").strip() or None
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}

    # ---- 参数校验（明确错误，不泄漏堆栈）----
    if not event_id or len(event_id) > 48:
        raise HTTPException(400, "event_id 必填且长度不超过 48")
    if not user_id or len(user_id) > 64:
        raise HTTPException(400, "user_id 必填且长度不超过 64")
    if user_id_type not in ALLOWED_USER_ID_TYPES:
        raise HTTPException(400, f"user_id_type 不合法：{user_id_type}，"
                                 f"允许值：{list(ALLOWED_USER_ID_TYPES)}")
    if event_type not in ALLOWED_EVENT_TYPES:
        raise HTTPException(400, f"event_type 不合法：{event_type}，"
                                 f"允许值：{list(ALLOWED_EVENT_TYPES)}")
    if user_id_type == "bx_user_id" and not BX_USER_ID_RE.match(user_id):
        raise HTTPException(400, "bx_user_id 仅接受数字用户标识（BX User-ID 为数字）")

    event_time = _parse_event_time(event.get("event_time"))

    # 评分合法性
    rating = None
    if event_type == "rating":
        rating = payload.get("rating")
        if not isinstance(rating, int) or isinstance(rating, bool) \
                or not (1 <= rating <= RATING_MAX):
            raise HTTPException(400, f"rating 必须为 1–{RATING_MAX} 的整数")

    # 图书相关事件必须带 bx_book_id
    if event_type in ("view", "rating", "favorite", "unfavorite",
                      "click_recommendation"):
        if not book_id:
            raise HTTPException(400, f"事件类型 {event_type} 必须提供 book_id")
        if book_id_type != "bx_book_id":
            raise HTTPException(400, "book_id_type 仅支持 bx_book_id（不做 ISBN 自动转换）")
        if book_id not in _book_map():
            raise HTTPException(404, f"图书不存在：bx_book_id={book_id}")
    elif book_id is not None and book_id_type != "bx_book_id":
        raise HTTPException(400, "book_id_type 仅支持 bx_book_id")

    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        # 平台用户必须真实存在（BX 用户为数据集历史用户，不做存在性猜测映射）
        if user_id_type == "platform_user_id":
            cur.execute("SELECT status FROM t_platform_user "
                        "WHERE platform_user_id=%s", (user_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(404, f"平台用户不存在：{user_id}")
            if row["status"] != "active":
                raise HTTPException(403, f"平台用户状态非 active：{user_id}")

        # ---- 事件写入（主键幂等；received → 同事务应用兴趣后置 processed）----
        cur.execute(
            "INSERT INTO t_behavior_event "
            "(event_id, user_id, user_id_type, session_id, event_type, "
            " book_id, book_id_type, event_time, received_at, source, "
            " payload_json, processed_status, created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'received',%s) "
            "ON DUPLICATE KEY UPDATE event_id=event_id",
            (event_id, user_id, user_id_type, session_id, event_type,
             book_id, book_id_type, event_time, _now(), source,
             json.dumps(payload, ensure_ascii=False), _now()))
        if cur.rowcount == 0:
            conn.commit()
            return {"event_id": event_id, "accepted": False,
                    "duplicate": True,
                    "note": "同一 event_id 已提交过，不重复生效"}

        # ---- 兴趣状态更新 + Outbox 任务（同一事务，行为与任务不脱节）----
        query = payload.get("query") if isinstance(payload.get("query"), str) else None
        new_version = _apply_interest(cur, user_id, user_id_type,
                                      event_type, book_id, rating,
                                      event_id, event_time, query=query)
        cur.execute(
            "INSERT INTO t_event_outbox "
            "(event_id, topic, payload_json, status, retry_count, created_at) "
            "VALUES (%s,'recommendation-update',%s,'pending',0,%s) "
            "ON DUPLICATE KEY UPDATE event_id=event_id",
            (event_id,
             json.dumps({"user_id": user_id, "user_id_type": user_id_type,
                         "event_id": event_id, "event_type": event_type,
                         "book_id": book_id, "source": source,
                         "test": bool(payload.get("test")),
                         "interest_state_version": new_version},
                        ensure_ascii=False), _now()))
        cur.execute(
            "UPDATE t_behavior_event SET processed_status='processed', "
            "processing_note='interest updated + outbox task created' "
            "WHERE event_id=%s", (event_id,))
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except pymysql.err.MySQLError as e:
        conn.rollback()
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()

    return {"event_id": event_id, "accepted": True, "duplicate": False,
            "interest_state_version": new_version,
            "task_request_id": f"rec_{event_id}",
            "note": "推荐更新任务已登记，由独立 Worker 异步生成"}


@router.get("/users/{user_id}/interest")
def user_interest(user_id: str, user_id_type: str = "bx_user_id"):
    """用户兴趣状态（按 ID 类型隔离，不做 BX/平台自动映射）。"""
    if user_id_type not in ALLOWED_USER_ID_TYPES:
        raise HTTPException(400, f"user_id_type 不合法：{user_id_type}")
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT user_id, user_id_type, interest_source, state_version, "
            "       profile_status, last_event_id, last_event_time, "
            "       last_recalculated_at, top_interest_json, updated_at "
            "FROM t_user_interest WHERE user_id=%s AND user_id_type=%s",
            (user_id, user_id_type))
        row = cur.fetchone()
    except pymysql.err.MySQLError as e:
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "该用户暂无兴趣状态")
    row["top_interest"] = json.loads(row["top_interest_json"]) \
        if row["top_interest_json"] else None
    row["top_interest_json"] = None
    return row


@router.get("/recommendation-tasks/{request_id}")
def recommendation_task(request_id: str):
    """推荐更新任务状态：优先按批次 request_id，其次按触发事件 id 查询。"""
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT batch_id, request_id, model_id, model_version, "
            "       user_id, user_id_type, recommendation_status, "
            "       generated_at, item_count, user_count, top_k, "
            "       error_code, error_message "
            "FROM t_rec_batch WHERE request_id=%s", (request_id,))
        batch = cur.fetchone()
        out = {"request_id": request_id, "task_status": None,
               "batch_id": None, "model_id": None, "error": None}
        if batch:
            out.update({
                "task_status": {"generating": "processing",
                                "ready": "success",
                                "failed": "failed"}[
                                    batch["recommendation_status"]],
                "batch_id": batch["batch_id"],
                "model_id": batch["model_id"],
                "model_version": batch["model_version"],
                "user_id": batch["user_id"],
                "user_id_type": batch["user_id_type"],
                "recommendation_status": batch["recommendation_status"],
                "generated_at": batch["generated_at"],
                "item_count": batch["item_count"],
                "error": (batch["error_code"] or "") + " "
                         + (batch["error_message"] or "") if batch["error_code"] else None,
            })
        else:
            cur.execute(
                "SELECT event_id, status, payload_json, retry_count, "
                "       created_at, sent_at FROM t_event_outbox "
                "WHERE event_id=%s OR event_id=%s",
                (request_id, request_id[4:] if request_id.startswith("rec_")
                 else request_id))
            t = cur.fetchone()
            if not t:
                raise HTTPException(404, "任务不存在")
            payload = json.loads(t["payload_json"] or "{}")
            out["task_status"] = t["status"]
            out["retry_count"] = t["retry_count"]
            out["created_at"] = t["created_at"]
            out["user_id"] = payload.get("user_id")
            out["user_id_type"] = payload.get("user_id_type")
            if payload.get("merged_into"):
                out["merged_into"] = payload["merged_into"]
            if payload.get("error"):
                out["error"] = payload["error"]
    except HTTPException:
        raise
    except pymysql.err.MySQLError as e:
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()
    return out


# ---------------------------------------------------------------- search 映射

_ISBN_TO_BID = None


def _isbn_to_bid_map() -> dict:
    """isbn → bx_book_id 反查表（由 book_id_isbn_map.csv 构建，isbn 冲突时取数值最小 bid，确定性）。"""
    global _ISBN_TO_BID
    if _ISBN_TO_BID is None:
        rev = {}
        for bid, isbn in _book_map().items():
            cur_bid = rev.get(isbn)
            if cur_bid is None or int(bid) < int(cur_bid):
                rev[isbn] = bid
        _ISBN_TO_BID = rev
    return _ISBN_TO_BID


def _match_books_for_search(cur, query: str):
    """search 文本 → 图书映射（确定性，不依赖向量模型）。

    在 bx_books_clean 书名/作者上做大小写不敏感匹配
    （LOCATE/LOWER 实现，规避 LIKE 通配符转义与 sql_mode 差异）；
    每书取最高匹配权重：全题名相等 0.6 > 题名包含 0.5 > 题名词元包含 0.3
    > 作者包含 0.2；按 (权重降序, isbn 升序) 取前 5 本；
    isbn 反查不到 bx_book_id 的图书跳过（无法表达为行为事件 book_id）。
    返回 [{book_id, isbn, title, weight}]；无匹配返回 []。
    """
    q = (query or "").strip()[:SEARCH_MAX_QUERY_LEN]
    if len(q) < SEARCH_MIN_QUERY_LEN:
        return []
    q_lower = q.lower()
    best = {}  # isbn -> (weight, title)

    def _collect(sql, args, w):
        cur.execute(sql, args)
        for row in cur.fetchall():
            # 兼容普通元组游标与 DictCursor（post_event 事务使用 DictCursor）
            if isinstance(row, dict):
                isbn, title = row["isbn"], row["title"]
            else:
                isbn, title = row[0], row[1]
            if isbn not in best or w > best[isbn][0]:
                best[isbn] = (w, title)

    # 1) 全题名相等（大小写不敏感）
    _collect("SELECT isbn, title FROM bx_books_clean WHERE LOWER(title)=%s "
             "ORDER BY isbn LIMIT %s", (q_lower, SEARCH_MAX_MATCHES * 2),
             SEARCH_W_EXACT_TITLE)
    # 2) 题名包含
    if len(best) < SEARCH_MAX_MATCHES:
        _collect("SELECT isbn, title FROM bx_books_clean "
                 "WHERE LOCATE(%s, LOWER(title))>0 ORDER BY isbn LIMIT 20",
                 (q_lower,), SEARCH_W_TITLE_CONTAIN)
    # 3) 题名词元包含（>=3 字符的词元，按字典序确定性遍历）
    tokens = sorted({t for t in re.split(r"[^0-9A-Za-z\u4e00-\u9fff]+", q_lower)
                     if len(t) >= 3})
    if len(best) < SEARCH_MAX_MATCHES:
        for tok in tokens[:5]:
            _collect("SELECT isbn, title FROM bx_books_clean "
                     "WHERE LOCATE(%s, LOWER(title))>0 ORDER BY isbn LIMIT 10",
                     (tok,), SEARCH_W_TOKEN_TITLE)
            if len({b for b, (w, _t) in best.items() if w >= SEARCH_W_TOKEN_TITLE}) \
                    >= SEARCH_MAX_MATCHES:
                break
    # 4) 作者包含
    if len(best) < SEARCH_MAX_MATCHES:
        _collect("SELECT isbn, title FROM bx_books_clean "
                 "WHERE LOCATE(%s, LOWER(author))>0 ORDER BY isbn LIMIT 10",
                 (q_lower,), SEARCH_W_AUTHOR)

    rev = _isbn_to_bid_map()
    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], kv[0]))
    out = []
    for isbn, (w, title) in ranked:
        bid = rev.get(isbn)
        if bid:
            out.append({"book_id": bid, "isbn": isbn,
                        "title": title[:120], "weight": w})
        if len(out) >= SEARCH_MAX_MATCHES:
            break
    return out


# ---------------------------------------------------------------- 兴趣更新


def _apply_interest(cur, user_id, user_id_type, event_type, book_id,
                    rating, event_id, event_time, query=None) -> int:
    """同事务内更新用户兴趣聚合状态；返回新 state_version。

    book_weights 聚合权重（可由行为事件表重建）：
    favorite/unfavorite 成对撤销；rating 8–10 正向、≤4 负向；view/click 轻量。
    """
    cur.execute(
        "SELECT state_version, top_interest_json FROM t_user_interest "
        "WHERE user_id=%s AND user_id_type=%s FOR UPDATE",
        (user_id, user_id_type))
    row = cur.fetchone()
    if row:
        state = json.loads(row["top_interest_json"] or "{}")
        version = row["state_version"]
    else:
        state, version = {}, 0
    weights = state.setdefault("book_weights", {})
    counters = state.setdefault("counters", {})
    counters[event_type] = counters.get(event_type, 0) + 1

    if event_type == "favorite":
        weights[book_id] = round(weights.get(book_id, 0.0) + WEIGHT_FAVORITE, 4)
    elif event_type == "unfavorite":
        weights[book_id] = round(weights.get(book_id, 0.0) - WEIGHT_FAVORITE, 4)
    elif event_type == "view":
        weights[book_id] = round(weights.get(book_id, 0.0) + WEIGHT_VIEW, 4)
    elif event_type == "click_recommendation":
        weights[book_id] = round(weights.get(book_id, 0.0) + WEIGHT_CLICK, 4)
    elif event_type == "rating":
        if rating >= 8:
            delta = (rating - 5) / 5.0          # +0.6 ~ +1.0
        elif rating <= 4:
            delta = -(5 - rating) / 5.0         # -0.2 ~ -0.8
        else:
            delta = 0.0                          # 5–7 中性，仅计数
        weights[book_id] = round(weights.get(book_id, 0.0) + delta, 4)
    elif event_type == "search":
        # P4-5 修复项：search 文本映射为图书兴趣（无匹配仅计数）
        matches = _match_books_for_search(cur, query) if query else []
        for m in matches:
            weights[m["book_id"]] = round(
                weights.get(m["book_id"], 0.0) + m["weight"], 4)
        state["last_search"] = {
            "query": (query or "")[:100], "event_id": event_id,
            "matched_count": len(matches),
            "matched": [{"book_id": m["book_id"], "title": m["title"],
                         "weight": m["weight"]} for m in matches]}

    # 清理归零项，保留非零（含负权）信号
    state["book_weights"] = {k: v for k, v in weights.items() if v != 0}
    state["counters"] = counters
    new_version = version + 1
    cur.execute(
        """
        INSERT INTO t_user_interest
        (user_id, user_id_type, interest_source, state_version,
         last_event_id, last_event_time, is_dirty, top_interest_json,
         updated_at, created_at)
        VALUES (%s,%s,'behavior_events',%s,%s,%s,1,%s,%s,%s)
        ON DUPLICATE KEY UPDATE
          state_version=VALUES(state_version), last_event_id=VALUES(last_event_id),
          last_event_time=VALUES(last_event_time), is_dirty=1,
          top_interest_json=VALUES(top_interest_json), updated_at=VALUES(updated_at)
        """,
        (user_id, user_id_type, new_version, event_id, event_time,
         json.dumps(state, ensure_ascii=False), _now(), _now()))
    return new_version


def _parse_event_time(raw) -> datetime:
    if not raw:
        return _now()
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        raise HTTPException(400, "event_time 格式不合法（需 ISO 8601）")
