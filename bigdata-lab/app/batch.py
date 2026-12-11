from pyspark.sql import SparkSession, functions as F
from db import connect

spark = SparkSession.builder.appName("practicum-batch").getOrCreate()
spark.sparkContext.setLogLevel("WARN")
df = spark.read.option("header", True).csv("hdfs://namenode:9000/lab/订单 中文.csv")
clean = df.withColumn("amount", F.col("amount").cast("double")).filter(
    F.col("city").isNotNull() & (F.length(F.trim("city")) > 0) & (F.col("amount") >= 0)
)
clean.createOrReplaceTempView("orders")
rows = spark.sql("SELECT city, COUNT(*) AS n, SUM(amount) AS total FROM orders GROUP BY city").collect()
# Small demo aggregates only; distributed JDBC writes are a later exercise.
with connect() as conn:
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM batch_stats")
        cursor.executemany("INSERT INTO batch_stats(city,n,total) VALUES(%s,%s,%s)",
                           [(r.city, r.n, r.total) for r in rows])
    conn.commit()
print("BATCH_ROWS", len(rows))
spark.stop()
