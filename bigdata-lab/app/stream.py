import argparse
from pyspark.sql import SparkSession, functions as F, types as T
from db import connect

parser = argparse.ArgumentParser()
parser.add_argument("run_id")
args = parser.parse_args()
spark = SparkSession.builder.appName("practicum-stream").config("spark.sql.session.timeZone", "UTC").getOrCreate()
spark.sparkContext.setLogLevel("WARN")
schema = T.StructType([
    T.StructField("event_id", T.StringType()), T.StructField("event_time", T.StringType()),
    T.StructField("city", T.StringType()), T.StructField("amount", T.DoubleType()),
])
raw = spark.readStream.format("kafka").option("kafka.bootstrap.servers", "kafka:9092").option(
    "subscribe", args.run_id).option("startingOffsets", "earliest").option("maxOffsetsPerTrigger", 1000).load()
events = raw.select(F.from_json(F.col("value").cast("string"), schema).alias("e")).select("e.*").withColumn(
    "ts", F.to_timestamp("event_time")).filter("ts IS NOT NULL AND city IS NOT NULL")
stats = events.withWatermark("ts", "30 seconds").groupBy(F.window("ts", "10 seconds"), "city").count()


def save_batch(frame, batch_id):
    rows = frame.select(F.col("window.start").alias("start"), "city", "count").collect()
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO stream_stats(run_id,window_start,city,n) VALUES(%s,%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE n=VALUES(n)",
                [(args.run_id, r.start, r.city, r['count']) for r in rows])
        conn.commit()
    print("STREAM_BATCH", batch_id, "UPSERT_ROWS", len(rows))


query = stats.writeStream.outputMode("update").foreachBatch(save_batch).option(
    "checkpointLocation", "/checkpoints/" + args.run_id).trigger(availableNow=True).start()
query.awaitTermination()
spark.stop()
