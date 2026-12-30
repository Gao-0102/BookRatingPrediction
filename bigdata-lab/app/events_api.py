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

兴趣状态模型（P4-5.1 起）：
- t_user_interest（每用户一行聚合，interest_source='behavior_events'，
  与 P2 静态画像空间区分）：
  top_interest_json = {"book_weights": {bx_book_id: 权重}, "counters": {...}}；
- t_user_book_state（P4-5.1 新增状态表，每用户每书一行）：收藏/评分是
  "状态"而非"增量"——同一本书只按当前有效状态贡献一次权重：
  favorite_active=1 贡献 +1.5（重复 favorite 不重复累计；unfavorite 撤销；
  无有效收藏时重复 unfavorite 不产生负累计）；rating 按当前有效评分贡献
  （8–10 正向 +(r-5)/5、≤4 负向 -(5-r)/5、5–7 中性 0），改评分先撤销旧
  贡献再应用新贡献，同分重复提交不重复累计；
  状态变更与 t_user_interest 聚合更新在同一事务内完成；
- 乱序防护：状态事件以服务端接收顺序为权威顺序；event_time 仅用于
  迟到旧事件的 staleness 判断（早于该书当前生效事件时间的旧状态事件
  忽略不生效，不盲目相信客户端时间戳）；
- view +0.3、click_recommendation +0.2 保持增量；search 按文本匹配图书
  （P4-5 修复项）：在 bx_books_clean 书名/作者上做确定性 LOCATE 匹配，
  isbn 经 book_id_isbn_map.csv 反查 bx_book_id；全题名相等 0.6 > 题名包含
  0.5 > 题名词元包含 0.3 > 作者包含 0.2，每书取最高权重，最多 5 本；
- state_version 每次应用事件后 +1（FOR UPDATE 行锁串行化，不回退不漏增），
  用于任务幂等与旧任务失效判断。
"""
import json
import re
import uuid
from datetime import datetime, timezone

import pymysql
import pymysql.cursors
from fastapi import APIRouter, HTTPException, Request

from .db import connect
from .recommendations import _book_map
from .auth_api import (require_session_user, require_internal,
                       is_internal_request)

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
def post_event(event: dict, request: Request):
    """接收用户行为事件（幂等），同事务更新兴趣并登记推荐更新任务。

    P4-6 身份隔离：
    - user_id_type=platform_user_id：身份必须来自认证会话（Cookie），
      以会话身份为准；客户端传入的 user_id 仅作一致性校验（不一致拒绝）。
      未登录 → 401；参数指向其他平台用户 → 403。
    - user_id_type=bx_user_id：BX 历史用户行为仅限可信内部流程（需要
      X-Internal-Token 匹配 INTERNAL_API_TOKEN；本地遗留模式见 auth_api）。
    """
    event_id = (event.get("event_id") or "").strip()
    client_user_id = str(event.get("user_id") or "").strip()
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
    if len(client_user_id) > 64:
        raise HTTPException(400, "user_id 长度不超过 64")
    if user_id_type not in ALLOWED_USER_ID_TYPES:
        raise HTTPException(400, f"user_id_type 不合法：{user_id_type}，"
                                 f"允许值：{list(ALLOWED_USER_ID_TYPES)}")
    if event_type not in ALLOWED_EVENT_TYPES:
        raise HTTPException(400, f"event_type 不合法：{event_type}，"
                                 f"允许值：{list(ALLOWED_EVENT_TYPES)}")

    # ---- 身份裁决（先于一切写入）----
    if user_id_type == "platform_user_id":
        session_user = require_session_user(request)
        user_id = session_user["platform_user_id"]
        if client_user_id and client_user_id != user_id:
            raise HTTPException(403, "行为事件的 user_id 与登录身份不一致，已拒绝")
    else:  # bx_user_id：仅内部可信流程
        require_internal(request)
        if not client_user_id:
            raise HTTPException(400, "user_id 必填且长度不超过 64")
        user_id = client_user_id
        if not BX_USER_ID_RE.match(user_id):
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
        new_version, interest_note = _apply_interest(
            cur, user_id, user_id_type, event_type, book_id, rating,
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
            "processing_note=%s WHERE event_id=%s",
            (interest_note or "interest updated + outbox task created",
             event_id))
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
def user_interest(user_id: str, request: Request,
                  user_id_type: str = "bx_user_id"):
    """用户兴趣状态（按 ID 类型隔离，不做 BX/平台自动映射）。

    P4-6 身份隔离：platform_user_id 仅允许查询登录会话本人的兴趣状态；
    bx_user_id 仅限内部可信流程（X-Internal-Token）。
    """
    if user_id_type not in ALLOWED_USER_ID_TYPES:
        raise HTTPException(400, f"user_id_type 不合法：{user_id_type}")
    if user_id_type == "platform_user_id":
        session_user = require_session_user(request)
        if user_id != session_user["platform_user_id"]:
            raise HTTPException(403, "只能查询本人兴趣状态")
    else:
        require_internal(request)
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
    """推荐更新任务状态：优先按批次 request_id，其次按触发事件 id 查询。

    P4-5.1 merged 语义：被合并任务状态为 'merged'（不再伪装 success），
    响应含 merged_into、最终执行任务 request_id 及其 batch_id（未完成时为
    null）；多层合并沿链追溯至最终执行任务（链深保护防环）。
    """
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
            eid = request_id[4:] if request_id.startswith("rec_") else request_id
            cur.execute(
                "SELECT event_id, status, payload_json, retry_count, "
                "       created_at, sent_at FROM t_event_outbox "
                "WHERE event_id=%s OR event_id=%s", (request_id, eid))
            t = cur.fetchone()
            if not t:
                raise HTTPException(404, "任务不存在")
            payload = json.loads(t["payload_json"] or "{}")
            out["task_status"] = t["status"]
            out["retry_count"] = t["retry_count"]
            out["created_at"] = t["created_at"]
            out["user_id"] = payload.get("user_id")
            out["user_id_type"] = payload.get("user_id_type")
            if payload.get("error"):
                out["error"] = payload["error"]

            # ---- merged 链追溯（P4-5.1）----
            merged_into = payload.get("merged_into")
            if merged_into:
                out["merged_into"] = merged_into
                out["task_status"] = t["status"]  # 'merged'（历史 success 行如实返回）
                final_req = merged_into
                final_eid = final_req[4:] if final_req.startswith("rec_") else final_req
                for _depth in range(16):  # 链深保护（多层合并/防环）
                    cur.execute(
                        "SELECT event_id, status, payload_json FROM t_event_outbox "
                        "WHERE event_id=%s OR event_id=%s", (final_req, final_eid))
                    ft = cur.fetchone()
                    if not ft:
                        break
                    fpayload = json.loads(ft["payload_json"] or "{}")
                    nxt = fpayload.get("merged_into")
                    if nxt:
                        final_req = nxt
                        final_eid = final_req[4:] if final_req.startswith("rec_") else final_req
                        continue
                    out["final_request_id"] = "rec_" + ft["event_id"] \
                        if not ft["event_id"].startswith("rec_") else ft["event_id"]
                    out["final_task_status"] = ft["status"]
                    fbatch = fpayload.get("batch_id")
                    if not fbatch:
                        cur.execute(
                            "SELECT batch_id, recommendation_status FROM t_rec_batch "
                            "WHERE request_id=%s", (out["final_request_id"],))
                        fr = cur.fetchone()
                        if fr and fr["recommendation_status"] == "ready":
                            fbatch = fr["batch_id"]
                    out["final_batch_id"] = fbatch
                    break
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

    P4-5.1 状态型更新：
    - favorite/unfavorite/rating 为状态型，经 t_user_book_state 维护
      "当前有效状态"，重复/无状态变化的提交不重复累计贡献；
    - 并发安全：先 INSERT IGNORE 种子行，再 SELECT ... FOR UPDATE 行锁
      （t_user_interest 用户行 + t_user_book_state 书行），同用户事件串行；
    - 乱序防护：状态事件 event_time 早于该书最近生效状态事件时间 → 视为
      迟到旧事件，忽略（不覆盖新状态），仅记录 processing_note；
    - view/click/search 为增量型，保持原语义。
    """
    now = _now()
    # 1) 种子行（并发首事件安全）+ 用户级行锁（同用户事件串行化）。
    #    注意：种子必须用 ON DUPLICATE KEY UPDATE（无操作更新，直接取 X 锁），
    #    不能用 INSERT IGNORE——后者命中已存在行时持 S 锁，与随后的
    #    FOR UPDATE（X 锁）形成"持 S 等 X"升级死锁（P4-5.1 并发测试发现）。
    cur.execute(
        "INSERT INTO t_user_interest "
        "(user_id, user_id_type, interest_source, state_version, is_dirty, "
        " top_interest_json, updated_at, created_at) "
        "VALUES (%s,%s,'behavior_events',0,1,'{}',%s,%s) "
        "ON DUPLICATE KEY UPDATE user_id=user_id",
        (user_id, user_id_type, now, now))
    cur.execute(
        "SELECT state_version, top_interest_json FROM t_user_interest "
        "WHERE user_id=%s AND user_id_type=%s FOR UPDATE",
        (user_id, user_id_type))
    row = cur.fetchone()
    state = json.loads(row["top_interest_json"] or "{}") if row else {}
    version = int(row["state_version"]) if row else 0
    weights = state.setdefault("book_weights", {})
    counters = state.setdefault("counters", {})
    counters[event_type] = counters.get(event_type, 0) + 1
    note = None

    # 评分权重函数（与 Worker/评估口径一致）
    def _rating_delta(r):
        if r >= 8:
            return (r - 5) / 5.0          # +0.6 ~ +1.0
        if r <= 4:
            return -(5 - r) / 5.0         # -0.2 ~ -0.8
        return 0.0                         # 5–7 中性，仅占状态

    if event_type in ("favorite", "unfavorite", "rating"):
        # 2) 书级状态行（种子 + 行锁）——状态型事件据此判重、撤销、防乱序
        #    （同样使用 ODKU 无操作更新，避免 INSERT IGNORE 的 S 锁升级死锁）
        cur.execute(
            "INSERT INTO t_user_book_state "
            "(user_id, user_id_type, book_id, updated_at, created_at) "
            "VALUES (%s,%s,%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE book_id=book_id",
            (user_id, user_id_type, book_id, now, now))
        cur.execute(
            "SELECT favorite_active, current_rating, last_state_event_time "
            "FROM t_user_book_state "
            "WHERE user_id_type=%s AND user_id=%s AND book_id=%s FOR UPDATE",
            (user_id_type, user_id, book_id))
        st = cur.fetchone()
        fav_active = bool(st["favorite_active"])
        cur_rating = st["current_rating"]
        last_state_time = st["last_state_event_time"]

        # 乱序防护：服务端接收顺序为权威；早于最近生效状态事件时间的旧事件忽略
        if last_state_time is not None and event_time is not None \
                and event_time < last_state_time:
            note = "stale_state_ignored"
        elif event_type == "favorite":
            if fav_active:
                note = "favorite_noop_already_active"   # 重复收藏不重复累计
            else:
                weights[book_id] = round(
                    weights.get(book_id, 0.0) + WEIGHT_FAVORITE, 4)
                fav_active = True
        elif event_type == "unfavorite":
            if not fav_active:
                note = "unfavorite_noop_not_active"     # 无有效收藏不产生负累计
            else:
                weights[book_id] = round(
                    weights.get(book_id, 0.0) - WEIGHT_FAVORITE, 4)
                fav_active = False
        else:  # rating：先撤销旧贡献，再应用新贡献
            if cur_rating is not None and int(cur_rating) == int(rating):
                note = "rating_noop_same_value"         # 同分重复提交不重复累计
            else:
                if cur_rating is not None:
                    weights[book_id] = round(
                        weights.get(book_id, 0.0)
                        - _rating_delta(int(cur_rating)), 4)
                weights[book_id] = round(
                    weights.get(book_id, 0.0) + _rating_delta(int(rating)), 4)
                cur_rating = int(rating)

        if note is None:
            # 状态实际变更（含首次生效），更新状态行（服务端接收顺序）
            cur.execute(
                "UPDATE t_user_book_state SET favorite_active=%s, "
                "current_rating=%s, last_state_event_id=%s, "
                "last_state_event_time=%s, state_seq=state_seq+1, "
                "updated_at=%s WHERE user_id_type=%s AND user_id=%s "
                "AND book_id=%s",
                (1 if fav_active else 0, cur_rating, event_id, event_time,
                 now, user_id_type, user_id, book_id))
        else:
            cur.execute(
                "UPDATE t_user_book_state SET updated_at=%s "
                "WHERE user_id_type=%s AND user_id=%s AND book_id=%s",
                (now, user_id_type, user_id, book_id))
    elif event_type == "view":
        weights[book_id] = round(weights.get(book_id, 0.0) + WEIGHT_VIEW, 4)
    elif event_type == "click_recommendation":
        weights[book_id] = round(weights.get(book_id, 0.0) + WEIGHT_CLICK, 4)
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
        "UPDATE t_user_interest SET state_version=%s, last_event_id=%s, "
        "last_event_time=%s, is_dirty=1, top_interest_json=%s, updated_at=%s "
        "WHERE user_id=%s AND user_id_type=%s",
        (new_version, event_id, event_time,
         json.dumps(state, ensure_ascii=False), now, user_id, user_id_type))
    return new_version, note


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


# ---------------------------------------------------------------- P4-6 /api/me

@router.get("/me/interest")
def me_interest(request: Request):
    """登录用户本人兴趣状态（复用 t_user_interest 行为聚合空间）。"""
    user = require_session_user(request)
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT user_id, user_id_type, interest_source, state_version, "
            "       profile_status, last_event_id, last_event_time, "
            "       top_interest_json, updated_at FROM t_user_interest "
            "WHERE user_id=%s AND user_id_type='platform_user_id'",
            (user["platform_user_id"],))
        row = cur.fetchone()
    except pymysql.err.MySQLError as e:
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()
    if not row:
        return {"user_id": user["platform_user_id"],
                "user_id_type": "platform_user_id",
                "state_version": 0, "top_interest": None,
                "note": "暂无行为兴趣（尚无行为事件）"}
    row["top_interest"] = json.loads(row["top_interest_json"]) \
        if row["top_interest_json"] else None
    row["top_interest_json"] = None
    return row


@router.get("/me/book-state/{book_id}")
def me_book_state(book_id: str, request: Request):
    """登录用户对某本书的当前有效收藏/评分状态（t_user_book_state，只读）。"""
    user = require_session_user(request)
    if book_id not in _book_map():
        raise HTTPException(404, f"图书不存在：bx_book_id={book_id}")
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor)
        cur.execute(
            "SELECT favorite_active, current_rating, last_state_event_id, "
            "       state_seq, updated_at FROM t_user_book_state "
            "WHERE user_id=%s AND user_id_type='platform_user_id' "
            "      AND book_id=%s", (user["platform_user_id"], book_id))
        row = cur.fetchone()
    except pymysql.err.MySQLError as e:
        raise HTTPException(503, "数据库暂时不可用，请稍后重试") from e
    finally:
        conn.close()
    return {"book_id": book_id, "user_id": user["platform_user_id"],
            "favorite_active": bool(row["favorite_active"]) if row else False,
            "current_rating": row["current_rating"] if row else None,
            "state_seq": row["state_seq"] if row else 0,
            "updated_at": row["updated_at"] if row else None}


@router.get("/me/recommendations")
def me_recommendations(request: Request,
                       top_k: int = 20, model_id: str | None = None):
    """登录用户的最新动态推荐（复用 P4-4 只读查询，身份来自会话）。

    转发到 recommendations 路由的查询逻辑：platform_user_id +
    最新包含该用户的 ready 批次；前端据此区分 semantic_interest /
    popular_fallback / 历史静态批次。
    """
    user = require_session_user(request)
    from .recommendations import recommendations as _query
    return _query(user_id=user["platform_user_id"],
                  user_id_type="platform_user_id",
                  batch_id=None, model_id=model_id, top_k=top_k,
                  exclude_book_ids=None, exclude_read=False)
