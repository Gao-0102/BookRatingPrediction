# P4-2 验收报告：数据库创建与模型接入基础设施实施

- 日期：2026-12-29（UTC+8）
- 数据库：`practicum`（MySQL 8.4，127.0.0.1:13316）
- 结论：**通过**。10 张新表创建成功、幂等可重执行；旧 12 张表结构与数据零变化；19 条模型登记与 P4-1 完全一致；约束与 CRUD 测试全部通过。已停止，不进入 P4-3。

## 1. 执行内容

| 步骤 | 内容 | 结果 |
|---|---|---|
| 执行前检查 | 连接、`SHOW TABLES`、行数盘点、权限（student 有 practicum 全权限） | 12 张旧表，行数与 P4-0 审计完全一致 |
| 结构快照（前） | 每表 `SHOW CREATE TABLE` SHA256 + 行数 + 索引 → `results/db_snapshot_before.json` | 完成 |
| 建表 | 执行 `sql/04_platform_tables.sql`（仅 `CREATE TABLE IF NOT EXISTS`） | 10 张新表，0 错误 |
| 幂等验证 | 同一脚本连续执行两次 | 表数 22 不变，无重复、无报错 |
| 模型登记初始化 | `init_model_registry.py` 只读 P4-1 `model_registry.json` 写入 | 19 行 registry + 22 条事件 |
| 统一验收 | `verify_p4_2.py`（19 项检查） | 全部 PASS |
| 结构快照（后）+ 比对 | `results/db_snapshot_after.json` 与前快照比对 | 旧 12 表结构 diff=[]、行数 diff=[] |

## 2. 创建的 10 张新表

| 表 | 用途 | 主键/关键约束 |
|---|---|---|
| `t_model_registry` | 模型实验版本登记 | PK `(model_id, version)`；CHECK 状态枚举；validated ⇒ 主产物哈希非空 |
| `t_model_registry_event` | 登记/状态审计（只追加） | FK → registry |
| `t_model_deployment` | 部署版本与槽位 | UK `(deployment_version, scope, model_id, model_version)`；FK → registry |
| `t_rec_batch` | 推荐批次头 | PK `batch_id`；UK `request_id`；CHECK status/scope |
| `t_rec_item` | 推荐明细 | UK `(batch_id, user_id, rank_no)`；FK → batch |
| `t_rec_reason` | 结构化推荐理由 | UK `(rec_id, reason_code)`；FK → item |
| `t_user_interest` | 用户兴趣状态（区分 p2_offline_static/online_behavior） | UK `(user_id_type, user_id)` |
| `t_behavior_event` | 行为事件（只追加，P4-5 启用） | PK `event_id`；CHECK source/status |
| `t_event_outbox` | 事件 outbox（P4-5 启用） | UK `event_id`；FK → behavior_event |
| `t_platform_user` | 平台用户最小主数据 | PK + UK username + UK legacy_bx_user_id（仅显式绑定） |

`platform_user_id` 与 `bx_user_id`、`bx_book_id` 与 ISBN 通过 `user_id_type` / `book_id_type` 严格区分；推荐主键统一 `bx_book_id`；未创建任何未经证实的 ID 映射。

## 3. 模型登记结果（与 P4-1 一致，状态未升级）

| model_status | 数量 | 模型 |
|---|---|---|
| validated | 3 | `rec.popularity`、`rec.lightgcn`（备注：全量导出资源条件未满足，属 P4-3）、`rec.semantic_p2_top20` |
| registered | 8 | `rec.bpr_mf`、`rec.itemknn`、`rec.mcclk_e1/e2/e4/e5`、`semantic.encoder_minilm`、`rating.ncf_neumf` |
| experimental | 6 | `book_quality.ridge_b/mlp_b/ridge_e1_strict/mlp_e1_strict/mlp_e2m_tfidf_svd`、`strategy.e3_hybrid` |
| unavailable | 2 | `rating.bias`（偏置数组缺失）、`book_quality.ridge_e2_tfidf`（权重未保存） |

事件 22 条 = 19 register + 3 条 P4-1 状态变更（validated 三条的 status_change，`created_by='p4_1_import'`）。`online_usable` 全部为 0；登记不改变模型能力事实。

## 4. 通过的测试（验收要求 1–9）

1. 10 张新表存在 ✅；2. SQL 重跑幂等 ✅（表数 22 不变）；3. 旧 12 表结构未变 ✅（SHA256 比对）；4. 旧 12 表行数未变 ✅；5. 登记信息正确保存 ✅（19 行，抽查 LightGCN checkpoint SHA 一致，extra_json 全部含产物哈希映射/映射哈希/证据路径）；6. 状态与 P4-1 逐条一致 ✅；7. 批次+明细+理由支持三种来源 ✅（popularity_count / semantic_cosine / lightgcn_score 三条明细 JOIN 查询正确）；8. 约束有效 ✅（FK 违规 errno 1452、CHECK 违规 errno 3819、UNIQUE(batch,user,rank) 违规 errno 1062、重复 PK 拒绝）；9. 增删查测试 ✅（事务内插入→查询→回滚，测试数据零残留，登记数据不受影响）。

## 5. 与 P4-0 设计的偏差（均为保留 P4-1 真实信息，已记录在 SQL 头注）

1. `t_model_registry` 的 `training_data_version` / `feature_version` / `id_mapping_version` / `metrics_path` 由 VARCHAR(256) 改为 JSON 列——P4-1 登记为结构化对象/数组，改 VARCHAR 会丢失哈希与路径；新增 `extra_json` 列完整保留 P4-1 注册表（别名、全部产物路径与哈希映射、blocking_reasons、known_limitations、source_evidence 等）。
2. 新增表间物理外键（P4-0 原为应用层校验）：任务书验收要求"主外键有效"，且外键仅存在于新表之间，旧表零接触。
3. CHECK `chk_tmr_validated_complete` 放宽为"validated ⇒ 主产物哈希（checkpoint 或 artifact）非空"：`rec.popularity` 为 baseline 无 checkpoint，主产物哈希在 `artifact_sha256`。
4. SQL 文件按任务书要求保存于 `stage_semantic/p4/p4_2/sql/04_platform_tables.sql`；P4-0 设计中的 `bigdata-lab/sql/04_platform_tables.sql` 落地**未执行**（避免触碰 `bigdata-lab/` 目录），如需新环境复现可人工复制。

## 6. 旧表保护声明

对 12 张旧表（`bx_books_clean` 270,930、`bx_ratings_clean` 383,793、`bx_users_clean` 278,189、`ol_books_clean` 2,443、`feat_books` 7,312、`etl_metrics` 27、`bx_replay_stats` 39、`stream_stats` 3、`batch_stats` 3、`model_metrics` 10、`t_user_profile` 68,089、`t_recommendation` 33,050）未执行任何 DDL/DML；前后快照 SHA256 与行数比对全部一致。

## 7. 阻塞问题

无。P4-3（Popularity 新批次生成 + P2 Semantic Static Top-20 导入）的前置条件已全部就绪；LightGCN 接入能力已保留（batch/item 结构与登记均支持），待资源窗口确认后接入。

## 8. 交付物清单

- `p4_2/sql/04_platform_tables.sql` — 建表脚本（幂等）
- `p4_2/init_model_registry.py` — 模型登记初始化脚本
- `p4_2/verify_p4_2.py` — 统一验收脚本
- `p4_2/p4_2_snapshot.py` — 结构快照工具
- `p4_2/results/` — db_snapshot_before/after.json、p4_2_registry_init_result.json、p4_2_acceptance_checks.json
- 本报告
