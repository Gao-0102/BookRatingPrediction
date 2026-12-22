# -*- coding: utf-8 -*-
"""
Spark 班级演示脚本 —— 三个小演示，一条命令跑完
运行（workspace 容器内）:  spark-submit /lab/spark_demo.py
预期总时长: 约 1 分钟（含 Spark 启动约 30 秒）
"""
from pyspark.sql import SparkSession

spark = (SparkSession.builder
         .appName("class-demo")
         .master("local[2]")
         .getOrCreate())
sc = spark.sparkContext
sc.setLogLevel("WARN")

print("=" * 50)
print("[0] Spark 引擎信息")
print("    Spark 版本 :", spark.version)
print("    运行模式   :", sc.master, "（local[2] = 本机 2 个并行线程）")
print("=" * 50)

print("[1] 演示一：词频统计（MapReduce 经典算子链）")
lines = ["big data spark", "hdfs spark hdfs", "spark big demo"]
result = (sc.parallelize(lines)
          .flatMap(lambda s: s.split())
          .map(lambda w: (w, 1))
          .reduceByKey(lambda a, b: a + b)
          .collect())
print("    输入:", lines)
print("    词频:", result)
print("=" * 50)

print("[2] 演示二：从 HDFS 读取我们清洗后的真实评分数据")
ratings = sc.textFile("hdfs://namenode:9000/lab/clean/bookcrossing/ratings_clean")
print("    清洗后评分总条数:", ratings.count(), "（应为 383793）")
print("=" * 50)

print("[3] 演示三：评分分布统计（DataFrame + SQL 风格）")
df = spark.read.json("hdfs://namenode:9000/lab/clean/bookcrossing/ratings_clean")
df.groupBy("rating").count().orderBy("rating").show()
print("    只有 1~10 的显式评分，0 分隐式行为已在清洗阶段过滤")
print("=" * 50)
print("演示完毕")

spark.stop()
