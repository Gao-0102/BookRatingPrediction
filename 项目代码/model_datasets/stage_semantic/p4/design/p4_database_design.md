# P4-0 · 数据库设计审查与扩展方案（p4_database_design）

- 阶段：P4-0 工程集成前置审查与总体设计
- 编写日期：2026-12-28（UTC+8）
- 审计方式：**只读阅读现有 SQL、源码中的 DDL 与阶段七审查报告**；**未连接数据库、未执行任何 SQL、未建表、未改表结构、未写入数据**。
- 行数/表清单引用自 `项目代码/stage7_system_audit/stage7_system_audit.md`（2026-12-27 只读实测），本轮未重新连库复核；P4-2 执行前必须再次只读核对。
- 环境事实（`bigdata-lab/compose.yaml`）：MySQL 镜像 `mysql:8.4.4`，库名 `practicum`，`utf8mb4` / `utf8mb4_0900_ai_ci`，`innodb_buffer_pool_size=128M`、`performance-schema=OFF`，内存限额 1g / 1 CPU；`./sql` 以只读方式挂载到 `/docker-entrypoint-initdb.d`（**只在数据目录为空的首次初始化时执行**，对现有库重启不会自动执行新 SQL）；当前 `bigdata-lab/sql/` 只有 `01-schema.sql` 与 `03_web_tables.sql`。

---

## 1. 现有数据库表盘点（12 张）

| # | 表 | 行数（2026-12-27 实测） | DDL 位置（证据） | 主键/ID 口径 | 主要问题 |
|---|---|---|---|---|---|
| 1 | `bx_books_clean` | 270,930 | `bigdata-lab/p_book/spark/clean_bookcrossing.py`（约 L115） | ISBN 字符串 | 与统一表 270,997 本、OL 2,443 本、扩展 5,040 本口径不同；OL 富化等值 JOIN 命中 0（B2） |
| 2 | `bx_ratings_clean` | 383,793 | `clean_bookcrossing.py`（约 L128） | `(user_id, isbn)` | 仅显式 1–10 评分；`user_id BIGINT` 为 BX 口径 |
| 3 | `bx_users_clean` | 278,189 | `clean_bookcrossing.py`（约 L142） | `user_id BIGINT` | 含 0 评分/无交互用户；`t_user_profile` 仅覆盖 68,089 |
| 4 | `ol_books_clean` | 2,443 | `bigdata-lab/p_book/spark/clean_openlibrary.py`（约 L88） | ISBN（13 位为主） | `average_rating` 全 NULL（B16）；无简介/封面列 |
| 5 | `feat_books` | 7,312 | `build_features.py`（约 L216） | ISBN/书标识（需按脚本口径） | `ol_enriched=1` 仅 26 行（B16）；特征表与阶段一模型口径不同 |
| 6 | `etl_metrics` | 27 | `build_features.py` / `clean_*` 等（见报告） | 自增 id | 指标记录表，与新推荐链路无关 |
| 7 | `bx_replay_stats` | 39 | `bigdata-lab/p_book/spark/replay_stats.py`（约 L53） | 复合键 | 历史回放统计，**不是实时采集** |
| 8 | `stream_stats` | 3 | `bigdata-lab/sql/01-schema.sql` | `(run_id, window_start, city)` | 流演示统计（`city` 字段与图书业务无关，属演示模板遗留） |
| 9 | `batch_stats` | 3 | `01-schema.sql` | `city` | 同上，演示遗留 |
| 10 | `model_metrics` | 10 | `bigdata-lab/p_book/model/model_common.py`（约 L21） | 自增 id | 无 LightGCN/MCCLK（B7）；`model_version VARCHAR(16)` 过短且无 SHA256/映射/依赖；前端硬编码 MLP 0.4845（B7） |
| 11 | `t_user_profile` | 68,089 | `bigdata-lab/sql/03_web_tables.sql`（约 L8） | `user_id BIGINT` | 仅 BX 口径（`user_semantic_mapping.csv` 有 68,160，存在 71 条差异）；无平台用户；`method='sql_agg'` |
| 12 | `t_recommendation` | 33,050（3,305 用户×10，仅 `method='popularity'`） | `03_web_tables.sql`（约 L18） | `(user_id BIGINT, method VARCHAR(30), rank_no SMALLINT)` | 无批次/模型版本/来源/类型/数据版本；仅 `isbn VARCHAR(20)` 无 `bx_book_id`；`score DECIMAL(8,4)` 口径随 method；`reason VARCHAR(200)` 仅展示字符串；`ON DUPLICATE KEY UPDATE` 覆盖写；无状态/过期；无平台用户 |

**DDL 分散问题**：`sql/01-schema.sql`（仅 `batch_stats`、`stream_stats`）与 `sql/03_web_tables.sql`（`t_user_profile`、`t_recommendation` + 预填 INSERT）之外，其余表由 `clean_bookcrossing.py`、`clean_openlibrary.py`、`build_features.py`、`replay_stats.py`、`model_common.py` 在运行时 `CREATE TABLE IF NOT EXISTS` 创建；**`sql/02-features.sql` 不存在**。这导致"从 `sql/` 无法完整重建数据库"，也给迁移审计带来风险。P4-2 只新增 `04_platform_tables.sql`，**不重构/不迁移历史脚本中的 DDL**（避免触碰历史资产与阶段一至八代码）。

> 注：阶段七审查报告还提到数据库中存在 `t_user_profile` 与 `t_recommendation` 之外的演示表；本表以阶段七报告 12 表清单为准。P4-2 执行前需以 `SHOW TABLES` 只读复核，如发现未列出的表，记录并报告人工，不擅自处理。

---

## 2. 数据库检查清单（10 项）

| # | 检查项 | 现状 | 问题/风险 | P4 设计要求 | 结论 |
|---|---|---|---|---|---|
| 1 | 表清单与 DDL 来源一致性 | 12 表；`sql/` 仅 2 个文件；多个 DDL 内嵌 Python；`02-features.sql` 缺失；`initdb` 仅首次生效 | 新表若只放 `sql/` 不会自动应用到现有库；DDL 无统一版本号；审计/重建困难 | 新增 `bigdata-lab/sql/04_platform_tables.sql`（幂等 `CREATE TABLE IF NOT EXISTS`，只建新表，不含 `DROP/ALTER` 旧表）；现有 `sql/01`、`03` 与脚本内 DDL **不动**；P4-2 明确迁移执行记录与只读验证 | 需新增（不改旧） |
| 2 | 命名、主键、引擎、字符集、时间、类型规范 | 新表设计建议 `t_` 前缀 + InnoDB + utf8mb4；但旧表 `user_id BIGINT`、`TIMESTAMP`，新表需 `VARCHAR(64)` 支持平台 ID、`DATETIME(6)` UTC | 若沿用 BIGINT 无法承载 `platform_user_id`；若沿用 `TIMESTAMP` 受时区/2038 限制；`t_recommendation.method VARCHAR(30)` 与 `model_id VARCHAR(64)` 长度不匹配 | 新表统一：`t_<域>_<名>`、`ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci`、`DATETIME(6)`（UTC）、ID 用 `VARCHAR(64)`、`BIGINT UNSIGNED AUTO_INCREMENT` 仅作内部代理键；不物理外键（先应用层校验，避免锁与迁移耦合） | 新表遵循；旧表不改 |
| 3 | 用户身份与平台用户主数据 | 无 `platform_user_id`、无平台用户表/登录表；`t_user_profile` 仅 BX 用户 68,089；`user_id_map.json` 68,160；`user_semantic_mapping.csv` 68,160（35,306 有画像/11,714 无画像/21,140 无训练正样本） | 无法支持平台注册用户、收藏、在线事件；**禁止**把 BX ID 当平台 ID；禁止虚构 platform↔BX 映射 | P4-2 可先建 `t_platform_user` 最小表（`platform_user_id VARCHAR(64) PK`、`username` 唯一、`status`、时间；认证字段 P4-5 再补），或按人工决定延后至 P4-5；若建 `legacy_bx_user_id` 仅允许显式绑定且唯一，禁止推断；`t_user_interest` 用 `user_id_type` 区分 | 新增（时机待确认） |
| 4 | 图书标识与跨源关联 | 推荐旧表用 `isbn VARCHAR(20)`；模型资产存在 `bx_book_id`、`model_book_index`、`embedding_index`；四个图书口径；OL 富化 JOIN 命中 0；扩展 5,040 未入库 | ISBN 在 BX 中 10/13 位混杂；直接以 ISBN 做推荐主键容易错配/丢失；模型输出局部索引需映射 | 新推荐明细统一 `book_id VARCHAR(64)` + `book_id_type`，推荐主键写 `bx_book_id`，`isbn13` 仅辅助展示并校验映射；不把 `model_book_index`/`embedding_index` 入业务主键；`t_book_isbn_link` 等 ISBN 归一化表不在 P4-2 强制建，列入后续 | 新表按 `bx_book_id`；旧表不改 |
| 5 | 模型注册与版本表 | 无统一注册表；仅 `model_metrics` 10 行 + 各阶段文件/manifest | 无法记录 checkpoint/配置/指标/训练数据/特征/映射/依赖/状态；无法防替换/回滚 | 新增 `t_model_registry`（字段见 `p4_model_registry_design.md` §3，15 必备字段 + 扩展）、`t_model_deployment`（部署版本/槽位/active/previous）、`t_model_registry_event`（只追加审计）；与旧 `model_metrics` 不迁移、不删除（旧表只读保留） | 新增 3 表 |
| 6 | 推荐批次/明细/理由表 | 仅旧 `t_recommendation`（PK `(user_id, method, rank_no)`，覆盖写） | 无法记录批次状态、模型版本、候选来源、推荐类型、数据版本、回退、理由证据；覆盖写不可审计 | 新增 `t_rec_batch`、`t_rec_item`、`t_rec_reason`（字段见 `p4_recommendation_data_design.md` §2.1–2.3）；旧表 `t_recommendation` **不删不改**，旧接口兼容读取；新接口读新表，无新批次时可显式回退旧表并标记 `legacy` | 新增 3 表 + 兼容旧表 |
| 7 | 用户兴趣状态表 | 无；仅旧 `t_user_profile`（BX 评分聚合，非语义画像）；P2 画像在 `user_semantic_mapping.csv` + `user_semantic_embeddings.npy` 文件 | 无表记录兴趣来源/状态/版本；容易把 P2 静态画像误当实时兴趣 | 新增 `t_user_interest`（字段见 `p4_recommendation_data_design.md` §2.5）：`interest_source`（`p2_offline_static`/`online_behavior`/`none`）、`profile_status`、`semantic_profile_index`、`state_version`、`is_dirty`、时间字段；P4-2 可只建表，P4-3/P4-4 再导入静态画像（只读来自 CSV，不改原文件）；平台新用户 `cold_start`，不虚构 BX 历史 | 新增 1 表 |
| 8 | 行为事件与 outbox 表 | 无事件表；仅 `bx_replay_stats`/`stream_stats` 回放统计；Kafka 仅回放演示 | 没有幂等事件存储、`event_time/received_at` 区分、outbox；不能安全接收在线事件；历史回放易被误当实时 | 新增 `t_behavior_event`（PK `event_id`、`event_time` 与 `received_at` 分离、`source` 区分 `web/api/historical_replay/import`、`processed_status`）与 `t_event_outbox`（同事务写入、topic/status/retry）；P4-2 可先建空表，P4-5 才实现写入与消费；不自动创建 Kafka topic | 新增 2 表（P4-5 启用） |
| 9 | 数据完整性、索引、容量与保留 | 旧表无批次/状态索引；MySQL buffer pool 128 MB；C 盘剩 25–26 GB | 全量推荐批次 68,160×20≈136 万行/批，多批+理由可达数百万行；大事务/无索引查询会拖慢现有 API（`/api/summary` 1.30s、`/api/books` 3.10s，B6） | 按 §3 建索引（`(user_id_type,user_id,recommendation_status,generated_at)`、`(batch_id,user_id,rank_no)` 唯一、`rec_id` 索引等）；生成写入分批 5k–10k 行/事务；不建大 JSON 索引（理由 `evidence_json` 不索引）；默认保留最近 3 个批次、事件 90 天（**待确认**），清理脚本独立且人工确认；单次迁移不复制大模型 | 设计与阈值待确认 |
| 10 | 迁移、兼容、权限、备份与回滚 | 现有库已含 12 表数据；`sql/` initdb 只读挂载、重启不会执行新 SQL；无迁移版本表；`.env` 存 DB 凭据（不得读取/输出秘密） | 直接改旧表/重启容器不会应用新表；误操作可能破坏历史数据；若给新表加外键或 ALTER 旧表会锁表 | P4-2 迁移：先备份（`mysqldump` 到仓库外临时目录并校验）→ 只读记录行数/校验 → 执行 `04_platform_tables.sql`（`mysql` 客户端执行，不重启/不改 compose）→ 校验新表为空/结构正确 → 写入种子仅限新表 → 失败仅 `DROP` **新表**回滚，绝不 `DROP/ALTER` 旧表；迁移 SQL 文件纳入 `sql/04_platform_tables.sql` 以便新环境初始化；应用账号只授予必要 DML，DDL 用管理账号（现状 `student` 权限待只读确认）；不在本阶段执行任何 SQL | 迁移方案设计完成，执行延后 P4-2 |

---

## 3. 新增表总览与字段要点

> 完整字段表见 `p4_recommendation_data_design.md` 与 `p4_model_registry_design.md`；本节给出建表范围、主键、关键约束与旧表关系。所有新表均**不含任何旧表数据修改**。

### 3.1 新增表清单（P4 最小集合，10 张）

| 表 | 用途 | 主键 | 关键索引/约束 | 计划创建阶段 | 与旧表/旧字段关系 |
|---|---|---|---|---|---|
| `t_model_registry` | 模型实验版本登记 | `(model_id, version)` | `artifact_status`/`model_status` 应用层校验；`created_at` | P4-2 建表，P4-1 生成 manifest 后导入 | 不替代 `model_metrics`（旧表保留）；`model_metrics.model_name` 仅旧实验记录，不直接作 `model_id` |
| `t_model_deployment` | 部署版本与业务槽位启用 | `deployment_id` + `deployment_version` | 同 `scope` 仅一个 `active`（应用层/事务保证） | P4-2 建表，P4-3/P4-4 使用 | 无旧对应；旧链路 `t_recommendation.method` 不迁移 |
| `t_model_registry_event` | 注册/发布/回滚/校验失败审计 | `event_id BIGINT AI` | `(model_id, version, created_at)`；只追加 | P4-2 | 无旧对应 |
| `t_rec_batch` | 批次头（状态/模型/来源/数据版本） | `batch_id CHAR(36)` | UNIQUE `request_id`；`idx_user_query`、`idx_model_version`、`idx_status_created` | P4-2 建表，P4-3 写入 | 旧 `t_recommendation` 行无批次；不迁移伪造批次 |
| `t_rec_item` | 推荐明细 | `rec_id BIGINT AI` | UNIQUE `(batch_id, user_id, rank_no)`；`idx_user_latest`、`idx_source` | P4-2 建表，P4-3 写入 | 旧 `rank_no/isbn/score/reason` 对应新 `rank_no/book_id/score/reason`（见 §4） |
| `t_rec_reason` | 推荐理由+证据 | `reason_id BIGINT AI` | UNIQUE `(rec_id, reason_code)`；`idx_batch_user` | P4-2 建表，P4-3 写入 | 旧 `t_recommendation.reason` 仅展示字符串；不直接迁移为结构化理由 |
| `t_user_interest` | 用户兴趣状态快照 | `state_id BIGINT AI` | UNIQUE `(user_id_type, user_id)`；`idx_dirty` | P4-2 建表，P4-3/P4-4 导入静态画像 | 旧 `t_user_profile` 保留（评分聚合，非语义画像）；二者不混用 |
| `t_behavior_event` | 行为事件只追加 | `event_id VARCHAR(64)` | `idx_user_time`、`idx_processing`、`idx_source_type` | P4-2 可先建表，P4-5 启用 | 旧 `bx_replay_stats` 仅为回放统计；回放事件若入库标 `source='historical_replay'` |
| `t_event_outbox` | 事件 outbox | `outbox_id BIGINT AI` | UNIQUE `event_id`；`idx_status_next` | P4-5 启用（P4-2 可建空表） | 无旧对应 |
| `t_platform_user` | 平台用户最小主数据 | `platform_user_id VARCHAR(64)` | UNIQUE `username`；可选 `legacy_bx_user_id` UNIQUE NULL（仅显式绑定） | P4-2 或 P4-5（**待确认**） | 不能从 `bx_users_clean`/`t_user_profile` 自动生成映射；`platform_user_id` 与 `bx_user_id` 隔离 |

> 阶段七 `stage7_implementation_plan.md` 规划的其余表（`t_platform_session`、`t_platform_profile`、`t_platform_rating`、`t_user_favorite`、`t_behavior_stats_minute`、`t_rec_dirty_user`、`t_rec_request_log`、`t_system_config`、`t_book_isbn_link` 等）不在本 P4-0 强制范围：按 P4-4/P4-5/P4-6 实际所需再逐项评审；`t_rec_dirty_user` 首版可由 `t_user_interest.is_dirty` 承担，避免重复表；`t_rec_request_log` 如增加需单独评审，不混入首批建表。

### 3.2 新增表 DDL 设计要点（不执行）

- `t_rec_batch`：
  - `batch_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin`（UUID）或 `VARCHAR(36)`；`request_id VARCHAR(64) NULL` + UNIQUE；
  - `target_scope VARCHAR(16)`、`user_id VARCHAR(64) NULL`、`user_id_type VARCHAR(32) NOT NULL`；
  - `model_id VARCHAR(64)`、`model_version VARCHAR(32)`、`candidate_source VARCHAR(32)`、`recommendation_type VARCHAR(32)`、`recommendation_status VARCHAR(16)`；
  - `generated_at DATETIME(6)`、`recommendation_reason VARCHAR(256)`、`source_data_version VARCHAR(256)`、`generation_config_json JSON`、`model_snapshot_json JSON`；
  - `item_count INT`、`user_count INT`、`top_k SMALLINT`、`error_code VARCHAR(64)`、`error_message VARCHAR(512)`、时间戳、`supersedes_batch_id CHAR(36)`、`created_by VARCHAR(64)`；
  - 索引：`uk_request_id (request_id)`、`idx_user_query (user_id_type, user_id, recommendation_status, generated_at)`、`idx_model_version (model_id, model_version, generated_at)`、`idx_status_created (recommendation_status, created_at)`。
- `t_rec_item`：`rec_id BIGINT UNSIGNED AUTO_INCREMENT PK`、`batch_id CHAR(36)`、`user_id VARCHAR(64)`、`user_id_type VARCHAR(32)`、`rank_no SMALLINT`、`book_id VARCHAR(64)`、`book_id_type VARCHAR(16)`、`isbn13 VARCHAR(13) NULL`、`score DECIMAL(10,6) NULL`、`score_type VARCHAR(32)`、`source_model_id VARCHAR(64)`、`source_model_version VARCHAR(32)`、`candidate_source VARCHAR(32)`、`recommendation_type VARCHAR(32)`、`is_fallback TINYINT(1)`、`fallback_reason VARCHAR(64) NULL`、`reason_available TINYINT(1)`、`source_rank INT NULL`、`created_at DATETIME(6)`；UNIQUE `(batch_id, user_id, rank_no)`；KEY `(user_id_type, user_id, batch_id, rank_no)`、`(source_model_id, source_model_version)`。
- `t_rec_reason`：`reason_id BIGINT UNSIGNED AI PK`、`rec_id BIGINT UNSIGNED`、`batch_id`、`user_id`、`user_id_type`、`rank_no`、`reason_code VARCHAR(64)`、`reason_text VARCHAR(512)`、`reason_source VARCHAR(32)`、`evidence_json JSON`、`created_at`；UNIQUE `(rec_id, reason_code)`；KEY `(batch_id, user_id, rank_no)`。
- `t_user_interest`：`state_id BIGINT UNSIGNED AI PK`、`user_id VARCHAR(64)`、`user_id_type VARCHAR(32)`、`interest_source VARCHAR(32)`、`semantic_profile_index INT NULL`、`profile_status VARCHAR(32)`、`state_version INT UNSIGNED`、`last_event_id VARCHAR(64) NULL`、`last_event_time DATETIME(6) NULL`、`last_recalculated_at DATETIME(6) NULL`、`is_dirty TINYINT(1)`、`top_interest_json JSON NULL`、`updated_at`、`created_at`；UNIQUE `(user_id_type, user_id)`；KEY `(is_dirty, updated_at)`、`(interest_source, profile_status)`。
- `t_behavior_event`：`event_id VARCHAR(64) PK`、`user_id VARCHAR(64)`、`user_id_type VARCHAR(32)`、`session_id VARCHAR(64) NULL`、`event_type VARCHAR(32)`、`book_id VARCHAR(64) NULL`、`book_id_type VARCHAR(16) NULL`、`event_time DATETIME(6)`、`received_at DATETIME(6)`、`source VARCHAR(32)`、`payload_json JSON NULL`、`processed_status VARCHAR(16)`、`processing_note VARCHAR(256) NULL`、`created_at DATETIME(6)`；KEY `(user_id_type, user_id, event_time)`、`(processed_status, received_at)`、`(source, event_type, received_at)`。
- `t_event_outbox`：`outbox_id BIGINT UNSIGNED AI PK`、`event_id VARCHAR(64)`（UNIQUE）、`topic VARCHAR(128)`、`payload_json JSON`、`status VARCHAR(16)`（`pending/sent/failed/dead`）、`retry_count INT`、`next_retry_at DATETIME(6) NULL`、`created_at`、`sent_at NULL`；KEY `(status, next_retry_at)`。
- `t_model_registry` / `t_model_deployment` / `t_model_registry_event`：字段按 `p4_model_registry_design.md` §3；`t_model_registry` 使用 `(model_id, version)` 联合主键 + `JSON` 依赖字段 + `DATETIME(6)` 时间。
- `t_platform_user`：`platform_user_id VARCHAR(64) PK`、`username VARCHAR(64)` UNIQUE、`display_name VARCHAR(64) NULL`、`status VARCHAR(16)`（`active/disabled`）、`legacy_bx_user_id VARCHAR(64) NULL`（UNIQUE，仅显式绑定；**禁止自动映射**）、`created_at`、`updated_at`；认证相关字段（password_hash 等）在 P4-5 单独评审。

> 字符集：所有新表 `utf8mb4`；ID/枚举列可加 `COLLATE utf8mb4_bin` 或 `ascii` 视业务定；金额/分数避免浮点误差用 `DECIMAL`；时间统一 `DATETIME(6)`，应用层统一 UTC；不使用 `TIMESTAMP`（避免隐式时区转换）。

---

## 4. 修改方案（原因 / 新旧字段关系 / 迁移 / 兼容 / 回滚）

> **总原则**：P4 **不修改任何旧表结构、不删除旧表、不重命名旧列、不修改旧数据**；只新增表；旧 `t_recommendation` 继续服务旧接口，新接口优先读新表并在缺失时显式回退旧表。

### 4.1 变更清单

| 编号 | 变更 | 原因 | 新旧字段关系 | 迁移步骤（P4-2 实施） | 兼容策略 | 回滚方案 |
|---|---|---|---|---|---|---|
| M1 | 新增 `t_model_registry`、`t_model_deployment`、`t_model_registry_event` | 统一模型版本/产物/状态/部署/审计；防替换/可回滚 | 旧 `model_metrics`（`model_name, model_version, dataset_split, mae, rmse, recall_at_10, ndcg_at_10, hyperparams, trained_at`）仅作历史实验指标，不映射为注册表主键；新 `t_model_registry` 通过 manifest 重新登记（P4-1） | 建表 → P4-1 manifest 产出后由脚本导入（只读 manifest）→ 不导 `model_metrics` 旧行（如需展示旧指标，API 读旧表/文件） | 旧 `/api/model/metrics` 不改；`ModelsView.vue` 旧硬编码 B7 暂不动（P4-6 处理）；新接口 `/api/models*` feature flag | 仅 `DROP` 新表（`t_model_registry_event`, `t_model_deployment`, `t_model_registry`）；旧 `model_metrics` 未动，无影响 |
| M2 | 新增 `t_rec_batch`、`t_rec_item`、`t_rec_reason` | 支持多模型/批次/状态/理由/审计，替代覆盖写 | 旧 `t_recommendation` 字段映射参考：`user_id`(BIGINT) → 新 `user_id VARCHAR(64)` + `user_id_type='bx_user_id'`；`method='popularity'` → `model_id='rec.popularity'`、`model_version='legacy'`、`candidate_source='popularity'`、`recommendation_type='legacy_popularity'`；`rank_no` → `rank_no`；`isbn` → 需查询统一表映射为 `book_id`(bx_book_id)+`book_id_type='bx_book_id'`，映射不到不得伪造；`score`（cnt/1000 的数值）→ `score` + `score_type='popularity_count'`（注意旧 `score` 是 cnt/1000 舍入，**不能当原始人数**）；`reason` 展示字符串 → 新 `reason_template`/`t_rec_reason.reason_text`（不把旧字符串当结构化证据）；`generated_at` → `generated_at` | 建表 → P4-3 由新生成任务写入，**不迁移旧 33,050 行**（保持原表原样，避免伪造批次/版本）；如需为新接口展示旧数据，由 API 直接读旧表并标 `legacy_popularity` | 旧 `/api/recommend/{user_id}` 继续读旧表；新 `/api/recommendations/{id}` 读新表，缺失回退旧表并显式标记；旧表结构零改动 | 关闭新接口/新生成开关，回旧链路；`DROP` 三张新表；旧表数据始终未被修改 |
| M3 | 新增 `t_user_interest` | 记录兴趣来源/画像状态/版本/dirty；区分 P2 静态与在线行为 | 旧 `t_user_profile`（`user_id, n_ratings, avg_rating, location, method, updated_at`）是评分聚合，不是语义画像，二者不合并、不相除；P2 数据来自 `user_semantic_mapping.csv`（`user_index, bx_user_id, semantic_profile_index, status, num_train_positive, num_semantic_positive_books, semantic_positive_ratio`）与 `user_semantic_embeddings.npy` | 建表 → P4-3/P4-4 只读导入 68,160 条状态元数据（35,306 `has_semantic_profile` 带 `semantic_profile_index`；11,714 `no_semantic_profile`；21,140 `no_train_positive`），导入脚本幂等、不改 CSV | 旧 `/api/users/{id}`（ProfileView）继续读 `t_user_profile`；新 `/api/users/{id}/interest` 读新表并标注静态来源 | `DROP t_user_interest`；旧画像表未动；无数据依赖 |
| M4 | 新增 `t_behavior_event`、`t_event_outbox` | 在线行为接收（规划）、幂等、时间双字段、outbox | 无旧表直接对应；`bx_replay_stats`/`stream_stats` 仅回放统计，**不迁移为事件**；如未来导入历史回放，写新事件表并强制 `source='historical_replay'` | P4-2 可先建空表；P4-5 实现 `POST /api/events` 写入，同事务 outbox；不自动建 Kafka topic | 现有 `/api/stream/replay` 不改；回放统计表继续保留；新事件接口 feature flag 默认关闭 | `DROP t_event_outbox, t_behavior_event`；回放链路未动 |
| M5 | 新增 `t_platform_user`（可选认证扩展表延后） | 在线事件/平台用户/冷启动需要新身份命名空间；`platform_user_id` 当前不存在 | 与 `bx_users_clean.user_id`/`t_user_profile.user_id` **隔离**；`legacy_bx_user_id` 仅人工显式绑定；不自动由 BX 用户生成平台账号 | P4-2 建最小表（或推迟至 P4-5 前）；P4-5 增加认证/会话表时单独评审；不导入 BX 用户为平台账号（除非产品明确要求，另行设计） | 旧 BX 接口不受影响；新接口 `platform_user_id` 在用户创建前返回 404/501 | `DROP` 新增平台用户相关表（若已有注册数据需先备份导出，回滚前人工确认） |
| M6 | 旧 `t_recommendation`、`t_user_profile`、`model_metrics` 等 | — | **不修改**（保留全部列、主键、数据、索引） | 不执行任何 `ALTER/UPDATE/DELETE/TRUNCATE` 于旧表 | 旧 API/前端继续工作；`t_recommendation.reason` 可在未来新接口的 legacy 回退中直接展示，但必须标 `legacy` | 无需回滚（未改） |
| M7 | `sql/04_platform_tables.sql` 文件落地 | 新环境初始化可复现；与 `01/03` 并列 | 仅包含新表 `CREATE TABLE IF NOT EXISTS`，不引用/修改旧表 | P4-2 经人工批准后新增文件；现有库通过 `mysql` 客户端手动执行（**不重启容器、不改 compose 挂载**，因为 initdb 不会对已有数据目录重跑） | 旧环境可忽略；新环境仅首次初始化执行 | 删除 `04_platform_tables.sql` 文件并 `DROP` 新表（需人工确认；不影响旧表） |

### 4.2 `t_recommendation` → 新表字段映射（仅作兼容读取参考，不做数据迁移）

| 旧字段（`t_recommendation`） | 新字段（`t_rec_item` / `t_rec_reason` / `t_rec_batch`） | 说明 |
|---|---|---|
| `user_id BIGINT` | `user_id VARCHAR(64)` + `user_id_type='bx_user_id'` | 旧表仅 BX 用户；新表支持平台 ID，但旧数据映射仅标 BX |
| `method VARCHAR(30)`（`popularity`） | `model_id='rec.popularity'`、`model_version='legacy'`、`candidate_source='popularity'`、`recommendation_type='legacy_popularity'` | 旧表自由文本无法表达版本；legacy 读取固定标识，不伪造成注册版本 |
| `rank_no SMALLINT` | `rank_no SMALLINT` | 一致 |
| `isbn VARCHAR(20)` | `book_id`（`bx_book_id`）+ `book_id_type='bx_book_id'`，`isbn13` 展示 | 需经 ISBN→bx_book_id 映射；映射不到不伪造，legacy 回退保留 `isbn` 原值展示；新生成主键为 `bx_book_id` |
| `score DECIMAL(8,4)`（`cnt/1000`） | `score DECIMAL(10,6)` + `score_type='popularity_count'` | 旧值是缩放值，不能当原始评分人数；legacy 回退照原值返回并注明口径 |
| `reason VARCHAR(200)` | `t_rec_reason.reason_text`（`reason_code='LEGACY_FALLBACK'`、`reason_source='template'`） | 旧字符串原样展示，不升级为伪证据 |
| `generated_at TIMESTAMP` | `t_rec_batch.generated_at DATETIME(6)`（legacy 为 null） | legacy 回退不含批次，响应 `batch_id=null` |
| 无 | `t_rec_batch` 其余字段 | legacy 行不合成批次；新接口显式标记 `legacy_popularity` |

---

## 5. 迁移执行步骤（P4-2 设计；本阶段不执行）

> 以下步骤为后续阶段操作清单，**P4-0 不执行任何一条 SQL/备份/容器操作**。

1. **审批与冻结**：人工批准 P4-2 方案；确认无 Spark/ETL/导出脚本在写库（只读检查进程与日志）；记录当前时间点。
2. **只读盘点**：`SHOW TABLES;`、逐表 `SHOW CREATE TABLE`、`SELECT COUNT(*)`、核对 12 表与行数；若发现未列出表/行数异常 → 停止并报告，不修改。
3. **备份**：对 `practicum` 现有库做逻辑备份到仓库外临时目录（`mysqldump --single-transaction --routines --triggers` 或容器内等效方式），校验备份文件非空且可读；备份路径与大小记录到日志（**不在仓库内保留备份文件，不输出密码**）。
4. **磁盘/内存检查**：确认 C 盘剩余空间满足备份 + 新表增长（当前约 25–26 GB）；确认可用内存 ≥ 0.35 GB，否则不启动。
5. **执行建表**：以管理账号执行 `bigdata-lab/sql/04_platform_tables.sql`（幂等、仅 `CREATE TABLE IF NOT EXISTS` 新表）；**不重启 mysql 容器、不改 compose、不执行旧表 DDL**。
6. **结构校验（只读）**：`SHOW TABLES`、`SHOW CREATE TABLE` 新表、`SHOW INDEX`、确认新表行数为 0、旧表结构与行数与步骤 2 一致（行数允许因现有服务只读查询无变化；如发现旧表变化立即停止报告）。
7. **种子/导入（按阶段分开）**：P4-2 仅建表；P4-3 导入模型注册（来自 P4-1 manifest）、推荐新批次、P2 静态兴趣快照；导入脚本幂等、只写新表、分批提交、失败可重跑；每步记录行数与校验。
8. **验收查询（只读）**：抽样查询新表结构/索引/空表；不写入脏测试数据（如需写入测试，使用事务回滚或在 P4-3 专用测试批次并明确标记，不污染生产数据）。
9. **失败/回滚**：
   - 建表失败/校验异常：停止，`DROP TABLE IF EXISTS` **仅新表**（按依赖逆序：`t_event_outbox`、`t_behavior_event`、`t_rec_reason`、`t_rec_item`、`t_rec_batch`、`t_user_interest`、`t_model_registry_event`、`t_model_deployment`、`t_model_registry`、`t_platform_user`）；旧表未改动，无需恢复；如误触旧表立即停止并报告人工，按备份恢复需另行审批。
   - 新表已有导入数据回滚：先导出/备份新表数据，再 drop（或保留新表仅关闭 feature flag，推荐后者）。
10. **记录**：在 P4-2 验收报告记录执行时间、操作人、备份路径（不记录密码）、前后行数、`SHOW TABLES` 结果、回滚状态。

---

## 6. 权限、运维与安全

- **账号**：当前 compose 配置使用 `MYSQL_USER=student` + `.env` 密码（不得读取/输出 `.env` 内容）；建议 P4-2 起区分：迁移/DDL 使用管理账号，应用运行账号仅授予 `SELECT/INSERT/UPDATE` 新表与旧表只读，禁止 `DROP/ALTER`；是否新增账号需人工确认（不在 P4-0 改 `.env`/compose）。
- **备份**：任何 DDL/批量导入前先备份；备份文件不存放仓库目录、不提交 Git；回滚前验证备份可读。
- **慢查询/负载**：`t_rec_item` 的 `(user_id_type, user_id, batch_id, rank_no)` 覆盖默认查询；避免 `LIKE '%kw%'` 与无索引排序；批量导入分批提交；避开 ETL/Spark 高峰；不增加无索引的 `COUNT(*)` 大查询到在线 API。
- **保留与清理**：推荐批次/明细/理由与事件表的保留期与清理需独立脚本 + 人工确认；清理只针对新表，禁止清理旧表/历史产物/检查点。
- **安全**：新表不存密码明文（认证字段后续定哈希算法）；日志不打印 token/密码/完整 PII；事件 `payload_json` 限制大小（≤4 KB）并过滤敏感字段；API 参数均参数化查询（现有 `api.py` 使用参数化，但 B15 负 OFFSET 等需在 P4-4 修复）。
- **JSON 字段**：MySQL 8.4 支持 JSON；`generation_config_json`/`evidence_json` 仅存储，不建函数索引；查询按 `batch_id/user_id` 索引列，避免全表扫 JSON。

---

## 7. 待人工确认

1. 物理表名是否采用本设计的 `t_*` 命名（`t_rec_batch` 等）还是任务书逻辑名直接作表名；本设计建议 `t_*` 以贴合现有 `t_recommendation`/`t_user_profile` 风格；
2. `t_platform_user` 与认证表在 P4-2 建还是在 P4-5 前建；是否允许 `legacy_bx_user_id` 字段（仅显式绑定）；
3. 是否接受"旧 `t_recommendation` 零迁移、不改结构、新接口 legacy 回退"策略；旧表未来是否迁移/下线（本阶段不决定）；
4. 保留策略默认值：每用户每来源保留 3 个批次、事件 90 天、outbox 7 天；清理是否自动（建议先人工确认）；
5. 是否允许创建新数据库账号（读写分离）或继续使用 `student` 账号（不在 P4 改 `.env`/compose 前提下，P4-2 需明确）；
6. 是否在 P4-2 同时建 `t_event_outbox` 空表（本设计建议建，以便 P4-5 无需再次 DDL），或延后到 P4-5 一并建。
