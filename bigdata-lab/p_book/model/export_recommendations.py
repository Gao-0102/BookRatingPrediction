"""推荐结果导出脚本（离线模型 → 在线服务 契约层）。

架构原则：模型离线训练，预测结果经本脚本批量写入 t_recommendation
（method 列标注来源），API 只查表不跑模型。换模型 = 新增一个
build_xxx 函数并重跑本脚本，接口与前端零改动。

当前可用 method：
  popularity —— 热门榜基线（评分人数 + 均分），为活跃用户生成 Top-N
                （排除其已评分书目），作为模型接入前的兜底数据。

用法（在 bdprac-20261206-api-1 容器内执行）：
    python3 /lab/p_book/model/export_recommendations.py                # popularity 基线
    python3 /lab/p_book/model/export_recommendations.py --top-n 20    # 自定义条数
"""
import argparse
import sys

import pymysql.cursors

sys.path.insert(0, "/lab")
from app.db import connect  # noqa: E402


def build_popularity(cur, top_n: int, min_book_cnt: int, min_user_ratings: int):
    """热门榜基线：候选 = 评分人数>=min_book_cnt 的书目（按人数+均分排序）；
    用户 = 评分数>=min_user_ratings 的活跃用户；排除本人已评分书目。"""
    cur.execute(
        "SELECT isbn, cnt, avg FROM ("
        "  SELECT isbn, COUNT(*) cnt, AVG(rating) avg FROM bx_ratings_clean"
        "  GROUP BY isbn HAVING cnt >= %s"
        ") t ORDER BY cnt DESC, avg DESC LIMIT 300", (min_book_cnt,))
    candidates = cur.fetchall()

    cur.execute(
        "SELECT user_id FROM bx_ratings_clean GROUP BY user_id HAVING COUNT(*) >= %s",
        (min_user_ratings,))
    active_users = [r["user_id"] for r in cur.fetchall()]

    cur.execute("SELECT user_id, isbn FROM bx_ratings_clean")
    rated = {}
    for row in cur.fetchall():
        rated.setdefault(row["user_id"], set()).add(row["isbn"])

    rows = []
    for uid in active_users:
        seen = rated.get(uid, set())
        rank = 0
        for c in candidates:
            if c["isbn"] in seen:
                continue
            rank += 1
            rows.append((uid, "popularity", rank, c["isbn"],
                         round(c["cnt"] / 1000, 4),
                         f"热门作品：{c['cnt']} 人评分，均分 {round(float(c['avg']), 2)}"))
            if rank >= top_n:
                break
    return rows


BUILDERS = {"popularity": build_popularity}


def main():
    parser = argparse.ArgumentParser(description="推荐结果导出")
    parser.add_argument("--method", default="popularity", choices=sorted(BUILDERS))
    parser.add_argument("--top-n", type=int, default=10)
    parser.add_argument("--min-book-cnt", type=int, default=25,
                        help="候选书目最低评分人数")
    parser.add_argument("--min-user-ratings", type=int, default=20,
                        help="生成推荐的用户最低评分数")
    args = parser.parse_args()

    conn = connect()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            rows = BUILDERS[args.method](cur, args.top_n,
                                         args.min_book_cnt, args.min_user_ratings)
            cur.executemany(
                "INSERT INTO t_recommendation"
                " (user_id, method, rank_no, isbn, score, reason)"
                " VALUES (%s, %s, %s, %s, %s, %s)"
                " ON DUPLICATE KEY UPDATE isbn=VALUES(isbn), score=VALUES(score),"
                " reason=VALUES(reason), generated_at=CURRENT_TIMESTAMP",
                rows)
        conn.commit()
        users = len({r[0] for r in rows})
        print(f"[export] method={args.method} rows={len(rows)} users={users}"
              f" top_n={args.top_n}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
