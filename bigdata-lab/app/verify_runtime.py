"""Offline image integration check: no DB, HDFS, Kafka broker or downloads."""
import importlib
import json
import platform
from pyspark.sql import SparkSession

for module in ("pymysql", "kafka"):
    importlib.import_module(module)

spark = SparkSession.builder.appName("practicum-offline-runtime-check").config(
    "spark.driver.host", "127.0.0.1").config("spark.driver.bindAddress", "127.0.0.1").getOrCreate()
try:
    assert spark.version == "3.5.5", spark.version
    loader = spark._jvm.java.lang.Thread.currentThread().getContextClassLoader()
    classes = ["org.apache.spark.sql.kafka010.KafkaSourceProvider",
               "org.apache.spark.kafka010.KafkaTokenUtil",
               "org.apache.kafka.clients.consumer.KafkaConsumer",
               "org.apache.commons.pool2.impl.GenericKeyedObjectPool"]
    for name in classes:
        loader.loadClass(name)
    assert spark.range(4).count() == 4
    assert spark.sql("SELECT from_json('{\"value\":4}', 'value INT').value AS value").first().value == 4
    print(json.dumps({"check": "offline-runtime", "python": platform.python_version(),
                      "spark": spark.version, "local_rows": 4, "classes": classes}))
finally:
    spark.stop()
