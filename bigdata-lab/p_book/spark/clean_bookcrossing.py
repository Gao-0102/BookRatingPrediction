# -*- coding: utf-8 -*-
"""
09 号选题 · Spark 清洗任务 2：Book-Crossing 三表清洗 + ISBN 关联

输入 : hdfs://namenode:9000/lab/raw/bookcrossing/{Books,Ratings,Users}.csv
输出 : hdfs://namenode:9000/lab/clean/bookcrossing/{books_clean,ratings_clean,users_clean}
       MySQL practicum.{bx_books_clean, bx_ratings_clean, bx_users_clean, etl_metrics}

清洗规则（对应任务书 5.3 / 建议书口径）：
  Books   : ISBN 规范化（去连字符/空格、统一大写）-> 校验 ^[0-9]{9}[0-9Xx]$|^[0-9]{10,13}$；
            出版年强转 int，超出 1900-2026 记脏值不丢弃但置 NULL；标题非空；按 ISBN 去重；
            丢弃 Image-URL 等无关列。
  Ratings : ISBN 同规则规范化；仅保留显式评分 1-10（隐式 0 计数不入建模表）；
            与 Books 按 ISBN 内连接（关联率如实统计）；(user,isbn) 去重。
  Users   : 年龄离群值（<5 或 >100）置 NULL；Location 保留；表仅用于统计不参与建模。
运行: docker compose exec -T workspace spark-submit ... /lab/p09/spark/clean_bookcrossing.py
"""
import sys
from datetime import datetime

sys.path.insert(0, "/lab/app")
from db import connect  # noqa: E402

from pyspark.sql import SparkSession, functions as F  # noqa: E402

BASE = "hdfs://namenode:9000/lab/raw/bookcrossing"
CLEAN = "hdfs://namenode:9000/lab/clean/bookcrossing"
RUN_ID = "clean-bx-" + datetime.now().strftime("%Y%m%d-%H%M%S")
STAGE = "bx_raw2clean"


def norm_isbn(col):
    """ISBN 规范化：去连字符/空格，统一大写。"""
    return F.upper(F.regexp_replace(col, r"[-\s]", ""))


def valid_isbn(col):
    return col.rlike(r"^[0-9]{9}[0-9X]$") | col.rlike(r"^[0-9]{10,13}$")


def truncate(col, n):
    return F.substring(col, 1, n)


def main():
    spark = SparkSession.builder.appName("p09-bx-clean").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    m = {}  # 指标

    # ---------- Books ----------
    books = (spark.read.option("header", True).option("mode", "DROPMALFORMED")
             .csv(f"{BASE}/Books.csv"))
    m["books_in_raw"] = books.count()
    b = books.select(
        norm_isbn(F.col("ISBN")).alias("isbn"),
        truncate(F.trim(F.col("Book-Title")), 400).alias("title"),
        truncate(F.trim(F.col("Book-Author")), 200).alias("author"),
        F.col("Year-Of-Publication").cast("int").alias("pub_year"),
        truncate(F.trim(F.col("Publisher")), 200).alias("publisher"),
    )
    b = b.withColumn("pub_year",
                     F.when(F.col("pub_year").between(1900, 2026), F.col("pub_year")))
    m["books_dropped_badisbn_or_notitle"] = b.filter(
        ~valid_isbn(F.col("isbn"))
        | F.col("title").isNull() | (F.length(F.col("title")) == 0)).count()
    b_clean = (b.filter(valid_isbn(F.col("isbn")))
               .filter(F.col("title").isNotNull() & (F.length(F.col("title")) > 0))
               .dropDuplicates(["isbn"]).cache())
    m["books_out_clean"] = b_clean.count()
    m["books_year_invalid_nulled"] = b_clean.filter(F.col("pub_year").isNull()).count()

    # ---------- Ratings ----------
    ratings = (spark.read.option("header", True).option("mode", "DROPMALFORMED")
               .csv(f"{BASE}/Ratings.csv"))
    m["ratings_in_raw"] = ratings.count()
    r = ratings.select(
        F.col("User-ID").cast("int").alias("user_id"),
        norm_isbn(F.col("ISBN")).alias("isbn"),
        F.col("Book-Rating").cast("int").alias("rating"),
    )
    explicit = r.filter(F.col("rating").between(1, 10))
    m["ratings_explicit_1_10"] = explicit.count()
    m["ratings_implicit_0_dropped"] = m["ratings_in_raw"] - m["ratings_explicit_1_10"]
    # ISBN 关联（内连接 bx 书目表）
    joined = explicit.join(b_clean, on="isbn", how="inner").dropDuplicates(["user_id", "isbn"]).cache()
    m["ratings_joined_clean"] = joined.count()
    m["ratings_unmatched_isbn"] = m["ratings_explicit_1_10"] - m["ratings_joined_clean"]

    # ---------- Users ----------
    users = (spark.read.option("header", True).option("mode", "DROPMALFORMED")
             .csv(f"{BASE}/Users.csv"))
    m["users_in_raw"] = users.count()
    u_clean = (users.select(
        F.col("User-ID").cast("int").alias("user_id"),
        truncate(F.trim(F.col("Location")), 200).alias("location"),
        F.when(F.col("Age").cast("int").between(5, 100), F.col("Age").cast("int")).alias("age"),
    ).dropDuplicates(["user_id"]).cache())
    m["users_out_clean"] = u_clean.count()
    m["users_age_nulled"] = u_clean.filter(F.col("age").isNull()).count()

    # ---------- 写 HDFS clean 层 ----------
    joined.coalesce(1).write.mode("overwrite").json(f"{CLEAN}/ratings_clean")
    b_clean.coalesce(1).write.mode("overwrite").json(f"{CLEAN}/books_clean")
    u_clean.coalesce(1).write.mode("overwrite").json(f"{CLEAN}/users_clean")
    print("HDFS_CLEAN_WRITTEN", CLEAN)

    # ---------- 写 MySQL ----------
    def insert_chunks(cur, sql, rows, chunk=5000):
        for i in range(0, len(rows), chunk):
            cur.executemany(sql, rows[i:i + chunk])

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS bx_books_clean (
                  isbn VARCHAR(20) PRIMARY KEY,
                  title VARCHAR(400), author VARCHAR(200),
                  pub_year INT, publisher VARCHAR(200)
                ) CHARACTER SET utf8mb4
            """)
            cur.execute("DELETE FROM bx_books_clean")
            insert_chunks(cur,
                "INSERT INTO bx_books_clean(isbn,title,author,pub_year,publisher) VALUES(%s,%s,%s,%s,%s)",
                [tuple(r.asDict().values()) for r in b_clean.collect()])
            print("MYSQL bx_books_clean", m["books_out_clean"])

            cur.execute("""
                CREATE TABLE IF NOT EXISTS bx_ratings_clean (
                  user_id INT NOT NULL,
                  isbn VARCHAR(20) NOT NULL,
                  rating INT NOT NULL,
                  PRIMARY KEY(user_id, isbn)
                ) CHARACTER SET utf8mb4
            """)
            cur.execute("DELETE FROM bx_ratings_clean")
            insert_chunks(cur,
                "INSERT INTO bx_ratings_clean(user_id,isbn,rating) VALUES(%s,%s,%s)",
                [tuple(r.asDict().values()) for r in joined.select("user_id", "isbn", "rating").collect()])
            print("MYSQL bx_ratings_clean", m["ratings_joined_clean"])

            cur.execute("""
                CREATE TABLE IF NOT EXISTS bx_users_clean (
                  user_id INT PRIMARY KEY,
                  location VARCHAR(200),
                  age INT
                ) CHARACTER SET utf8mb4
            """)
            cur.execute("DELETE FROM bx_users_clean")
            insert_chunks(cur,
                "INSERT INTO bx_users_clean(user_id,location,age) VALUES(%s,%s,%s)",
                [tuple(r.asDict().values()) for r in u_clean.collect()])
            print("MYSQL bx_users_clean", m["users_out_clean"])

            cur.execute("""
                CREATE TABLE IF NOT EXISTS etl_metrics (
                  run_id VARCHAR(32), stage VARCHAR(32),
                  metric_name VARCHAR(64), metric_value BIGINT NOT NULL,
                  created_at VARCHAR(32),
                  PRIMARY KEY(run_id, stage, metric_name)
                ) CHARACTER SET utf8mb4
            """)
            cur.execute("DELETE FROM etl_metrics WHERE stage=%s", (STAGE,))
            cur.executemany(
                "INSERT INTO etl_metrics(run_id,stage,metric_name,metric_value,created_at)"
                " VALUES(%s,%s,%s,%s,%s)",
                [(RUN_ID, STAGE, k, v, RUN_ID) for k, v in sorted(m.items())])
        conn.commit()
    for k in sorted(m):
        print("METRIC", k, m[k])
    print("BX_CLEAN_PASS")
    spark.stop()


if __name__ == "__main__":
    main()
