# -*- coding: utf-8 -*-
"""
09 号选题 · Kafka 历史评分回放（流处理端，Structured Streaming）

口径（对应任务书 5.4 / 总说明实时处理要求）：
  - 订阅回放 Topic，事件时间 = 模拟时间（BX 无真实时间戳，界面/报告须标注"历史回放·模拟时间"）
  - 事件时间 10 秒窗口聚合：评分条数 n、平均分 avg_rating，30 秒 watermark
  - Trigger.AvailableNow 处理完所有历史 offset 后退出（与老师样例同约定）
  - 结果 upsert 到 MySQL practicum.bx_replay_stats

运行: docker compose exec -T workspace /opt/spark/bin/spark-submit ... /lab/p09/stream/replay_stats.py <run_id>
"""
import sys

sys.path.insert(0, "/lab/app")
from db import connect  # noqa: E402

from pyspark.sql import SparkSession, functions as F, types as T  # noqa: E402

run_id = sys.argv[1] if len(sys.argv) > 1 else "replay-" + __import__("datetime").datetime.now().strftime("%Y%m%d%H%M%S")
topic = "bx-ratings-replay-" + run_id

spark = (SparkSession.builder.appName("p09-replay-stream")
         .config("spark.sql.session.timeZone", "UTC").getOrCreate())
spark.sparkContext.setLogLevel("WARN")

schema = T.StructType([
    T.StructField("user_id", T.IntegerType()),
    T.StructField("isbn", T.StringType()),
    T.StructField("rating", T.IntegerType()),
    T.StructField("event_time", T.StringType()),
])
raw = (spark.readStream.format("kafka")
       .option("kafka.bootstrap.servers", "kafka:9092")
       .option("subscribe", topic)
       .option("startingOffsets", "earliest")
       .option("maxOffsetsPerTrigger", 50000)
       .load())
events = (raw.select(F.from_json(F.col("value").cast("string"), schema).alias("e"))
          .select("e.*")
          .withColumn("ts", F.to_timestamp("event_time"))
          .filter("ts IS NOT NULL AND isbn IS NOT NULL AND rating IS NOT NULL"))
stats = (events.withWatermark("ts", "30 seconds")
         .groupBy(F.window("ts", "10 seconds"))
         .agg(F.count("*").alias("n_ratings"), F.round(F.avg("rating"), 4).alias("avg_rating")))


def save_batch(frame, batch_id):
    rows = frame.select(F.col("window.start").alias("start"), "n_ratings", "avg_rating").collect()
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS bx_replay_stats (
                  run_id VARCHAR(64) NOT NULL,
                  window_start DATETIME NOT NULL,
                  n_ratings BIGINT NOT NULL,
                  avg_rating DOUBLE,
                  PRIMARY KEY(run_id, window_start)
                ) CHARACTER SET utf8mb4
            """)
            cursor.executemany(
                "INSERT INTO bx_replay_stats(run_id,window_start,n_ratings,avg_rating)"
                " VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE"
                " n_ratings=VALUES(n_ratings), avg_rating=VALUES(avg_rating)",
                [(run_id, r.start, r["n_ratings"], r["avg_rating"]) for r in rows])
        conn.commit()
    print("STREAM_BATCH", batch_id, "UPSERT_ROWS", len(rows))


query = (stats.writeStream.outputMode("update").foreachBatch(save_batch)
         .option("checkpointLocation", "/checkpoints/" + run_id)
         .trigger(availableNow=True).start())
query.awaitTermination()
print("REPLAY_STREAM_DONE run_id=" + run_id)
spark.stop()
