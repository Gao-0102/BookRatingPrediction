import argparse
import json
from pathlib import Path
from kafka import KafkaProducer, KafkaConsumer

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["produce", "consume"])
parser.add_argument("topic")
args = parser.parse_args()
if args.mode == "produce":
    producer = KafkaProducer(bootstrap_servers="kafka:9092", acks="all",
                             value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"))
    for line in Path("/lab/data/事件 中文.jsonl").read_text(encoding="utf-8").splitlines():
        producer.send(args.topic, json.loads(line)).get(timeout=30)
    producer.flush()
    producer.close()
    print("PRODUCED 4")
else:
    consumer = KafkaConsumer(args.topic, bootstrap_servers="kafka:9092", group_id=None,
                             auto_offset_reset="earliest", enable_auto_commit=False,
                             consumer_timeout_ms=15000)
    rows = [json.loads(msg.value.decode("utf-8")) for msg in consumer]
    consumer.close()
    assert len(rows) == 4, rows
    assert {r["city"] for r in rows} == {"北京", "上海", "广州"}, rows
    print("CONSUMED", len(rows), json.dumps(rows, ensure_ascii=False))
