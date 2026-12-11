# -*- coding: utf-8 -*-
"""
09 号选题 · Kafka 历史评分回放（生产端）

口径（对应任务书 5.4 / 建议书数据边界）：
  - 数据源: MySQL bx_ratings_clean（383,793 条显式评分 1-10）
  - BX 数据无时间戳 -> 采用【模拟时间】：从基准时刻起，每 1000 条评分推进 1 个模拟秒，
    事件体中的 event_time 为模拟时间，前端与报告均须标注"历史回放·模拟时间"。
  - Topic 按运行创建（Kafka 已关闭自动建题），消息体: {user_id, isbn, rating, event_time}

运行: docker compose exec -T workspace python3 /lab/p09/stream/replay_ratings.py <run_id>
"""
import json
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, "/lab/app")
from db import connect  # noqa: E402

from kafka import KafkaProducer  # noqa: E402

TOPIC_PREFIX = "bx-ratings-replay-"
EVENTS_PER_SIM_SECOND = 1000        # 模拟时间步长：1 秒 / 千条（任务书冻结口径）
BASE_TIME = datetime.now(timezone.utc).replace(microsecond=0)


def main():
    run_id = sys.argv[1] if len(sys.argv) > 1 else "replay-" + datetime.now().strftime("%Y%m%d%H%M%S")
    topic = TOPIC_PREFIX + run_id
    producer = KafkaProducer(
        bootstrap_servers="kafka:9092", acks="all", linger_ms=50, batch_size=65536,
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"))
    print("TOPIC", topic, "| BASE(simulated)", BASE_TIME.isoformat())

    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT user_id, isbn, rating FROM bx_ratings_clean ORDER BY user_id, isbn")
        rows = cur.fetchall()
    total = len(rows)
    print("RATINGS_LOADED", total)

    sent = 0
    for i, (user_id, isbn, rating) in enumerate(rows):
        sim_ts = BASE_TIME + timedelta(seconds=i // EVENTS_PER_SIM_SECOND)
        producer.send(topic, {"user_id": user_id, "isbn": isbn, "rating": rating,
                              "event_time": sim_ts.strftime("%Y-%m-%dT%H:%M:%SZ")})
        sent += 1
        if sent % 50000 == 0:
            producer.flush()
            print("SENT", sent)
    producer.flush()
    producer.close()
    print("PRODUCED", sent, "| simulated_span_s", total // EVENTS_PER_SIM_SECOND)


if __name__ == "__main__":
    main()
