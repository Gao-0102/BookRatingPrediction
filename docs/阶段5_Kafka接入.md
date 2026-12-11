# 阶段 5 · Kafka 接入 ✅

> 对应总说明："Topic、Python Producer、Spark Structured Streaming 消费、历史事件回放"，阶段成果：**消息接入模块**。

代码位置：`bigdata-lab/p_book/stream/replay_ratings.py`

## 回放设计

- **诚实性口径**：历史数据回放（数据是旧的，链路是真的）——Kafka、分区、键序、容错全部真实运转
- 数据源：`bx_ratings_clean` 全部 383,793 条显式评分
- Topic：`bx-ratings-replay-<run_id>`，**3 分区**（按 isbn 哈希，同书事件有序）
- 消息体 JSON：user_id、isbn、book_rating、is_explicit、event_time（模拟时间 = 起始时间 + 序号 × 步长，1 秒 / 千条）
- run_id 记录于 `bigdata-lab/logs/last-replay-run.txt`，checkpoint 目录 `/checkpoints/<run_id>`

## 对账结果

- 3 分区消息量：128,468 + 127,471 + 127,854 = **383,793 条，与源表逐条相等，零丢失**
