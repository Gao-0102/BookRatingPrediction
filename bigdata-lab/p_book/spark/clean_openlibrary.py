# -*- coding: utf-8 -*-
"""
09 号选题 · Spark 清洗任务：Open Library 原始层 -> clean 层 + MySQL

输入 : hdfs://namenode:9000/lab/raw/openlibrary/books.jsonl   （采集程序产物，2443 条）
输出 : hdfs://namenode:9000/lab/clean/openlibrary/books_clean （HDFS clean 层，单文件 JSON）
       MySQL practicum.ol_books_clean                          （清洗后主数据表）
       MySQL practicum.etl_metrics                             （清洗质量指标，验收依据）

清洗规则（对应任务书 5.2 字段口径）：
  1. ISBN 必须匹配 ^[0-9]{10,13}$，否则丢弃（计 no_valid_isbn）
  2. title 去首尾空格，空标题丢弃（计 no_title）
  3. 数值字段强转：first_publish_year/pages_median/ratings_count -> int，
     average_rating -> double，非法/缺失保留 NULL
  4. language 取首个语种代码；长文本字段截断防溢出
  5. 按 ISBN 去重（dropDuplicates，计 dup_removed）
运行: docker compose exec -T workspace spark-submit ... /lab/p09/spark/clean_openlibrary.py
"""
import sys

sys.path.insert(0, "/lab/app")          # 复用老师的 db.connect（PyMySQL + ssl 配置）
from db import connect                   # noqa: E402

from pyspark.sql import SparkSession, functions as F  # noqa: E402

RAW_PATH = "hdfs://namenode:9000/lab/raw/openlibrary/books.jsonl"
CLEAN_HDFS = "hdfs://namenode:9000/lab/clean/openlibrary/books_clean"
RUN_ID = "clean-ol-" + __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S")
STAGE = "ol_raw2clean"


def truncate(col, n):
    return F.substring(col, 1, n)


def main():
    spark = SparkSession.builder.appName("p09-ol-clean").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    # ---------- 读取原始层 ----------
    df = spark.read.json(RAW_PATH)
    total_in = df.count()
    print("RAW_ROWS", total_in)

    # ---------- 清洗 ----------
    cleaned = df.select(
        F.trim(F.col("isbn")).alias("isbn"),
        F.trim(F.col("work_key")).alias("work_key"),
        truncate(F.trim(F.col("title")), 500).alias("title"),
        truncate(F.trim(F.col("authors")), 500).alias("authors"),
        F.col("first_publish_year").cast("int").alias("first_publish_year"),
        truncate(F.trim(F.col("publishers")), 250).alias("publishers"),
        truncate(F.trim(F.col("subjects")), 750).alias("subjects"),
        F.when(F.length(F.split(F.col("languages"), "; ")[0]) > 0,
               F.split(F.col("languages"), "; ")[0]).alias("language"),
        F.col("pages_median").cast("int").alias("pages_median"),
        F.col("ratings_count").cast("int").alias("ratings_count"),
        F.col("average_rating").cast("double").alias("average_rating"),
        F.col("collected_at").alias("collected_at"),
    )
    # 规则 1+2：ISBN 合法且标题非空
    valid = cleaned.filter(
        F.col("isbn").rlike("^[0-9]{10,13}$")
        & F.col("title").isNotNull()
        & (F.length(F.col("title")) > 0)
    )
    no_valid_isbn = cleaned.filter(~F.col("isbn").rlike("^[0-9]{10,13}$")).count()
    no_title = cleaned.filter(F.col("isbn").rlike("^[0-9]{10,13}$")
                              & (F.col("title").isNull() | (F.length(F.col("title")) == 0))).count()
    # 规则 5：ISBN 去重
    final = valid.dropDuplicates(["isbn"]).cache()
    total_clean = final.count()
    dup_removed = valid.count() - total_clean

    # ---------- 写 HDFS clean 层（单文件 JSON，便于后续任务读取） ----------
    final.coalesce(1).write.mode("overwrite").json(CLEAN_HDFS)
    print("HDFS_CLEAN_WRITTEN", CLEAN_HDFS)

    # ---------- 写 MySQL ----------
    rows = final.select(
        "isbn", "work_key", "title", "authors", "first_publish_year",
        "publishers", "subjects", "language", "pages_median",
        "ratings_count", "average_rating", "collected_at",
    ).collect()
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ol_books_clean (
                  isbn VARCHAR(20) PRIMARY KEY,
                  work_key VARCHAR(64),
                  title VARCHAR(512),
                  authors VARCHAR(512),
                  first_publish_year INT,
                  publishers VARCHAR(256),
                  subjects VARCHAR(768),
                  language VARCHAR(16),
                  pages_median INT,
                  ratings_count INT,
                  average_rating DOUBLE,
                  collected_at VARCHAR(32)
                ) CHARACTER SET utf8mb4
            """)
            cur.execute("DELETE FROM ol_books_clean")
            cur.executemany(
                "INSERT INTO ol_books_clean(isbn,work_key,title,authors,first_publish_year,"
                "publishers,subjects,language,pages_median,ratings_count,average_rating,"
                "collected_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [tuple(r.asDict().values()) for r in rows],
            )
            # 清洗质量指标
            cur.execute("""
                CREATE TABLE IF NOT EXISTS etl_metrics (
                  run_id VARCHAR(32),
                  stage VARCHAR(32),
                  metric_name VARCHAR(64),
                  metric_value BIGINT NOT NULL,
                  created_at VARCHAR(32),
                  PRIMARY KEY(run_id, stage, metric_name)
                ) CHARACTER SET utf8mb4
            """)
            cur.execute("DELETE FROM etl_metrics WHERE stage=%s", (STAGE,))
            metrics = [
                ("rows_in_raw", total_in),
                ("rows_dropped_no_valid_isbn", no_valid_isbn),
                ("rows_dropped_no_title", no_title),
                ("rows_removed_duplicate_isbn", dup_removed),
                ("rows_out_clean", total_clean),
            ]
            cur.executemany(
                "INSERT INTO etl_metrics(run_id,stage,metric_name,metric_value,created_at)"
                " VALUES(%s,%s,%s,%s,%s)",
                [(RUN_ID, STAGE, name, value, RUN_ID) for name, value in metrics],
            )
        conn.commit()
    print("MYSQL_ROWS", len(rows))
    print("CLEAN_PASS in=%d out=%d (dropped: isbn=%d title=%d dup=%d)"
          % (total_in, total_clean, no_valid_isbn, no_title, dup_removed))
    spark.stop()


if __name__ == "__main__":
    main()
