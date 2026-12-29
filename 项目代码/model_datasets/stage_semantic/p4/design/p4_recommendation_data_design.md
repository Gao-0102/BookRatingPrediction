# P4-0 · 推荐结果、批次与兴趣数据设计（p4_recommendation_data_design）

- 阶段：P4-0 工程集成前置审查与总体设计
- 编写日期：2026-12-28（UTC+8）
- 文档性质：**数据模型设计，未建表、未写库、未生成任何新批次**。物理表名与迁移方案见 `p4_database_design.md`；接口字段见 `p4_api_contract.md`。
- 逻辑表与物理表映射（后文以逻辑名为主，括号给出物理名）：

| 逻辑表（任务书命名） | 物理表名（本设计建议） | 现状 | 用途 |
|---|---|---|---|
| `recommendation_batches` | `t_rec_batch` | 不存在 | 一次推荐生成任务/批次的状态、模型版本、来源、数据版本 |
| `recommendations` | `t_rec_item` | 仅旧表 `t_recommendation`（popularity，无批次） | 按批次+用户+排名的推荐明细 |
| `recommendation_reasons` | `t_rec_reason` | 不存在 | 每条的推荐理由与可验证证据 |
| `model_registry` | `t_model_registry`（+`t_model_deployment`/`t_model_registry_event`） | 不存在 | 模型版本与可用状态，字段见 `p4_model_registry_design.md` |
| `user_interest_state` | `t_user_interest` | 不存在（仅旧表 `t_user_profile`，BX 口径） | 用户兴趣状态快照，区分静态 P2 画像与在线行为 |
| `user_behavior_events` | `t_behavior_event`（+`t_event_outbox`） | 不存在 | 在线/回放行为事件，区分 `event_time` 与 `received_at` |

> 旧表 `t_recommendation`（33,050 行，`method=popularity`，3,305 用户×Top10，主键 `(user_id, method, rank_no)`）与 `t_user_profile`（68,089 行，BX 口径）**保留不动**，新表并存，详见 §7。

---

## 1. 现状问题（为什么需要重新设计推荐数据）

依据 `bigdata-lab/p_book/model/export_recommendations.py`、`bigdata-lab/sql/03_web_tables.sql` 与阶段七审查：

1. `t_recommendation`（`bigdata-lab/sql/03_web_tables.sql`）列仅 `user_id BIGINT, method VARCHAR(30), rank_no SMALLINT, isbn VARCHAR(20), score DECIMAL(8,4) NULL, reason VARCHAR(200) NULL, generated_at TIMESTAMP`，主键 `(user_id, method, rank_no)`；**没有** `batch_id`、`model_id/model_version`（仅有自由文本 `method`）、`candidate_source`、`recommendation_type`、`source_data_version`、状态、过期时间；`reason` 只是单条展示字符串、无结构化证据；`user_id` 为 BIGINT 仅支持 BX 口径；图书用 `isbn` 而非统一的 `bx_book_id`；
2. 导出脚本使用 `INSERT ... ON DUPLICATE KEY UPDATE`（主键 `(user_id, method, rank_no)`），每次导出覆盖旧结果，**无法保留历史批次**、无法比较模型、无法回滚；
3. 只有 `method='popularity'` 一种来源；LightGCN/MCCLK/P2/E3 的离线结果散落在 CSV/JSON，没有统一 schema；
4. 没有推荐理由/证据，前端与接口无法解释"为什么推荐这本书"；若要解释只能靠文案猜测（禁止）；
5. 没有批次状态与幂等记录，未来异步生成无法区分 `queued/running/completed/failed/superseded`；
6. 用户身份只有 BX 口径（`t_user_profile.user_id`、`t_recommendation.user_id` 均为 BX 用户 ID）；`platform_user_id` 不存在，无法支撑平台新用户与在线行为；
7. P2 `semantic_recommendations_top20.csv` 是静态离线结果（35,306 用户×20），没有进入数据库，也没有标明"非动态画像"；
8. 现有 `export_recommendations.py` 的 Popularity 候选口径（用户≥20 评、候选 `LIMIT 300`、Top10）与 API 兜底 `_popular_fallback`（全量 `cnt>=25`）不一致（B5），批次表需固定 `generation_config_json` 以记录口径。

---

## 2. 六张表设计

> 所有表建议：`ENGINE=InnoDB`、`utf8mb4`、时间字段 `DATETIME(6)` 使用 UTC；DDL 在 P4-2 以新文件 `sql/04_platform_tables.sql` 形式落地（本阶段不创建）。

### 2.1 `recommendation_batches`（`t_rec_batch`）

**定义**：一次离线推荐生成任务的批次记录。一个批次可以是"全量用户"（`user_id` 为空，`target_scope='all_users'`）或"单用户/指定用户集"（`user_id` 非空或关联请求参数）。批次的明细在 `recommendations`，理由在 `recommendation_reasons`。

| 字段 | 类型 | 必填 | 默认 | 说明 / 约束 |
|---|---|---|---|---|
| `batch_id` | CHAR(36) | 是 | — | 批次主键（UUID/ULID），全局唯一；创建后不可改 |
| `request_id` | VARCHAR(64) | 否 | NULL | 生成请求幂等键（`POST /api/recommendations/generate` 传入）；唯一索引允许多个 NULL |
| `target_scope` | VARCHAR(16) | 是 | `single_user` | `single_user` / `all_users` / `user_list` / `cold_start_only`（与 `user_id` 是否为空一致） |
| `user_id` | VARCHAR(64) | 否 | NULL | 单用户/用户集批次的目标用户 ID；`all_users` 时为 NULL；**不参与唯一键**，仅表示目标 |
| `user_id_type` | VARCHAR(32) | 是 | — | `platform_user_id` / `bx_user_id`；批次内所有用户统一口径 |
| `model_id` | VARCHAR(64) | 是 | — | 逻辑模型 ID（`rec.lightgcn`、`rec.mcclk_e5`、`rec.popularity`、`rec.semantic_p2_top20` 等） |
| `model_version` | VARCHAR(32) | 是 | — | 实验版本（注册表 `version`），与 `model_id` 联合引用 `t_model_registry`；旧链路基线可填 `legacy` |
| `candidate_source` | VARCHAR(32) | 是 | — | 候选来源：`popularity` / `lightgcn` / `mcclk` / `semantic_p2` / `hybrid_e3` / `legacy_export` / `mixed`（混合批次的明细行用来源字段细分） |
| `recommendation_type` | VARCHAR(32) | 是 | `offline_batch` | `offline_batch` / `cold_start_fallback` / `legacy_popularity` / `realtime_triggered`（**规划，未实现**） |
| `generated_at` | DATETIME(6) | 是 | — | 批次生成时间（实际生成完成/开始时的时间戳，离线生成任务写入） |
| `recommendation_status` | VARCHAR(16) | 是 | `pending` | `pending` / `running` / `completed` / `failed` / `superseded` / `expired` / `withdrawn`；只有 `completed` 且未过期可被查询为当前结果 |
| `recommendation_reason` | VARCHAR(256) | 是 | — | **批次级**生成原因/策略摘要（如 `offline_scheduled:popularity_top10`、`cold_start:popularity_fallback`、`user_request:async_generate`）；单条推荐的理由在 `recommendation_reasons` |
| `source_data_version` | VARCHAR(256) | 是 | — | 生成所用数据/特征/映射版本摘要，如 `train:stage5.train_positive@eb9f8c1f; umap:ac3f…; bmap:9d21…`；完整清单写入 `generation_config_json` 或 manifest |
| `generation_config_json` | JSON | 否 | NULL | 生成参数快照：`top_k`、`candidate_limit`、过滤规则、融合权重、回退策略、是否排除已读、随机种子 |
| `model_snapshot_json` | JSON | 否 | NULL | 生成时模型校验摘要：`artifact_sha256`、`id_mapping_version`、`dependency_version`、`manifest_path`（便于审计，不必每次关联 registry 历史） |
| `item_count` | INT | 是 | 0 | 明细行数（生成完成后回填；失败批次可为 0） |
| `user_count` | INT | 是 | 0 | 覆盖用户数 |
| `top_k` | SMALLINT | 是 | 10 | 每用户最多条数（P4 支持 1–50，默认 10/20 依来源） |
| `error_code` | VARCHAR(64) | 否 | NULL | 世代失败错误码（如 `MODEL_UNAVAILABLE`、`MAPPING_MISMATCH`、`DEPENDENCY_MISMATCH`、`EMPTY_RESULT`） |
| `error_message` | VARCHAR(512) | 否 | NULL | 失败说明（不泄露敏感信息） |
| `created_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) | 记录创建时间 |
| `started_at` | DATETIME(6) | 否 | NULL | 任务开始执行时间 |
| `completed_at` | DATETIME(6) | 否 | NULL | 完成/失败时间 |
| `expires_at` | DATETIME(6) | 否 | NULL | 过期时间；过期批次状态置 `expired`，API 默认不返回 |
| `supersedes_batch_id` | CHAR(36) | 否 | NULL | 若新批次有意替代某旧批次，记录被替代批次；旧批次置 `superseded`（保留不删） |
| `created_by` | VARCHAR(64) | 否 | `system` | 触发者（`system`/`admin`/`scheduler`/未来 `event_trigger`） |

**索引 / 约束**：
- PK `(batch_id)`；
- UNIQUE `uk_request_id (request_id)`；
- KEY `idx_user_query (user_id_type, user_id, recommendation_status, generated_at)`；
- KEY `idx_model_version (model_id, model_version, generated_at)`；
- KEY `idx_status_created (recommendation_status, created_at)`；
- CHECK（应用层优先，MySQL 8 可加）：`recommendation_status`、`recommendation_type`、`candidate_source`、`target_scope` 枚举合法；`recommendation_status='completed'` 时 `item_count>=0`；
- 业务约束：同一 `(user_id_type, user_id, model_id, candidate_source)` 同时至多一个 `completed` 且未过期的"当前批次"（由生成任务事务中把旧批次置 `superseded` 保证，不依赖唯一索引，因为全量批次 `user_id=NULL` 多行）。

**批次粒度决策**：`batch_id` 代表一次生成任务；API 生成单用户时 `target_scope='single_user'` 且 `user_id` 填该用户；全量重算时 `target_scope='all_users'`、`user_id=NULL`，明细行携带每用户 `user_id`。这样既满足任务书"批次字段含 `user_id`"的要求，也支持全量批处理，不会为 68,160 个用户建 68,160 条批次头记录。

### 2.2 `recommendations`（`t_rec_item`）

**定义**：批次内某用户的一条推荐明细；`rank_no` 从 1 开始连续。

| 字段 | 类型 | 必填 | 默认 | 说明 / 约束 |
|---|---|---|---|---|
| `rec_id` | BIGINT UNSIGNED | 是 | AUTO_INCREMENT | 明细代理主键（供理由表引用） |
| `batch_id` | CHAR(36) | 是 | — | 所属批次，逻辑外键 `t_rec_batch.batch_id` |
| `user_id` | VARCHAR(64) | 是 | — | 用户 ID（口径见 `user_id_type`） |
| `user_id_type` | VARCHAR(32) | 是 | — | `platform_user_id` / `bx_user_id` |
| `rank_no` | SMALLINT | 是 | — | 排名，从 1 开始；同一批次同一用户唯一 |
| `book_id` | VARCHAR(64) | 是 | — | 图书标识值；须配合 `book_id_type` 解释 |
| `book_id_type` | VARCHAR(16) | 是 | `bx_book_id` | `bx_book_id` / `isbn13` / `isbn10`（P4 推荐主键统一为 `bx_book_id`，其他仅作展示/校验） |
| `isbn13` | VARCHAR(13) | 否 | NULL | 展示/跨源核对用（可空，须与 `book_id` 对应关系在生成时校验） |
| `score` | DECIMAL(10,6) | 否 | NULL | 模型原始分数（LightGCN 内积/相似度/余弦等）；不同模型分值不可直接横比，必须结合 `score_type` |
| `score_type` | VARCHAR(32) | 是 | — | `popularity_count` / `cosine_similarity` / `lightgcn_score` / `mcclk_score` / `hybrid_score` / `rule_score` |
| `source_model_id` | VARCHAR(64) | 是 | — | 实际产出该条的模型/策略 ID（混合批次中可与批次头不同，如 `strategy.e3_hybrid` 下条目来自 `rec.lightgcn` 或 `rec.popularity`） |
| `source_model_version` | VARCHAR(32) | 是 | — | 实际来源模型版本 |
| `candidate_source` | VARCHAR(32) | 是 | — | 本条来源：`popularity` / `lightgcn` / `mcclk` / `semantic_p2` / `hybrid_e3` / `fallback_popularity` |
| `recommendation_type` | VARCHAR(32) | 是 | `offline_batch` | 与批次类型一致或更细（如 `cold_start_fallback`） |
| `is_fallback` | TINYINT(1) | 是 | 0 | 是否为回退结果（冷启动/模型不可用/无个性化批次） |
| `fallback_reason` | VARCHAR(64) | 否 | NULL | 如 `COLD_START_POPULARITY`、`MODEL_UNAVAILABLE`、`NO_USER_PROFILE`、`LEGACY_FALLBACK` |
| `reason_available` | TINYINT(1) | 是 | 0 | 是否有结构化理由（0/1；P4-3 应保证重要来源为 1） |
| `source_rank` | INT | 否 | NULL | 在该来源原始候选中的排名（便于融合审计） |
| `created_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) | 写入时间 |

**索引 / 约束**：
- PK `(rec_id)`；
- UNIQUE `uk_batch_user_rank (batch_id, user_id, rank_no)`；
- KEY `idx_user_latest (user_id_type, user_id, batch_id, rank_no)`；
- KEY `idx_batch_rank (batch_id, user_id, rank_no)`；
- KEY `idx_source (source_model_id, source_model_version)`；
- 业务约束：`(batch_id, user_id)` 必须与批次头 `user_id_type` 一致；`book_id_type='bx_book_id'` 时 `book_id` 必须能在图书映射/统一表校验存在（生成时校验，失败批次整体或该行拒绝）；`score` 为 NaN/Inf 禁止写入；
- 数量估算：全量 68,160 用户 × Top20 = 1,363,200 行/批次；Top10 = 681,600 行；单批次写库需分批（每批 5,000–10,000 行）。

### 2.3 `recommendation_reasons`（`t_rec_reason`）

**定义**：推荐理由与可验证证据；一条明细可有 1–N 条理由（建议 1 条主理由 + 可选 1 条辅助证据）。**禁止编造模型注意力/因果解释**。

| 字段 | 类型 | 必填 | 默认 | 说明 / 约束 |
|---|---|---|---|---|
| `reason_id` | BIGINT UNSIGNED | 是 | AUTO_INCREMENT | 主键 |
| `rec_id` | BIGINT UNSIGNED | 是 | — | 关联 `t_rec_item.rec_id`（逻辑外键；物理外键待 P4-2 评估） |
| `batch_id` | CHAR(36) | 是 | — | 冗余便于按批次查询 |
| `user_id` | VARCHAR(64) | 是 | — | 冗余便于按用户查询 |
| `user_id_type` | VARCHAR(32) | 是 | — | 同上 |
| `rank_no` | SMALLINT | 是 | — | 冗余 |
| `reason_code` | VARCHAR(64) | 是 | — | 枚举/受控词表：`COLLABORATIVE_NEIGHBOR`（协同）、`SEMANTIC_PROFILE_MATCH`（语义画像）、`POPULAR_INTEREST`（热门/兴趣）、`COLD_START_POPULARITY`、`MODEL_UNAVAILABLE_FALLBACK`、`NO_USER_PROFILE_FALLBACK`、`LEGACY_FALLBACK`、`DIVERSE_RESULT`、`HYBRID_FUSION` 等 |
| `reason_text` | VARCHAR(512) | 是 | — | 面向用户的模板化说明，例如"与你兴趣相近的读者也喜欢这本书（基于阶段五 LightGCN 离线结果）"；不得写"AI 深度理解你的内心"等无依据表述 |
| `reason_source` | VARCHAR(32) | 是 | `template` | `template` / `score_rule` / `strategy_rule`；若未来模型可提供可验证归因再扩展 `model_attribution` |
| `evidence_json` | JSON | 是 | — | 可复核证据（只放离线产物真实存在的字段）：如 `{"cosine_similarity":0.712,"embedding_index":123,"semantic_profile_index":45,"profile_source":"p2_offline_static"}`、`{"popularity_score":1234,"rating_count":50,"fallback":true}`；LightGCN 仅存 `{"lightgcn_score":0.83,"graph_local_user":12,"graph_local_book":345}`，**不伪造邻居/特征归因** |
| `created_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) | 写入时间 |

**索引 / 约束**：
- PK `(reason_id)`；
- KEY `idx_rec (rec_id)`；
- KEY `idx_batch_user (batch_id, user_id, rank_no)`；
- UNIQUE `uk_rec_code (rec_id, reason_code)`（同条同原因只保留一条，避免重复）；
- 业务约束：`reason_code` 不在词表内拒绝写入；`reason_text` 与 `evidence_json` 必须一致；无证据时只能写 `reason_source='template'` 的通用说明，不得暗示模型因果。

### 2.4 `model_registry`（`t_model_registry`）

字段、状态机、manifest、回滚详见 `p4_model_registry_design.md`。与推荐数据的关联：
- `recommendation_batches(model_id, model_version)` 和 `recommendations(source_model_id, source_model_version)` 逻辑引用 `t_model_registry`；
- 生成前校验：模型存在、`model_status IN ('validated','deployed')`、`artifact_status='complete'`、SHA256 与 manifest 一致；任一不满足批次失败并写 `error_code`；
- 批次的 `model_snapshot_json` 固化生成时的模型校验摘要，避免 registry 后续状态变化影响历史批次解读；
- 不把 registry 当"在线推理注册中心"：它只服务离线生成与元数据查询。

### 2.5 `user_interest_state`（`t_user_interest`）

**定义**：每个用户一行当前兴趣状态快照，显式区分**静态离线语义画像**与**在线行为更新（规划）**。当前无真实在线兴趣状态；P2 画像可导入为 `p2_offline_static`。

| 字段 | 类型 | 必填 | 默认 | 说明 / 约束 |
|---|---|---|---|---|
| `state_id` | BIGINT UNSIGNED | 是 | AUTO_INCREMENT | 主键（内部使用） |
| `user_id` | VARCHAR(64) | 是 | — | 用户 ID |
| `user_id_type` | VARCHAR(32) | 是 | — | `platform_user_id` / `bx_user_id`；当前仅后者有 P2 静态数据 |
| `interest_source` | VARCHAR(32) | 是 | `none` | `p2_offline_static` / `online_behavior`（规划）/ `none`；**禁止把静态画像写成 `online_behavior`** |
| `semantic_profile_index` | INT | 否 | NULL | P2 `user_semantic_mapping.csv` 的 `semantic_profile_index`（0..35,305）；仅 `p2_offline_static` 且 `bx_user_id` 可填 |
| `profile_status` | VARCHAR(32) | 是 | `none` | `has_semantic_profile` / `no_semantic_profile` / `no_train_positive` / `none` / `cold_start`；与 `user_semantic_mapping.csv.status` 对齐 |
| `state_version` | INT UNSIGNED | 是 | 1 | 状态版本；每次重算/更新递增；用于并发更新与增量消费幂等 |
| `last_event_id` | VARCHAR(64) | 否 | NULL | 最后应用到该状态的 `event_id`（在线更新用；静态导入为 NULL） |
| `last_event_time` | DATETIME(6) | 否 | NULL | 最后应用事件的 `event_time` |
| `last_recalculated_at` | DATETIME(6) | 否 | NULL | 最近一次画像/状态重算时间 |
| `is_dirty` | TINYINT(1) | 是 | 0 | 是否需要重算/重新生成推荐（规划中的 `t_rec_dirty_user` 可合并/独立） |
| `top_interest_json` | JSON | 否 | NULL | 可验证的兴趣摘要，如 `{"top_books":[{"bx_book_id":123,"cosine":0.71}],"source":"p2_offline_static"}`；无数据为 NULL，不编造 |
| `updated_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) ON UPDATE | 更新时间 |
| `created_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) | 创建时间 |

**索引 / 约束**：
- PK `(state_id)`；
- UNIQUE `uk_user (user_id_type, user_id)`；
- KEY `idx_dirty (is_dirty, updated_at)`；
- KEY `idx_profile (interest_source, profile_status)`；
- 当前导入规则（设计）：从 `user_semantic_mapping.csv` 导入 68,160 行状态元数据，其中 35,306 个 `has_semantic_profile` 填 `semantic_profile_index` 与 `interest_source='p2_offline_static'`；11,714 `no_semantic_profile`、21,140 `no_train_positive` 仅记录状态，不生成向量，不冒充有画像；平台新用户无 BX 历史时写 `cold_start` / `none`，禁止复用他人画像或伪造映射。

### 2.6 `user_behavior_events`（`t_behavior_event`）

**定义**：接收到的用户行为事件（在线接收为规划，当前未实现；支持导入历史回放但必须标注 `source`）。事件只追加，不更新/删除；幂等键 `event_id`。

| 字段 | 类型 | 必填 | 默认 | 说明 / 约束 |
|---|---|---|---|---|
| `event_id` | VARCHAR(64) | 是 | — | 客户端/调用方生成的全局唯一 ID（推荐 UUID）；重复提交幂等 |
| `user_id` | VARCHAR(64) | 是 | — | 用户 ID（按 `user_id_type` 解释） |
| `user_id_type` | VARCHAR(32) | 是 | `platform_user_id` | 新事件应为 `platform_user_id`（平台用户体系落地后）；`bx_user_id` 仅用于导入/回放，**不得**用于在线行为 |
| `session_id` | VARCHAR(64) | 否 | NULL | 会话标识（可选） |
| `event_type` | VARCHAR(32) | 是 | — | `book_view` / `book_click` / `favorite_add` / `favorite_remove` / `book_rating` / `search` / `recommendation_impression` / `recommendation_click`（受控词表；首批 P4 可只支持前 4 类，需人工确认） |
| `book_id` | VARCHAR(64) | 否 | NULL | 行为关联图书；`book_view/book_click/favorite_*/book_rating` 必填 |
| `book_id_type` | VARCHAR(16) | 否 | NULL | `bx_book_id` / `isbn13` / `isbn10`；有 `book_id` 时必填 |
| `event_time` | DATETIME(6) | 是 | — | **事件发生时间**（客户端/业务时钟） |
| `received_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) | **服务端接收时间**（API 写入时生成）；与 `event_time` 分离，便于检测时钟偏差/延迟 |
| `source` | VARCHAR(32) | 是 | `web` | `web` / `api` / `historical_replay` / `import`；历史回放必须为 `historical_replay`，不得冒充实时采集 |
| `payload_json` | JSON | 否 | NULL | 扩展字段：`rating`（1–10）、`position`、`query`、`page`、`client_version` 等；不存敏感信息 |
| `processed_status` | VARCHAR(16) | 是 | `pending` | `pending` / `processed` / `failed` / `ignored`；当前无 consumer，统一 `pending` |
| `processing_note` | VARCHAR(256) | 否 | NULL | 失败/忽略原因 |
| `created_at` | DATETIME(6) | 是 | CURRENT_TIMESTAMP(6) | 入库时间（与 `received_at` 接近但独立记录） |

**索引 / 约束**：
- PK `(event_id)`；
- KEY `idx_user_time (user_id_type, user_id, event_time)`；
- KEY `idx_processing (processed_status, received_at)`；
- KEY `idx_source_type (source, event_type, received_at)`；
- 校验：`event_time` 不得晚于 `received_at` 超过允许时钟偏差（建议 5 分钟，超出拒绝或标记，待确认）；过旧事件（如 >90 天）默认拒绝在线写入或标 `ignored`；`book_rating` 的 `payload.rating` 必须在 1–10；`favorite_remove` 必须存在先前 `favorite_add` 或幂等处理；**同一 `event_id` 重复提交返回已存在，不覆盖原记录**；
- 与 outbox：同事务写 `t_event_outbox`（`event_id` 唯一、`topic`、`payload`、`status`、`retry_count`）；P4-0 仅设计，不建表。

### 2.7 逻辑表关系图

```mermaid
erDiagram
  t_model_registry ||--o{ t_rec_batch : "model_id+version"
  t_rec_batch ||--o{ t_rec_item : "batch_id"
  t_rec_item ||--o{ t_rec_reason : "rec_id"
  t_platform_user ||--o{ t_user_interest : "platform_user_id"
  t_platform_user ||--o{ t_behavior_event : "platform_user_id"
  t_behavior_event ||--o| t_event_outbox : "event_id"
  t_platform_user ||--o{ t_rec_batch : "single_user target"
  t_rec_batch ||--o{ t_behavior_event : "impression/click ref(可选payload)"
```

> `t_platform_user` 为后续新增平台用户主表（字段与迁移见 `p4_database_design.md` §3）；当前不存在，因此图中与平台用户相关的连线均为**设计关系**。

---

## 3. 数据写入与读取规则

### 3.1 写入（离线生成 worker，P4-3）

1. 校验模型：`t_model_registry` 中 `model_status IN ('validated','deployed')` 且 `artifact_status='complete'`；校验 manifest SHA256、映射版本；失败直接建 `failed` 批次并写 `error_code`，不写任何明细。
2. 创建批次头：`batch_id`、`request_id`（幂等）、`model_id/model_version`、`candidate_source`、`recommendation_type`、`generation_config_json`、`source_data_version`；初始 `pending`；
3. 执行生成：`running` → 分批生成明细；生成过程中不删旧批次；
4. 成功：单事务（或分批提交）写明细/理由，回填 `item_count/user_count`，置 `completed`，`completed_at`；
5. 同一用户同一来源发布新批次时，将旧 `completed` 批次置 `superseded`（保留明细与理由供审计），**禁止 `DELETE`**；
6. 失败：写 `failed` + `error_code`，已有部分明细（若有）不得标记为 completed；重试创建新 `batch_id`（或复用同一 request_id 仅在失败状态下允许，需明确规则：建议同一 `request_id` 在 `failed` 后可重试并生成新 batch_id 或原 batch 置重试记录，P4-3 定）。
7. 幂等：同一 `request_id` 已存在且状态为 `pending/running/completed` 时，`POST /generate` 返回已存在批次信息，不重复创建（`409` 或 `202` + existing，契约见 API 文档）。

### 3.2 读取（FastAPI，P4-4）

- `GET /api/recommendations/{user_id}?user_id_type=...`：
  - 默认取该用户最新 `completed`、未过期、槽位已发布（`deployed`）的批次明细，按 `rank_no` 排序；
  - 若指定 `batch_id` 则校验批次属于该用户/覆盖该用户且 `completed`；
  - 若无新批次：可按显式回退规则读取旧 `t_recommendation`（仅 `bx_user_id`），响应 `batch_id=null`、`fallback=true`、`recommendation_type='legacy_popularity'`、`model_id='rec.popularity'`、`model_version='legacy'`；若也无旧结果 → 404 `NO_RECOMMENDATION`；不得伪造结果。
- `GET /api/recommendation-batches/{batch_id}`：返回批次头 + 状态 + 摘要（`item_count/user_count`）+ 可选明细（分页/限量）；非 `completed` 批次返回状态说明而非完整列表（或 `items=[]` + `status`）。
- 排序与去重：同一用户多条理由/多条策略批次的选择规则固定为"按已发布槽位优先级 → 最新 completed 批次 → rank_no"；不同模型分数禁止混排（除非由融合策略生成独立 `hybrid_e3` 批次并在条目中标 `source_model_id`）。

### 3.3 保留与容量

- 推荐明细：全量 Top20 单批次约 136 万行；若保留 3 个批次 ≈ 409 万行；理由同量级（1 条/行时）≈ 136 万行/批次；MySQL 容器 buffer pool 128 MB，写入需分批并在低峰执行（详见 `p4_risk_assessment.md`）。
- 建议保留策略（**待人工确认**）：每用户每来源保留最近 3 个 `completed/superseded` 批次，其余置 `expired` 并定期归档/清理（P4-3 不自动删历史，先提供清理脚本设计）；事件表默认保留 90 天，outbox 已发送保留 7 天。
- 清理不得影响旧 `t_recommendation` 与历史实验产物；清理动作需独立脚本 + 人工确认，不在生成任务中顺手删除。

---

## 4. 与旧表及现有 API 的兼容

| 现有对象 | 现状 | P4 处理（设计） | 兼容/回滚 |
|---|---|---|---|
| `t_recommendation` | PK `(user_id, method, rank_no)`，仅 popularity，`ON DUPLICATE KEY UPDATE` 覆盖写 | **不改结构、不删数据**；旧导出可继续运行（或改为写新表）；新接口默认读新表，缺失时显式回退旧表并标 `legacy_popularity` | 若新链路失败，关闭 feature flag 回到旧接口 `/api/recommend/{user_id}` |
| `t_user_profile` | 68,089 行，BX 口径，含 68,160 映射覆盖的用户子集（实际 68,089） | 保留；不写入平台用户；新 `t_user_interest` 独立 | 旧 ProfileView 继续读 `/api/users/{id}` |
| `model_metrics` | 10 行，无 LightGCN/MCCLK；`ModelsView.vue` 硬编码 MLP 0.4845（B7） | 保留；新 `/api/models/{id}/metrics` 从 manifest/指标 JSON 读取并带协议与 caveats | 旧 `/api/model/metrics` 暂保持；P4-6 改前端后逐步下线硬编码 |
| `/api/recommend/{user_id}`、`/api/recommend/popular` | 旧接口；后者被前者遮蔽（B1） | P4-4 不删除旧路由；新增契约路由 `/api/recommendations/{user_id}`；修复 B1 列入后续阶段（不属 P4-0） | 旧前端继续可用；新契约可并行验证 |
| `export_recommendations.py` | 仅 popularity；`BUILDERS={"popularity": build_popularity}` | P4-3 新增适配器/新导出脚本，不修改历史阶段脚本除非人工批准；新脚本写新表 | 旧脚本保留；关闭新开关即回旧链路 |
| P2 静态 Top-20 CSV | 706,120 行，静态文件 | P4-3 导入为新表批次（`model_id=rec.semantic_p2_top20`、`recommendation_type=offline_batch`、`candidate_source=semantic_p2`），标记非动态画像 | 原始 CSV 只读，不修改 |

---

## 5. 十个关键问题回答

1. **为什么不能只存 `book_id + score`？**
   只存两列无法回答：结果由哪个模型/版本/数据版本生成、是离线批次还是回退、候选来源是什么、为何推荐、是否过期、能否回滚与审计。因此必须把"批次（模型/版本/来源/数据版本/状态）+ 明细（排名/分数/来源/回退标记）+ 理由（模板/证据）"分层存储；`score` 还必须带 `score_type`，避免把 popularity 次数与 cosine 相似度、LightGCN 内积混为一谈。

2. **批次粒度如何确定？全量还是单用户？**
   `batch_id` 代表一次生成任务；`target_scope` 区分 `single_user/all_users/user_list/cold_start_only`；`user_id` 在单用户/用户集批次可填，全量批次为 NULL，明细行必带 `user_id`。这样避免 6.8 万条批次头，又能让单用户触发（未来事件触发/API 生成）有独立批次可追踪；`request_id` 做接口幂等键。

3. **如何区分离线批量结果、冷启动回退与未来实时触发？**
   用 `recommendation_type`（`offline_batch`/`cold_start_fallback`/`legacy_popularity`/`realtime_triggered`）+ 明细 `is_fallback/fallback_reason` + 批次 `candidate_source` + `created_by`（`scheduler`/`admin`/未来 `event_trigger`）四个维度显式标记。当前只实现离线批量；`realtime_triggered` 仅保留枚举，未实现前不得写入。

4. **同一用户多模型/多策略结果如何共存与选择？**
   共存：不同 `model_id/candidate_source` 各自建批次，互不覆盖；旧批次置 `superseded` 但保留。选择：API 默认取"已发布部署槽位优先级最高 → 最新完成 → 未过期"的批次；允许查询参数指定 `model_id`（用于对比展示，但响应必须标明来源，不可把不同模型分数混排为同一榜单）。融合策略（E3）作为独立策略批次生成，条目中用 `source_model_id` 标注实际来源，不能伪称某单一模型产出。

5. **模型版本如何绑定到结果？**
   批次头写 `model_id/model_version`，明细写 `source_model_id/source_model_version`，批次 `model_snapshot_json` 固化生成时 manifest SHA256/映射版本/依赖版本；`t_model_registry` 为模型事实源。生成前强制校验模型 `validated/deployed` + 产物 SHA256；校验失败不产明细。历史批次不因 registry 状态变更而改写归属。

6. **推荐理由如何存储并防止"编造解释"？**
   `t_rec_reason` 用受控 `reason_code` + 模板化 `reason_text` + `evidence_json` + `reason_source`。证据只能引用离线产物中真实可复核字段：P2 的 `cosine_similarity`/`embedding_index`/`semantic_profile_index`、Popularity 的 `popularity_score`/`rating_count`、LightGCN 的 `lightgcn_score` 与图局部索引；**无模型可验证归因时不写"因为模型关注了你的…"**。对 `fallback` 结果必须写 `COLD_START_POPULARITY` 等明确原因，不能包装成个性化推荐。

7. **冷启动与回退如何表达？**
   用户侧：`t_user_interest` 的 `profile_status` 区分 `has_semantic_profile/no_semantic_profile/no_train_positive/none/cold_start`；平台新用户默认 `cold_start`，不假定有 BX 历史、不虚构 platform↔BX 映射。结果侧：回退批次 `recommendation_type='cold_start_fallback'`、明细 `is_fallback=1`、`fallback_reason='COLD_START_POPULARITY'`，`source_model_id='rec.popularity'`；若连 Popularity 也不可用则失败/空结果并带错误码，不返回假数据。

8. **如何支持审计与回滚？**
   批次/明细/理由只追加不覆盖；被替代批次仅改状态 `superseded`，明细保留；失败批次保留 `error_code`；`t_model_registry_event` 记录发布/回滚/校验失败。回滚部署只影响后续生成，历史批次仍按当时 `model_version` 解释。旧表 `t_recommendation` 不删，可对照审计。定期归档前需人工确认。

9. **如何与旧 `t_recommendation` 兼容与迁移？**
   旧表保留且不改结构；新数据写新表；API 先读新表，缺失时（仅 `bx_user_id`）显式回退旧表并标注 `legacy_popularity`。迁移不采用"一次性重命名/删旧表"，而是双写/双读过渡（P4-3 可先导入 Popularity 新批次 + P2 静态 Top20，P4-4 增加新接口，P4-6 前端切换），任何一步失败可关闭开关回旧链路。旧表数据无需迁移为历史批次，避免伪造 `batch_id` 与版本。

10. **数据量、并发与幂等如何处理？**
    - 幂等：生成用 `request_id` 唯一键；事件用 `event_id` 主键；消费端用 `event_id` 幂等更新 `state_version`。
    - 并发：同一 `request_id` 重复请求返回已有批次；同一用户同一来源同时只允许一个 `running` 生成任务（应用层锁/唯一约束 + 事务）；批次完成时旧批次 `superseded` 在同一事务更新状态。
    - 容量：单批次 68,160×Top20≈136 万明细；MySQL 128 MB buffer pool 下必须分批写入（5k–10k/批）并避开现有 Spark/ETL 高峰；保留 3 个批次并按需清理；事件表按 90 天保留（待确认）。磁盘剩余 25–26 GB，单批次明细+理由约数百 MB 量级，不复制大模型文件。

---

## 6. 待确认事项

1. `recommendation_batches` 采用"一次任务一行、全量批次 `user_id` 为空"的粒度是否接受（备选：每用户每批次一行，但全量会膨胀 6.8 万行/次）；
2. 首批 P4-3 生成来源清单：是否只做 `rec.popularity` + `rec.semantic_p2_top20` 静态导入，还是同时做 LightGCN/MCCLK 适配器（取决于 P4-1 冒烟与资源）；
3. 事件 `event_type` 首批支持词表、时钟偏差阈值（5 分钟）、事件保留天数（90 天）与批次保留数（3 个）；
4. 平台用户 ID 体系是否在 P4-4/P4-5 落地（决定 `user_id_type='platform_user_id'` 何时可用）；
5. 推荐理由文案模板与受控词表由谁审定（避免夸大/不实表述）；本设计默认模板只陈述可验证依据（协同/语义/热门/回退）。
