"""阶段8 后端服务：开放图书评分预测与个性化推荐系统。

设计原则（模型无关契约）：
- API 只查表，不跑模型。推荐/预测结果由离线导出脚本写入
  t_recommendation（method 列标注来源），换模型 = 重跑导出脚本，
  接口契约与前端零改动。
- 所有查询基于 practicum 库的清洗结果表与统计表。
"""
import os
from contextlib import contextmanager

import pymysql
import pymysql.cursors
from fastapi import FastAPI, HTTPException, Query

from .db import connect
from .recommendations import router as recommendations_router, _book_map
from .events_api import router as events_router
from .auth_api import router as auth_router
from .admin_api import router as admin_router

app = FastAPI(title="开放图书评分预测与个性化推荐系统 API", version="1.0.0")

# P4-6：用户注册/登录/会话认证（platform_user_id 身份唯一来源）
app.include_router(auth_router)
# P4-4：只读推荐查询（t_rec_batch/t_rec_item/t_rec_reason，已生成批次，不跑模型）
app.include_router(recommendations_router)
# P4-5：行为采集 / 兴趣状态 / 任务状态（动态推荐由独立 Worker 生成，API 不算模型）
app.include_router(events_router)
# P4-Admin-1：管理员端基础框架（组级 require_admin，实时查库授权）
app.include_router(admin_router)


@contextmanager
def rows_cursor(dictionary: bool = True):
    conn = connect()
    try:
        cur = conn.cursor(pymysql.cursors.DictCursor if dictionary else None)
        yield cur
    finally:
        cur.close()
        conn.close()


def fetch_all(sql: str, args=()):
    with rows_cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def fetch_one(sql: str, args=()):
    with rows_cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchone()


def plain(value):
    """把 Decimal/datetime 等转成可 JSON 序列化的类型。"""
    import datetime
    from decimal import Decimal

    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat(sep=" ")
    return value


def clean_rows(rows):
    return [{k: plain(v) for k, v in r.items()} for r in rows]


# ---------------------------------------------------------------- 大屏汇总


@app.get("/api/summary")
def summary():
    counts = {}
    for name, sql in [
        ("books", "SELECT COUNT(*) FROM bx_books_clean"),
        ("ratings", "SELECT COUNT(*) FROM bx_ratings_clean"),
        ("users", "SELECT COUNT(*) FROM bx_users_clean"),
        ("ol_books", "SELECT COUNT(*) FROM ol_books_clean"),
        ("feat_books", "SELECT COUNT(*) FROM feat_books"),
        ("models", "SELECT COUNT(DISTINCT model_name) FROM model_metrics"),
        ("replay_windows", "SELECT COUNT(*) FROM bx_replay_stats"),
        ("replay_events", "SELECT COALESCE(SUM(n_ratings),0) FROM bx_replay_stats"),
        ("rec_users", "SELECT COUNT(DISTINCT user_id) FROM t_recommendation"),
    ]:
        counts[name] = int(list(fetch_one(sql).values())[0])
    return counts


@app.get("/api/ratings/distribution")
def ratings_distribution():
    return clean_rows(fetch_all(
        "SELECT rating, COUNT(*) AS cnt FROM bx_ratings_clean "
        "GROUP BY rating ORDER BY rating"))


@app.get("/api/etl/metrics")
def etl_metrics(stage: str | None = None):
    if stage:
        data = fetch_all(
            "SELECT stage, metric_name, metric_value FROM etl_metrics "
            "WHERE stage=%s ORDER BY stage, metric_name", (stage,))
    else:
        data = fetch_all(
            "SELECT stage, metric_name, metric_value FROM etl_metrics "
            "ORDER BY stage, metric_name")
    return clean_rows(data)


# ---------------------------------------------------------------- 书目


@app.get("/api/books")
def books(kw: str = "", page: int = 1, size: int = Query(20, le=100)):
    # P4-6 修复：原 `%s='' OR ...` 写法在 kw 传值时 ''='' 恒真，过滤从未生效；
    # 改为按是否有关键词动态拼接 WHERE（参数化，无注入风险）。
    kw = kw.strip()
    if kw:
        like = f"%{kw}%"
        where, args = ("WHERE b.title LIKE %s OR b.author LIKE %s "
                       "OR b.isbn LIKE %s", (like, like, like))
        where_t, args_t = (where, args)
    else:
        where = ""
        where_t = ""
        args, args_t = (), ()
    total = fetch_one(
        "SELECT COUNT(*) AS c FROM bx_books_clean b " + where, args)["c"]
    data = fetch_all(
        "SELECT b.isbn, b.title, b.author, b.pub_year, b.publisher, "
        "  s.cnt AS rating_cnt, s.avg AS avg_rating "
        "FROM bx_books_clean b "
        "LEFT JOIN (SELECT isbn, COUNT(*) cnt, AVG(rating) avg "
        "           FROM bx_ratings_clean GROUP BY isbn) s ON s.isbn = b.isbn "
        + where_t +
        "ORDER BY s.cnt DESC, b.isbn LIMIT %s OFFSET %s",
        (args_t + (size, (page - 1) * size)))
    return {"total": int(total), "page": page, "size": size,
            "items": clean_rows(data)}


@app.get("/api/books/{isbn}")
def book_profile(isbn: str):
    book = fetch_one(
        "SELECT b.*, s.cnt AS rating_cnt, s.avg AS avg_rating "
        "FROM bx_books_clean b "
        "LEFT JOIN (SELECT isbn, COUNT(*) cnt, AVG(rating) avg "
        "           FROM bx_ratings_clean GROUP BY isbn) s ON s.isbn = b.isbn "
        "WHERE b.isbn=%s", (isbn,))
    if not book:
        raise HTTPException(404, "书目不存在")
    dist = fetch_all(
        "SELECT rating, COUNT(*) AS cnt FROM bx_ratings_clean "
        "WHERE isbn=%s GROUP BY rating ORDER BY rating", (isbn,))
    ol = fetch_one("SELECT * FROM ol_books_clean WHERE isbn=%s", (isbn,))
    out = {"book": clean_rows([book])[0],
           "distribution": clean_rows(dist),
           "ol_enriched": clean_rows([ol])[0] if ol else None}
    # P4-6：补充 bx_book_id（行为事件 book_id 用；isbn 冲突时取数值最小 bid，
    # 与 events_api._isbn_to_bid_map 同规则，保证事件可落库）
    rev = {}
    for bid, b_isbn in _book_map().items():
        cur_bid = rev.get(b_isbn)
        if cur_bid is None or int(bid) < int(cur_bid):
            rev[b_isbn] = bid
    out["bx_book_id"] = rev.get(isbn)
    return out


@app.get("/api/popular")
def popular(limit: int = Query(10, le=50)):
    data = fetch_all(
        "SELECT b.isbn, b.title, b.author, s.cnt, s.avg "
        "FROM (SELECT isbn, COUNT(*) cnt, AVG(rating) avg "
        "      FROM bx_ratings_clean GROUP BY isbn) s "
        "JOIN bx_books_clean b ON b.isbn = s.isbn "
        "ORDER BY s.cnt DESC, s.avg DESC LIMIT %s", (limit,))
    return clean_rows(data)


# ---------------------------------------------------------------- 用户与推荐


@app.get("/api/users")
def users(limit: int = Query(20, le=100), min_ratings: int = 20):
    data = fetch_all(
        "SELECT user_id, n_ratings, avg_rating, location FROM t_user_profile "
        "WHERE n_ratings >= %s ORDER BY n_ratings DESC LIMIT %s",
        (min_ratings, limit))
    return clean_rows(data)


@app.get("/api/users/{user_id}")
def user_profile(user_id: int):
    p = fetch_one("SELECT * FROM t_user_profile WHERE user_id=%s", (user_id,))
    if not p:
        raise HTTPException(404, "用户不存在（画像表未收录）")
    history = fetch_all(
        "SELECT r.isbn, r.rating, b.title, b.author "
        "FROM bx_ratings_clean r LEFT JOIN bx_books_clean b ON b.isbn = r.isbn "
        "WHERE r.user_id=%s ORDER BY r.rating DESC, b.title LIMIT 50", (user_id,))
    return {"profile": clean_rows([p])[0],
            "recent_ratings": clean_rows(history)}


def _join_books(user_id: int | None, method: str | None, limit: int):
    """从 t_recommendation 取某用户的最新 method 结果并关联书目。"""
    if method is None:
        row = fetch_one(
            "SELECT method FROM t_recommendation WHERE user_id=%s "
            "GROUP BY method ORDER BY MAX(generated_at) DESC LIMIT 1", (user_id,))
        if not row:
            return None
        method = row["method"]
    data = fetch_all(
        "SELECT t.rank_no, t.isbn, t.score, t.reason, t.method, "
        "       b.title, b.author, b.pub_year, s.avg AS bx_avg_rating "
        "FROM t_recommendation t "
        "LEFT JOIN bx_books_clean b ON b.isbn = t.isbn "
        "LEFT JOIN (SELECT isbn, AVG(rating) avg FROM bx_ratings_clean "
        "           GROUP BY isbn) s ON s.isbn = t.isbn "
        "WHERE t.user_id=%s AND t.method=%s ORDER BY t.rank_no LIMIT %s",
        (user_id, method, limit))
    return clean_rows(data) if data else None


def _popular_fallback(user_id: int | None, limit: int = 10):
    """无导出结果时的兜底：热门榜（排除该用户已评分书目）。"""
    if user_id is None:
        exclude = ""
        args: tuple = (limit,)
    else:
        exclude = "WHERE b.isbn NOT IN (SELECT isbn FROM bx_ratings_clean WHERE user_id=%s) "
        args = (user_id, limit)
    data = fetch_all(
        "SELECT b.isbn, b.title, b.author, s.cnt, s.avg "
        "FROM (SELECT isbn, COUNT(*) cnt, AVG(rating) avg "
        "      FROM bx_ratings_clean GROUP BY isbn HAVING cnt >= 25) s "
        "JOIN bx_books_clean b ON b.isbn = s.isbn "
        + exclude +
        "ORDER BY s.cnt DESC, s.avg DESC LIMIT %s", args)
    items = clean_rows(data)
    for i, it in enumerate(items, 1):
        it.update(rank_no=i, score=round(it["cnt"] / 1000, 4),
                  method="popularity_fallback",
                  reason=f"热门榜基线：{it['cnt']} 人评分，均分 {round(it['avg'], 2)}")
    return items


@app.get("/api/recommend/popular")
def recommend_popular(limit: int = Query(10, le=50)):
    return {"user_id": None, "items": _popular_fallback(None, limit)}


@app.get("/api/recommend/{user_id}")
def recommend(user_id: int, limit: int = Query(10, le=50)):
    items = _join_books(user_id, None, limit) or _popular_fallback(user_id, limit)
    return {"user_id": user_id, "items": items}


# ---------------------------------------------------------------- 预测排序（基线）


@app.get("/api/predict/baseline")
def predict_baseline(limit: int = Query(20, le=50)):
    """评分预测排序（基线版）。

    深度模型接入前，用规则基线演示排序出口：
    A. 高口碑书目（评分人数>=50，按均分排序）——历史书目预测分；
    B. 冷启动候选（OL 已采集但 BX 评分稀疏 <=3 条）——新书目，
       协同过滤无法覆盖，内容模型接入后可预测。
    """
    high = fetch_all(
        "SELECT b.isbn, b.title, b.author, s.cnt, s.avg "
        "FROM (SELECT isbn, COUNT(*) cnt, AVG(rating) avg "
        "      FROM bx_ratings_clean GROUP BY isbn HAVING cnt >= 50) s "
        "JOIN bx_books_clean b ON b.isbn = s.isbn "
        "ORDER BY s.avg DESC, s.cnt DESC LIMIT %s", (limit,))
    cold = fetch_all(
        "SELECT o.isbn, o.title, o.authors AS author, o.first_publish_year AS pub_year, "
        "       o.average_rating AS ol_avg, o.ratings_count AS ol_cnt, "
        "       COALESCE(s.cnt, 0) AS bx_cnt "
        "FROM ol_books_clean o "
        "LEFT JOIN (SELECT isbn, COUNT(*) cnt FROM bx_ratings_clean "
        "           GROUP BY isbn) s ON s.isbn = o.isbn "
        "WHERE COALESCE(s.cnt, 0) <= 3 "
        "ORDER BY o.ratings_count DESC, o.average_rating DESC LIMIT %s", (limit,))
    for i, r in enumerate(high, 1):
        r["rank_no"] = i
        r["baseline_score"] = round(float(r["avg"]), 4)
    for i, r in enumerate(cold, 1):
        r["rank_no"] = i
        r["baseline_score"] = round(float(r["ol_avg"]), 4) if r["ol_avg"] is not None else None
    return {"high_score": clean_rows(high), "cold_start": clean_rows(cold),
            "note": "基线规则排序；深度模型导出接入后，本接口将切换为模型预测分"}


# ---------------------------------------------------------------- 流处理


@app.get("/api/stream/replay")
def stream_replay(run_id: str | None = None):
    where, args = "", ()
    if run_id:
        where, args = "WHERE run_id=%s", (run_id,)
    data = fetch_all(
        "SELECT run_id, window_start, n_ratings, avg_rating FROM bx_replay_stats "
        + where + " ORDER BY window_start", args)
    return {"windows": clean_rows(data),
            "note": "历史事件回放 · 模拟时间（每 1000 条评分推进 1 个模拟秒）"}


# ---------------------------------------------------------------- 模型


@app.get("/api/model/metrics")
def model_metrics():
    data = fetch_all(
        "SELECT id, run_id, model_name, model_version, dataset_split, "
        "       ablation_tag, mae, rmse, recall_at_10, ndcg_at_10, trained_at "
        "FROM model_metrics ORDER BY trained_at, model_name")
    return clean_rows(data)


# ---------------------------------------------------------------- 系统说明


@app.get("/api/meta/system")
def meta_system():
    return {
        "project": "开放图书评分预测与个性化推荐系统",
        "pipeline": "采集 → HDFS/Spark 清洗 → Kafka 回放 → PyTorch 建模 → MySQL 落库 → FastAPI/Vue 展示",
        "data_sources": [
            {"route": 1, "name": "Book-Crossing 历史数据集",
             "detail": "110 万评分清洗后 383,793 条显式评分 / 270,930 本书 / 278,189 用户"},
            {"route": 2, "name": "Open Library 爬虫",
             "detail": "公开 API 合规采集 2,443 条书目元数据（限速 1s、留样、代理转发）"},
            {"route": 3, "name": "Kafka 历史回放",
             "detail": "383,793 条评分按模拟时间回放（千条/模拟秒），3 分区零丢失"},
        ],
        "serving_architecture": "离线模型 + 在线服务：模型离线训练，预测结果经导出脚本写入 t_recommendation（method 标注来源）；API 只查表，换模型零改动",
        "replay_label": "回放监测页数据为历史事件回放，采用模拟时间轴，非真实发生时间",
        "stack": ["Docker Compose", "HDFS 3.4.1（一主三从 · 副本2）", "Spark 3.5.5",
                  "Kafka", "MySQL 8.4", "PyTorch", "FastAPI", "Vue3 + ECharts"],
    }
