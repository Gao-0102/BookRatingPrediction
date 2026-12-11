# -*- coding: utf-8 -*-
"""
特征层构建（阶段4收尾）：
  输入  HDFS clean 层（BX 书目/评分 + OL raw 书目）
  输出  MySQL feat_books 表 + HDFS /lab/features/book_rating/ + etl_metrics 指标

特征口径（与任务书冻结口径一致）：
  - 标签 y：每本书显式评分(1-10)的均值，仅保留评分条数 >= MIN_RATINGS 的书
  - 作者/出版社历史均分：leave-one-out（剔除本书自身评分，防泄漏）
  - ISBN 关联：BX(ISBN-10) 与 OL 主键(ISBN-13) 双向换算 + 变体匹配，关联率如实统计
  - 出版社/书名 HTML 实体统一反转义
"""
import html
import re
import sys
import uuid
from datetime import datetime

sys.path.insert(0, "/lab/app")

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType

from db import connect

MIN_RATINGS = 8          # 入选建模的书最少显式评分条数
STAGE = "feat_build"

HDFS_BX_BOOKS = "hdfs://namenode:9000/lab/clean/bookcrossing/books_clean"
HDFS_BX_RATINGS = "hdfs://namenode:9000/lab/clean/bookcrossing/ratings_clean"
HDFS_OL_RAW = "hdfs://namenode:9000/lab/raw/openlibrary/books.jsonl"
HDFS_FEAT_OUT = "hdfs://namenode:9000/lab/features/book_rating/books_feature"


# ---------- ISBN 工具（纯 Python，经 UDF 使用） ----------

def norm_isbn(x):
    if x is None:
        return None
    s = re.sub(r"[\s\-]", "", str(x)).upper()
    return s or None


def isbn_to_13(x):
    """ISBN-10 -> ISBN-13（978 前缀 + 重算校验位）；无法换算返回原值。"""
    s = norm_isbn(x)
    if s and len(s) == 10 and s[:9].isdigit() and (s[9].isdigit() or s[9] == "X"):
        core = "978" + s[:9]
        chk = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core)) % 10) % 10
        return core + str(chk)
    return s


def isbn_to_10(x):
    """ISBN-13(978) -> ISBN-10；无法换算返回原值。"""
    s = norm_isbn(x)
    if s and len(s) == 13 and s.startswith("978") and s.isdigit():
        core = s[3:12]
        cd = (11 - sum(int(c) * (10 - i) for i, c in enumerate(core)) % 11) % 11
        return core + ("X" if cd == 10 else str(cd))
    return s


def unescape(s):
    if s is None:
        return None
    return html.unescape(str(s))


def top_subjects(arr):
    if not arr:
        return None
    items = [str(x).strip() for x in arr if x and str(x).strip()]
    return "; ".join(items[:3]) or None


norm_udf = F.udf(norm_isbn, StringType())
to13_udf = F.udf(isbn_to_13, StringType())
to10_udf = F.udf(isbn_to_10, StringType())
unescape_udf = F.udf(unescape, StringType())
subj_udf = F.udf(top_subjects, StringType())


def main():
    spark = (SparkSession.builder
             .appName("book_rating_feature_build")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    m = {}

    # ---------- 1. 读入 ----------
    bx_books = (spark.read.json(HDFS_BX_BOOKS)
                .withColumn("isbn", norm_udf(F.col("isbn")))
                .withColumn("publisher", unescape_udf(F.col("publisher")))
                .withColumn("title", unescape_udf(F.col("title")))
                .filter(F.col("isbn").isNotNull() & (F.length("isbn") > 0))
                .dropDuplicates(["isbn"]))
    ratings = (spark.read.json(HDFS_BX_RATINGS)
               .withColumn("isbn", norm_udf(F.col("isbn")))
               .filter(F.col("isbn").isNotNull() & F.col("rating").isNotNull()))
    ol = (spark.read.json(HDFS_OL_RAW)
          .withColumn("ol_main", norm_udf(F.col("isbn"))))

    m["bx_books_in"] = bx_books.count()
    m["bx_ratings_in"] = ratings.count()
    m["ol_books_in"] = ol.count()

    # ---------- 2. OL ISBN 变体表（主键 + isbn_all + 双向换算） ----------
    ol_variants = (ol
                   .withColumn("v", F.explode(F.split(
                       F.concat_ws(";", F.col("isbn_all"), F.col("ol_main")), ";\\s*")))
                   .withColumn("variant", norm_udf(F.col("v")))
                   .filter(F.col("variant").isNotNull())
                   .withColumn("variant13", to13_udf(F.col("variant")))
                   .withColumn("variant10", to10_udf(F.col("variant")))
                   .select("ol_main", "pages_median", F.col("languages").alias("language"),
                           F.array_distinct(F.array("variant", "variant13", "variant10")).alias("vs"),
                           "subjects")
                   .select("ol_main", "pages_median", "language", "subjects",
                           F.explode("vs").alias("variant"))
                   .filter(F.col("variant").isNotNull() & (F.length("variant") == 13))
                   .dropDuplicates(["variant"]))

    # ---------- 3. BX 书目 -> ISBN-13 键，与 OL 关联富化 ----------
    bx13 = bx_books.withColumn("joinkey", to13_udf(F.col("isbn")))
    enriched = (bx13.join(ol_variants, bx13.joinkey == ol_variants.variant, "left")
                .select("isbn", "title", "author", "publisher", "pub_year",
                        "pages_median", "language", "subjects", "ol_main")
                .withColumnRenamed("pages_median", "ol_pages")
                .withColumnRenamed("language", "ol_language")
                .withColumn("ol_subjects", subj_udf(F.col("subjects")))
                .drop("subjects", "ol_main")
                .withColumn("ol_enriched",
                            F.when(F.col("ol_pages").isNotNull()
                                   | F.col("ol_subjects").isNotNull()
                                   | F.col("ol_language").isNotNull(), 1).otherwise(0)))

    n_enriched = enriched.filter(F.col("ol_enriched") == 1).count()
    m["ol_enriched_books"] = n_enriched
    m["ol_join_rate_pct"] = round(100.0 * n_enriched / max(m["bx_books_in"], 1), 1)

    # ---------- 4. 评分聚合与 leave-one-out 特征 ----------
    # 书级：本书评分条数与总分（标签来源）
    book_stats = ratings.groupBy("isbn").agg(
        F.count("*").alias("book_cnt"), F.sum("rating").alias("book_sum"))

    # 评分级：作者/出版社聚合必须在评分粒度上做（否则 LOO 分子分母口径不一致）
    rating_books = ratings.join(
        bx13.select(F.col("isbn"),
                    F.coalesce(F.trim(F.col("author")), F.lit("未知")).alias("author_n"),
                    F.coalesce(F.trim(F.col("publisher")), F.lit("未知出版社")).alias("publisher_n")),
        "isbn", "inner")

    author_stats = rating_books.groupBy("author_n").agg(
        F.count("*").alias("a_cnt"), F.sum("rating").alias("a_sum"))
    pub_stats = rating_books.groupBy("publisher_n").agg(
        F.count("*").alias("p_cnt"), F.sum("rating").alias("p_sum"))

    feat = (enriched
              .withColumn("author_n", F.coalesce(F.trim(F.col("author")), F.lit("未知")))
              .withColumn("publisher_n", F.coalesce(F.trim(F.col("publisher")), F.lit("未知出版社")))
              .join(book_stats, "isbn", "inner")
              .join(author_stats, "author_n", "left")
              .join(pub_stats, "publisher_n", "left")
              # leave-one-out：作者/出版社聚合中剔除本书自身评分（两侧同为评分条数，口径一致）
              .withColumn("author_loo_cnt", F.col("a_cnt") - F.col("book_cnt"))
              .withColumn("author_loo_mean",
                          F.when(F.col("author_loo_cnt") > 0,
                                 (F.col("a_sum") - F.col("book_sum")) / F.col("author_loo_cnt")))
              .withColumn("publisher_loo_cnt", F.col("p_cnt") - F.col("book_cnt"))
              .withColumn("publisher_loo_mean",
                          F.when(F.col("publisher_loo_cnt") > 0,
                                 (F.col("p_sum") - F.col("book_sum")) / F.col("publisher_loo_cnt")))
              .filter(F.col("book_cnt") >= MIN_RATINGS)
              .withColumn("avg_rating", F.round(F.col("book_sum") / F.col("book_cnt"), 3))
              .withColumn("author_loo_mean", F.round("author_loo_mean", 3))
              .withColumn("publisher_loo_mean", F.round("publisher_loo_mean", 3))
              # 字符串字段按 MySQL 列宽截断，避免超长报错
              .withColumn("title", F.substring(F.col("title"), 1, 255))
              .withColumn("author_n", F.substring(F.col("author_n"), 1, 255))
              .withColumn("publisher_n", F.substring(F.col("publisher_n"), 1, 255))
              .withColumn("ol_language", F.substring(F.split(F.col("ol_language"), ";")[0], 1, 16))
              .withColumn("ol_subjects", F.substring(F.col("ol_subjects"), 1, 255))
              .cache())

    m["books_with_label"] = feat.count()
    m["min_ratings_threshold"] = MIN_RATINGS
    m["author_loo_coverage_pct"] = round(100.0 * feat.filter(
        F.col("author_loo_mean").isNotNull()).count() / max(m["books_with_label"], 1), 1)
    m["publisher_loo_coverage_pct"] = round(100.0 * feat.filter(
        F.col("publisher_loo_mean").isNotNull()).count() / max(m["books_with_label"], 1), 1)

    # ---------- 5. 写 HDFS 特征层 ----------
    (feat.select("isbn", "title", "author_n", "publisher_n", "pub_year", "book_cnt",
                 "avg_rating", "author_loo_mean", "author_loo_cnt",
                 "publisher_loo_mean", "publisher_loo_cnt",
                 "ol_pages", "ol_language", "ol_subjects", "ol_enriched")
     .withColumnRenamed("author_n", "author")
     .coalesce(1).write.mode("overwrite").json(HDFS_FEAT_OUT))
    print(f"HDFS_FEATURES_WRITTEN -> {HDFS_FEAT_OUT}")

    # ---------- 6. 写 MySQL ----------
    rows = [(r["isbn"], r["title"], r["author_n"], r["publisher_n"], r["pub_year"],
             int(r["book_cnt"]), float(r["avg_rating"]),
             r["author_loo_mean"], int(r["author_loo_cnt"] or 0),
             r["publisher_loo_mean"], int(r["publisher_loo_cnt"] or 0),
             r["ol_pages"], r["ol_language"], r["ol_subjects"], int(r["ol_enriched"]))
            for r in feat.collect()]
    m["mysql_rows"] = len(rows)

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS feat_books")
            cur.execute("""
                CREATE TABLE feat_books (
                  isbn               VARCHAR(16) PRIMARY KEY,
                  title              VARCHAR(255),
                  author             VARCHAR(255),
                  publisher          VARCHAR(255),
                  pub_year           INT,
                  n_ratings          INT NOT NULL,
                  avg_rating         DECIMAL(5,3) NOT NULL COMMENT '标签：本书显式评分均值',
                  author_loo_mean    DECIMAL(5,3) NULL COMMENT '特征：作者历史均分(不含本书)',
                  author_loo_cnt     INT NOT NULL DEFAULT 0,
                  publisher_loo_mean DECIMAL(5,3) NULL COMMENT '特征：出版社历史均分(不含本书)',
                  publisher_loo_cnt  INT NOT NULL DEFAULT 0,
                  ol_pages           INT NULL COMMENT 'Open Library 富化：页数',
                  ol_language        VARCHAR(16) NULL,
                  ol_subjects        VARCHAR(255) NULL,
                  ol_enriched        TINYINT NOT NULL DEFAULT 0,
                  INDEX idx_author (author(64)),
                  INDEX idx_publisher (publisher(64)),
                  INDEX idx_nratings (n_ratings)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            cur.executemany("""
                INSERT INTO feat_books (isbn, title, author, publisher, pub_year,
                    n_ratings, avg_rating, author_loo_mean, author_loo_cnt,
                    publisher_loo_mean, publisher_loo_cnt, ol_pages, ol_language,
                    ol_subjects, ol_enriched)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, rows)
            cur.execute("DELETE FROM etl_metrics WHERE stage=%s", (STAGE,))
            run_id = "feat-" + uuid.uuid4().hex[:12]
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for k, v in m.items():
                cur.execute(
                    "INSERT INTO etl_metrics (run_id, stage, metric_name, metric_value, created_at) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (run_id, STAGE, k, int(round(float(v))), now))
        conn.commit()

    print(f"METRICS {m}")
    print(f"MYSQL_ROWS {len(rows)}")
    print("FEAT_PASS")
    spark.stop()


if __name__ == "__main__":
    main()
