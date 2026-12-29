# P4-0 · P4 后续实施路线（p4_implementation_plan）

- 阶段：P4-0 工程集成前置审查与总体设计
- 编写日期：2026-12-28（UTC+8）
- 文档性质：**实施计划（全部阶段均未开始）**。本文件只规划 P4-1～P4-7 的目标、范围、步骤、验收、回滚与人工验收点；**不表示任何功能已实现**。
- 全局前提：每阶段开始前做全量哈希快照（沿用 P4-0 快照方法，排除 `.git/node_modules/__pycache__/.idea`）；结束后再次快照比对并报告新增/修改/删除；发现历史资产异常立即停止并报告人工，不自行恢复/覆盖；不重训历史模型、不改阶段一至六/P1/P2/P3 产物、不改旧 SQL 表结构、不安装依赖、不改 Docker Compose/系统环境、不结束未知进程、不使用测试集做训练/模型选择；可用内存 ≥0.35 GB 才启动重任务、<0.20 GB 中止；输出文件默认拒绝覆盖、先写 `.tmp` 再原子重命名；**每阶段完成即停止，等待人工验收，不得自动进入下一阶段**。

---

## 1. 阶段总览与依赖

| 阶段 | 名称 | 核心交付 | 前置依赖 | 主要允许写入位置 | 是否阻塞后续 |
|---|---|---|---|---|---|
| P4-1 | 模型产物登记、manifest 与加载冒烟 | 统一 manifest/SHA256、状态判定、冒烟报告 | P4-0 验收通过 | `stage_semantic/p4/registry/`（新增） | 是（P4-3/P4-4 依赖） |
| P4-2 | 数据库扩展与基础数据导入 | `sql/04_platform_tables.sql`、新表、注册表种子、P2 兴趣状态导入、迁移报告 | P4-1 产出 manifest | `bigdata-lab/sql/04_platform_tables.sql`（新增）、MySQL 新表、`p4/scripts/` | 是（P4-3/P4-4 依赖） |
| P4-3 | 离线推荐生成与批次落库 | 生成适配器/导入器、Popularity 新批次、P2 静态 Top20 批次、（条件）LightGCN/MCCLK 批次、理由 | P4-1、P4-2 | `p4/pipeline/`（新增）、MySQL 新表 | 是（P4-4 查询数据） |
| P4-4 | FastAPI 新契约实现（只读+异步 generate） | `/api/models*`、`/api/recommendations/*`、`/api/recommendation-batches/*`、`/api/users/*/interest`、预测接口 fail-closed；鉴权 dev token | P4-2、P4-3 | `bigdata-lab/app/` 新增模块 + 最小路由挂载（经批准）；`p4/scripts/` 测试 | 是（P4-6 依赖） |
| P4-5 | 行为事件接收与准实时链路预研（可选启用） | `/api/events`、事件表+outbox、平台用户最小表、可选 Kafka relay/consumer（默认关闭、topic 需审批） | P4-2、P4-4 | 新路由/worker 文件（新增）、MySQL 新表、人工批准后的 Kafka topic | 否（可降级为只交付事件表/接口） |
| P4-6 | Vue 前端集成 | 新模型/推荐/批次/兴趣页面，去硬编码，兼容旧 Tab | P4-4（P4-3 数据） | `bigdata-lab/web/src/`（新增/最小修改）、构建产物（人工批准后重建镜像） | 否（可延后） |
| P4-7 | 集成测试、性能/安全审计与最终验收 | 端到端测试报告、资源报告、回滚演练、最终验收报告与快照 | P4-1～P4-6（P4-5 可裁剪） | `p4/reports/`、`p4/design/` 验收文档（新增），不改历史 | 终点 |

**建议裁剪**：若资源/范围受限，P4-5 可先只完成"事件表 + outbox + 接口契约验证"不启用 Kafka；P4-3 的 LightGCN/MCCLK 适配器取决于 P4-1 冒烟结果与人工决策；P4-2 的 `t_platform_user` 可与 P4-5 合并决定，但建表需在事件接口前完成。

---

## 2. P4-1：模型产物登记、manifest 与加载冒烟

- **目标**：为现有实验产物建立统一、不可变、可校验的模型登记清单；区分完整/不完整/缺失；在不训练、不安装依赖、不改容器的前提下完成有限加载冒烟，产出 P4-2/P4-3 可用的 registry 数据与候选模型清单。
- **输入**：P4-0 设计文档与资产清单；各阶段已有 checkpoint/模型/配置/指标/映射/报告；P1/P2/P3 manifest（只读）；历史资产前快照。
- **输出**：
  - `stage_semantic/p4/registry/manifests/<model_id>/<version>.json`（每个登记版本一个不可变 manifest）；
  - `stage_semantic/p4/registry/registry_index.json`（注册表只读索引）；
  - `stage_semantic/p4/registry/checks/p4_1_smoke_report.md` + `p4_1_smoke_results.json`（SHA256/加载/映射/依赖校验结果）；
  - `stage_semantic/p4/reports/p4_1_report.md`（范围、缺失清单、候选建议、资源记录）。
- **允许修改范围**：
  - 允许：仅在 `项目代码/model_datasets/stage_semantic/p4/registry/` 与 `stage_semantic/p4/reports/` 新增文件；只读访问历史文件；使用现有 Python 解释器在只读方式下做小样本冒烟（不安装包、不改环境变量/系统）。
  - 禁止：修改/移动/删除任何已有阶段文件（阶段一至六、P1/P2/P3、`p4/design/` 已有 10 文档亦不改）；重训/微调；连接数据库写入；改 API/前端/Docker/Compose；生成全量推荐/预测；使用测试集标签做模型选择；复制 checkpoint。
- **任务**：
  1. 对清单中每个候选模型计算主产物/配置/指标/关键映射的 SHA256（只读）；核对 `model_registry_design.md` §5 清单，补齐"待 P4-1 计算"的哈希；
  2. 判定 `artifact_status`：完整（主产物+配置/指标可读+所需映射明确）/不完整（缺权重、缺 scaler、缺 bias 数组等）/缺失；对每个缺失项写明证据路径；
  3. 生成 manifest（schema `p4.manifest.v1`）与 `registry_index.json`；不写库；
  4. 冒烟（每模型 1–2 个固定用户/图书、不读测试标签、不写库）：
     - 检查 checkpoint 结构/state_dict 键/维度；
     - 对 LightGCN：验证 state_dict 可在当前可用环境加载（若 Python/torch 版本不满足，记录 `dependency_mismatch`，**不安装依赖、不强行升级**；不把失败写成成功）；
     - 对 MCCLK：核对 `best_checkpoint.pt` 结构（`model_state_dict/knn_state/config`）与配置文件一致；无 CUDA 时记录"未验证 CPU"；
     - 对 Popularity/P2：核对生成/导入所需映射与输入输出字段（P2 静态 CSV 只读抽样、校验 bx_book_id 可映射）；
     - 对阶段二/三/四：核对权重/scaler/bias 是否完整；不完整者标 `unavailable/experimental`，不做假推理。
  5. 输出候选清单：建议 P4-3 首批来源（`rec.popularity`、`rec.semantic_p2_top20`），并给出 LightGCN/MCCLK 是否具备接入条件的明确结论（条件/阻塞）；
  6. 阶段后快照比对（预期：仅 `p4/registry/`、`p4/reports/` 新增文件，历史文件 0 修改/0 删除）。
- **验收标准**：
  - 所有候选模型都有 manifest 或明确的"未登记/缺失"清单，SHA256 可复核；
  - 缺失产物（E2 Ridge 权重、Bias 数组、scaler 等）被如实记录，**没有任何模型被错误标为 `validated/deployed`**；
  - 冒烟未安装依赖、未改环境、未重训、未写库；
  - 前后快照：历史资产 0 修改、0 删除；新增文件均在 `p4/` 新目录；
  - 报告列出可用/不可用模型与阻塞项，供人工决定 P4-2/P4-3 范围。
- **风险**：哈希计算耗时/磁盘 I/O（避开高负载）；加载失败或依赖不匹配（记录不重试安装）；内存不足（先查 ≥0.35 GB，否则只做哈希不做加载）；manifest 路径/哈希写错（二次校验）。
- **回滚**：删除仅 P4-1 新增的 `p4/registry/` 与 `p4/reports/p4_1_*` 文件即可；历史资产未动，无数据回滚。
- **人工验收点**：确认登记清单/缺失清单/候选来源；确认是否允许 P4-3 接入 LightGCN/MCCLK（或仅 Popularity+P2）；确认后方可进入 P4-2（P4-2 不依赖模型接入，可在 P4-1 验收后并行审批）。

---

## 3. P4-2：数据库扩展与基础数据导入

- **目标**：在不修改旧表、不重启/不改容器的前提下，安全创建 P4 新表，导入 P4-1 注册表种子与 P2 静态兴趣状态快照，建立可验证的新数据基础。
- **输入**：P4-1 manifest/registry_index；`p4_database_design.md`、`p4_recommendation_data_design.md`、`p4_model_registry_design.md`；现有 `sql/01-schema.sql`、`03_web_tables.sql`；数据库只读盘点/备份结果。
- **输出**：
  - 新增 `bigdata-lab/sql/04_platform_tables.sql`（仅 `CREATE TABLE IF NOT EXISTS` 新表，幂等，不含旧表 ALTER/DROP）；
  - 新表：`t_model_registry`、`t_model_deployment`、`t_model_registry_event`、`t_rec_batch`、`t_rec_item`、`t_rec_reason`、`t_user_interest`、`t_behavior_event`、`t_event_outbox`、`t_platform_user`（平台用户表是否本阶段建由人工确认）；
  - `p4/scripts/p4_2_import_registry.py`（只读 manifest → 幂等写新表）、`p4_2_import_interest.py`（只读 `user_semantic_mapping.csv` → `t_user_interest` 静态快照；`t_behavior_event`/`outbox` 只建空表不导入）；
  - `p4/reports/p4_2_migration_report.md`（备份位置、前后表清单/行数、校验结果、内存/磁盘记录、回滚状态）。
- **允许修改范围**：
  - 允许：新增 `bigdata-lab/sql/04_platform_tables.sql`；新增 `stage_semantic/p4/scripts/` 与 `p4/reports/` 下文件；经人工批准后对 MySQL **仅执行**新表 DDL 与新表导入；备份到仓库外临时目录。
  - 禁止：修改旧表结构/数据/索引；修改 `sql/01-schema.sql`、`03_web_tables.sql` 或任何旧脚本；修改 `compose.yaml`/`.env`/Docker；重启 mysql/kafka/api/frontend 容器；安装依赖；删除/清理旧数据；写入旧表 `t_recommendation`/`t_user_profile`/`model_metrics`。
- **任务**：
  1. 只读盘点：`SHOW TABLES`、逐表 `SHOW CREATE TABLE`、`SELECT COUNT(*)`；与阶段七 12 表清单核对，异常即停止报告；
  2. 备份：按 `p4_database_design.md` §5 执行逻辑备份到仓库外并验证可读；检查磁盘/内存（C 盘余量、≥0.35 GB 内存）；
  3. 执行 `04_platform_tables.sql`（用 `mysql` 客户端手动执行，**不依赖容器重启/initdb**）；
  4. 只读校验新表结构/索引/空表；确认旧表结构、行数与步骤 1 一致；
  5. 导入注册表种子（来自 P4-1 manifest，初始状态由 P4-1 判定，通常 `experimental/registered/unavailable`；不得未经校验写 `deployed`）；写入注册审计事件；
  6. 导入 P2 静态兴趣快照（68,160 行元数据、35,306 `has_semantic_profile` 填 `semantic_profile_index`；`interest_source='p2_offline_static'`；不生成在线状态，不创建平台用户）；
  7. 输出迁移报告与阶段后快照比对（预期：`04_platform_tables.sql` + `p4/scripts` + `p4/reports` 新增；历史文件 0 修改/0 删除）。
- **验收标准**：
  - 新表结构/索引/唯一键与设计一致；旧表结构/行数前后一致（只读核对）；
  - 备份文件存在且可读（路径记录，不记录密码）；
  - `t_model_registry` 行数与登记清单一致、状态无越权提升；`t_user_interest` 统计与 CSV 一致（35,306/11,714/21,140 等口径核对）；旧表零改动；
  - 迁移脚本幂等、可重跑（不产生重复行）；
  - 前后快照：历史资产 0 修改、0 删除；无意外容器/环境变更。
- **风险**：DDL 误写旧表（用 SQL 审核 + 仅 CREATE 新表；发现立即停止）；备份不可读（先验证再执行）；导入大表导致内存/IO 压力（分批提交；避开高峰）；`t_platform_user` 决策未定（不强行导入 BX 用户）；行数口径差异（以 CSV/实测为准，不造假）。
- **回滚**：
  - 建表后未导入数据：仅 `DROP TABLE IF EXISTS` 新表（逆依赖顺序），旧表未动；
  - 已导入数据：优先保留新表并关闭后续阶段开关；必须回滚时先导出新表备份再 drop；**绝不 DROP/ALTER 旧表**；如误触旧表，停止并报告人工，恢复需另行审批。
- **人工验收点**：确认备份、表清单/行数、注册表/兴趣导入统计、旧表无变化；确认是否进入 P4-3；确认 `t_platform_user`/账号权限等决策。

---

## 4. P4-3：离线推荐生成与批次落库

- **目标**：以离线批处理方式生成可追溯的推荐批次（首批：`rec.popularity` 新批次 + `rec.semantic_p2_top20` 静态导入；条件允许时增加 LightGCN/MCCLK 适配器），写入新表并生成理由证据；不改变旧链路。
- **输入**：P4-1 manifest/校验结果；P4-2 新表与注册表；`export_recommendations.py` 逻辑（只读参考）；P2 `semantic_recommendations_top20.csv`；阶段五/六 checkpoint（如获批准）；映射文件；设计文档。
- **输出**：
  - `stage_semantic/p4/pipeline/` 新脚本：`generate_popularity_batch.py`、`import_p2_semantic_batch.py`、条件性 `generate_lightgcn_batch.py`/`generate_mcclk_batch.py`、公共模块（批次状态机、理由模板、映射校验、分批写入）；
  - 新表数据：`t_rec_batch`/`t_rec_item`/`t_rec_reason` 中的 completed 批次（保留可追溯 batch_id/model_version/source_data_version）；
  - `p4/reports/p4_3_generation_report.md` + 生成校验 JSON（行数/覆盖用户/空结果/回退比例/耗时/资源/样例用户）。
- **允许修改范围**：
  - 允许：在 `p4/pipeline/` 新增脚本；只写 MySQL 新表 `t_rec_batch`/`t_rec_item`/`t_rec_reason`（以及必要读取 `t_model_registry`/映射文件）；输出新报告到 `p4/reports/`；只读历史文件。
  - 禁止：修改 `bigdata-lab/p_book/model/export_recommendations.py` 或任何阶段源码（新逻辑写在新脚本）；写旧 `t_recommendation`/`t_user_profile`/`model_metrics`；重训模型/改 checkpoint/改映射；调用在线 API 作为生成器；修改数据库结构；使用测试集做模型选择；覆盖历史批次（旧批次只置 `superseded`）；在 API 容器内跑生成。
- **任务**：
  1. 实现批次状态机与写入事务：`pending→running→completed/failed`，`request_id` 幂等；同一用户同来源仅一个当前 completed；
  2. **Popularity 新批次**：固定口径写入 `generation_config_json`（如 `top_k=10`、候选 `min_book_cnt=25`/`LIMIT 300`、用户 `min_ratings=20`、排除已读，参照旧脚本并记录与 API `_popular_fallback` 的差异，避免 B5 混用）；输出 `candidate_source='popularity'`、`model_id='rec.popularity'`、`model_version='v1.0.0-legacy'`（或人工确认版本）、`score_type='popularity_count'`、理由 `POPULAR_INTEREST`/证据；只写新表，不写旧表；
  3. **P2 静态导入**：读取 706,120 行 CSV，按 `user_index→bx_user_id` 映射为 `bx_user_id` 批次（`user_id_type='bx_user_id'`），`model_id='rec.semantic_p2_top20'`、`candidate_source='semantic_p2'`、`recommendation_type='offline_batch'`、`score_type='cosine_similarity'`；理由 `SEMANTIC_PROFILE_MATCH` + 证据（`cosine_similarity/embedding_index/semantic_profile_index/profile_source=p2_offline_static`）；标注"静态画像，非动态"；不重算向量、不改原始 CSV；
  4. **冷启动/缺失处理**：无画像用户不得伪造语义结果；如启用回退，用 Popularity 批次并标 `is_fallback=1`/`fallback_reason`；平台用户未建时不生成平台批次；无结果用户明确记录不补假数据；
  5. **条件性 LightGCN/MCCLK 适配器**（仅 P4-1 冒烟通过且人工批准）：实现 `user_index→bx_user_id`、`model_book_index→bx_book_id`、图局部索引映射与输出 Top-N；失败即整批 failed 并记录错误码，不写部分 completed；
  6. 运行策略：先小规模测试批次（如 100 用户）核对，再全量；串行；监控内存/磁盘/MySQL 负载；分批写入 5k–10k 行/事务；
  7. 报告：核对行数/用户覆盖/重复/空分数/越界 ID/旧表未变；阶段后快照。
- **验收标准**：
  - 至少 `rec.popularity` 新批次与 P2 静态导入批次状态 `completed`，元数据/明细/理由三表一致；样例用户可按 `GET /api/recommendations`（P4-4 后）追溯模型版本/来源/理由；
  - 无旧表写入（前后旧表行数不变）；无历史文件修改；
  - 所有输出 `book_id_type='bx_book_id'` 且存在性校验通过；无 NaN/Inf/越界 rank；
  - 回退结果明确标记；P2 结果标注静态来源；无"动态画像/实时"伪造；
  - 资源记录完整；失败批次无残留 completed 状态；
  - 前后快照：历史资产 0 修改/0 删除，新增文件仅 `p4/pipeline/`、`p4/reports/` 与新表数据。
- **风险**：全量 136 万行导致 MySQL 压力（分批+限制首批规模+避开高峰）；映射反用/越界（单元校验+失败中止）；重复/覆盖（唯一键+幂等+旧批次 supersede）；适配器加载依赖/内存（P4-1 结论，未通过不接）；磁盘/内存不足（门限检查）；误写旧表（代码层限制 SQL 目标表 + 迁移后只读核对）。
- **回滚**：
  - 关闭生成功能；新批次可置 `withdrawn`（不删明细，审计保留），或经人工批准 `DELETE` 仅限指定新 batch_id 的明细/理由/批次（先导出备份）；**不动旧表/旧结果**；
  - 适配器代码回退（删除/禁用新脚本）；P4-4 未上线时无在线影响。
- **人工验收点**：抽查至少 3 个用户（活跃/有画像/冷启动/无画像）批次明细与理由；确认覆盖/回退/资源与旧表零改动；确认哪些来源进入 P4-4 展示；批准进入 P4-4。

---

## 5. P4-4：FastAPI 新契约实现（只读查询 + 异步 generate）

- **目标**：在保留旧 14 条路由与旧前端可用性的前提下，新增 10 条契约中的读接口、异步生成接口与兴趣查询；预测接口按模型可用性 fail-closed；不在 API 容器加载模型。
- **输入**：`p4_api_contract.md`；P4-2 新表/数据；P4-3 批次数据；P4-1 注册表；现有 `bigdata-lab/app/api.py`、`db.py`、Dockerfile。
- **输出**：
  - 新增路由模块（建议 `bigdata-lab/app/p4_routes.py` 或 `app/routers/` 下新文件）+ `app/api.py` 最小挂载（仅 `include_router`/注册，不改旧路由逻辑）——**需人工批准后实施**；
  - `p4/scripts/p4_4_contract_smoke.py`（OpenAPI 路由清单、契约样例/错误码/鉴权测试）与 `p4/reports/p4_4_api_report.md`；
  - 产物：`GET /api/models`、`GET /api/models/{model_id}`、`GET /api/models/{model_id}/metrics`、`GET /api/recommendations/{user_id}`、`POST /api/recommendations/generate`、`GET /api/recommendation-batches/{batch_id}`、`GET /api/users/{user_id}/interest`；`POST /api/predictions/rating`、`POST /api/predictions/book-quality` 按模型状态返回明确 501/503/409（不得假分数）；`POST /api/events` 留待 P4-5（契约已定义）。
- **允许修改范围**：
  - 允许：新增路由文件；对 `bigdata-lab/app/api.py` 仅做追加式路由挂载（批准后）；新增 `p4/scripts/`/`p4/reports/`；经人工批准后重启 `api` 容器使代码生效（`docker compose restart api`，不重建/不改镜像/Dockerfile/Compose）；只读/新表读写（generate 建新批次记录，不写旧表）。
  - 禁止：修改旧 14 路由逻辑/返回格式/路径；删除或改旧前端；安装新 Python 包（当前 FastAPI/PyMySQL 足够；若确需新依赖必须停止并另批）；在 API 内加载 torch/numpy/模型；修改数据库结构；调用/启动 Spark/Kafka；改 `.env` 明文密钥（dev token 用环境变量/请求头，不写入仓库文档示例真实值）。
- **任务**：
  1. 路由实现与注册顺序检查：确保新路径不被旧路径遮蔽（对比现有 B1 教训），如 `/api/recommendations/{user_id}` 与 `/api/recommend/{user_id}` 独立；`/api/models/{model_id}` 与 `/api/model/metrics` 无冲突；
  2. 公共层：错误体/错误码、请求校验、`user_id_type`/`book_id_type` 强制、请求 ID、鉴权依赖（Bearer dev token 读环境变量；缺失/错误 401/403）、分页/限量；
  3. 读接口：models/models detail/metrics 从新表 + manifest 读取（metrics 带 `eval_protocol`/`caveats`）；recommendations 默认最新 completed 批次 + 旧表 legacy 回退显式标记；batches 状态/明细分页；interest 读 `t_user_interest` 静态来源并带 caveats；
  4. `POST /recommendations/generate`：鉴权、校验、`request_id` 幂等、冲突 409、创建 `pending` 批次并返回 202；**不执行生成**；worker 未就绪时不产生"永久 pending"（可返回 503 或仅创建由 P4-3 worker 消费的批次，规则在报告中明确并验收）；
  5. 预测接口：根据 `t_model_registry` 判定模型是否可用；当前无可用模型时返回 501/503/409 且不返回假分数；`book-quality` 显式拒绝 `user_id`（422）；`rating` 强制用户+图书；若后续 P4-1/人工提供可用推理路径，则按契约返回 200 并附 caveats（本阶段优先 fail-closed）；
  6. 测试：旧 14 路由回归（只读 GET，状态 200/400 等与基线一致）；新路由契约样例（无数据/有数据/错误/鉴权）；SQL 注入/负值/超大 limit/未知字段；响应不含内部堆栈/SQL/敏感信息；
  7. 资源/日志：检查 api 容器内存（512 MB）与响应时间；不做压测写库；记录 OpenAPI 路径数（14 旧 + 新增）与样例响应。
- **验收标准**：
  - OpenAPI/路由清单包含旧 14 条（行为不变）+ 新契约已实现项；`GET /api/recommendations/{id}?user_id_type=bx_user_id` 能返回 P4-3 批次（含批次/模型版本/来源/理由/回退标记）或显式 legacy 回退；
  - generate 返回 202 + `batch_id`，不阻塞；重复 request_id 幂等；冲突 409；
  - 预测接口对无可用模型返回明确 503/409/501 而非伪造数值；book-quality 拒绝 user_id；
  - 旧前端主要 Tab（Dashboard/Books/Predict/Recommend/Profile/Models/Replay/About）调用旧 API 仍正常（只读检查）；
  - 鉴权行为符合契约（写接口无 token 401）；无新增依赖/容器镜像重建；
  - 前后快照：历史资产 0 修改/0 删除，新增文件仅批准范围。
- **风险**：修改 `api.py` 引入回归（最小挂载 + 旧路由回归测试）；容器重启影响前端（短时不可用，人工批准窗口操作；不重建数据）；API 直连新表慢查询（索引/限量）；`generate` 若 worker 未就绪造成 pending 堆积（规则限制/503）；dev token 泄露（不写仓库/日志）。
- **回滚**：移除追加挂载并回退 `api.py` 到修改前内容（保留 diff 记录）、重启 api 容器；关闭 generate 开关；新表数据保留不动；旧路由/旧表/旧前端未改，服务恢复旧行为。
- **人工验收点**：OpenAPI 清单与样例、旧接口回归、鉴权与错误码、旧前端可用性；确认 P4-5 范围（是否启用事件接口/Kafka）与 P4-6 前端范围后进入下一阶段。

---

## 6. P4-5：行为事件接收与准实时链路预研（可选、默认关闭）

- **目标**：实现事件接收最小闭环（事件表 + outbox + 接口，幂等、时间双字段、来源隔离）并为后续 Kafka 消费/兴趣状态更新做可行性验证；**不冒充实时采集，不承诺秒级**。
- **输入**：`p4_api_contract.md` §10、`p4_recommendation_data_design.md` §2.5–2.6、`p4_database_design.md`（`t_behavior_event`/`t_event_outbox`/`t_platform_user`）、P4-2 新表、P4-4 路由结构、Kafka 现状（2 topic、禁止自动建）。
- **输出**：
  - `POST /api/events` 路由（默认 feature flag 关闭/仅测试启用）；`t_behavior_event` + outbox 事务写入；
  - `p4/stream/` 可选 relay/consumer 原型脚本（若人工批准启用 Kafka；topic 名仅候选 `platform-behavior-events-v1`，**需人工手动创建**）；
  - `p4/reports/p4_5_events_report.md`（事件幂等/时钟/来源/outbox 测试结果，Kafka 评估与资源记录）；
  - 若启用消费：`t_user_interest` 在线更新路径（`interest_source='online_behavior'`、`state_version+1`、`is_dirty=1`）仅对测试平台用户，不改变默认推荐结果，直到独立验收。
- **允许修改范围**：
  - 允许：新增事件路由/worker 脚本（批准后挂载）；写新表 `t_behavior_event`/`t_event_outbox`/`t_user_interest`/`t_platform_user`（测试用户）；经人工批准手动创建 Kafka topic 并启动最小 consumer；`p4/reports/`。
  - 禁止：修改 Kafka 容器/Compose/镜像；自动创建 topic；把历史回放写成 `source='web'`；修改 `t_recommendation`/旧表；修改模型产物/重训；把 Kafka 接入 API 请求线程；默认开启实时路径；未经批准写生产平台用户数据/真实用户行为（无平台用户时不得伪造）。
- **任务**：
  1. 先决条件确认：`t_platform_user` 是否已建/是否允许测试用户；无平台用户则只做事件表/契约测试（`historical_replay`/测试用户）并明确不接 web 流量；
  2. 实现 `POST /api/events`：校验 `event_id` 唯一、`event_time`/`received_at` 分离、`source` 限制、`book_rating` payload、`book_id` 存在性（如校验）；同事务写事件 + outbox；重复返回 202 duplicate；
  3. 消费者/relay 设计原型（若批准）：outbox 轮询/至少一次；consumer 幂等（`event_id`）；更新 `t_user_interest` 与 dirty 标记（或先只做 dry-run 报告）；**不自动生成推荐**（触发生成策略留待评估）；
  4. 历史回放隔离演练：用只读回放样例写 `source='historical_replay'` 测试记录（仅测试/可回滚），验证不进入 `online_behavior` 状态；
  5. 资源评估：Kafka/consumer 内存与磁盘；是否影响现有 9 容器；若资源不足，结论为"不启用 Kafka，仅保留事件表/接口/outbox"；
  6. 阶段报告与快照。
- **验收标准**：
  - 事件接口幂等/校验/时间字段/来源隔离符合契约；默认配置下 web 事件在无平台用户时不可用（返回明确错误/关闭）；
  - outbox 与事件同事务（测试事务回滚/故障注入验证）；无自动 topic 创建；
  - 历史回放数据不用于在线兴趣更新；无伪造实时结论；
  - 若未启用 Kafka，报告明确"仅表/接口，不含消费"；若启用，经人工批准且资源记录完整；
  - 前后快照：历史资产 0 修改/0 删除；旧链路无回归。
- **风险**：平台用户/鉴权未落地（先限制范围）；Kafka 资源/网络/版本问题（不启用则不触碰）；outbox 消息重复（幂等）；误把回放当实时（字段/代码双重隔离）；内存/磁盘压力（最小 consumer/按需启停）。
- **回滚**：关闭事件接口 feature flag/移除路由；停止 consumer（不得杀未知进程，按记录 PID 处理）；保留表与测试数据或经批准清理测试批次；若创建 topic 经批准可删除；旧系统零改动。
- **人工验收点**：确认是否启用 Kafka/topic 及消费；确认平台用户体系；确认事件类型词表与保留期；未通过则 P4-5 仅文档/表交付，不阻塞后续只读功能。

---

## 7. P4-6：Vue 前端集成

- **目标**：为模型注册、推荐结果/批次、兴趣状态提供可视化，去除硬编码指标与不实文案；保留旧 8 个 Tab 不破坏。
- **输入**：P4-4 新 API；P4-3 批次数据；`bigdata-lab/web/src/` 现有组件；`p4_api_contract.md`；阶段七 B3/B4/B7 等缺陷清单。
- **输出**：
  - `web/src/` 新增组件/视图（如 `ModelsRegistryView.vue`、`RecommendationsView.vue`、`InterestView.vue` 或增强现有 Models/Recommend 页面，新增 Tab 需最小修改 `App.vue`）；API 客户端新增调用；
  - `npm run build` 生成新 `dist`（是否重建 frontend 容器需人工批准；当前镜像 `COPY dist`）；
  - `p4/reports/p4_6_frontend_report.md`（功能清单、构建产物、截图/手工检查、旧 Tab 回归、构建前后镜像/磁盘记录）。
- **允许修改范围**：
  - 允许：`bigdata-lab/web/src/` 下新组件与最小路由/Tab 接入；构建 `dist`；经人工批准后重建 frontend 容器；`p4/reports/`。
  - 禁止：修改后端接口/数据库/模型；删除旧 Tab 或旧功能；把硬编码指标带入新页面；把 P2 静态画像展示成实时兴趣；展示未实现模型为可用；改 Compose/系统依赖；未经批准重建镜像。
- **任务**：
  1. 模型页面：调用 `/api/models` 与 `/api/models/{id}`/`metrics`，展示状态、版本、`available_for_generation`、`caveats`、不可用原因；移除/替换 `ModelsView.vue` 硬编码 MLP 0.4845（B7）为接口数据，并显示"NCF 劣于 Bias""MCCLK E5 低于 LightGCN/Popularity R@20""P3 协议不可横比"等边界（或至少不展示误导性排名）；
  2. 推荐页面：显式选择 `user_id_type=bx_user_id`（平台用户未开放时仅 BX）；展示批次 ID/模型/版本/来源/回退标记/理由与证据；支持查看批次状态/明细；生成按钮调用异步 generate 并轮询批次（不假装同步出结果）；旧 `RecommendView` 保留或标注历史；
  3. 兴趣页面：展示 `interest_source=p2_offline_static`、`profile_status`、`semantic_profile_index`、caveats（非实时）；无画像清晰展示；
  4. 兼容：旧 8 Tab 回归检查（Dashboard/Books/Predict/Recommend/Profile/Replay/Models/About 至少核心数据加载正常；B3/B4 旧缺陷若未获批准修复则保留并记录）；
  5. 构建与资源：`npm run build` 前检查磁盘/内存；保留旧 dist 备份/镜像标签以便回滚；不引入新 npm 依赖（若需要先审批）；
  6. 阶段报告与快照。
- **验收标准**：
  - 新页面数据来自真实 API，不硬编码指标/模型效果；状态/版本/来源/回退/理由/caveats 正确显示；
  - 生成异步交互正确（202→轮询批次→completed），不出现同步等待假象；
  - 旧 Tab 可用；构建成功；无新依赖；资源记录完整；
  - 前后快照：历史资产 0 修改/0 删除；新增/修改仅限批准前端范围。
- **风险**：前端构建/镜像重建占磁盘/时间（先检查/备份旧镜像）；修改 `App.vue` 影响旧 Tab（最小改动+回归）；API 慢导致页面卡顿（分页/限量/loading）；文案越界（评审文案）。
- **回滚**：回退 `web/src` 改动并恢复旧 dist/旧镜像标签重建（批准窗口）；后端/数据库未动。
- **人工验收点**：浏览器/接口截图检查、文案与边界核对、旧 Tab 回归、镜像回滚可用；批准进入 P4-7。

---

## 8. P4-7：集成测试、性能/安全审计与最终验收

- **目标**：在不增加新功能、不破坏历史资产的前提下完成端到端测试、资源/性能/安全审计、回滚演练与最终文档，形成可人工验收的 P4 闭环。
- **输入**：P4-1～P4-6 产物与报告；全量快照基线；契约文档；验收标准。
- **输出**：
  - `p4/reports/p4_7_integration_report.md`：端到端用例结果（模型查询→生成→批次→查询→兴趣；旧接口回归）；
  - `p4/reports/p4_7_resource_security_report.md`：内存/磁盘/响应时间/日志/鉴权/输入校验/边界文案检查；
  - `p4/reports/p4_7_rollback_drill.md`：回滚演练记录（仅新表/feature flag/路由/前端 dist，不碰旧表与历史资产）；
  - `p4/design/p4_final_acceptance.md`（或更新 `p4_acceptance_report.md` 的后续验收引用）：最终验收结论与遗留问题；
  - 阶段前后全量快照对比。
- **允许修改范围**：
  - 允许：在 `p4/reports/`、`p4/design/` 新增报告/文档；按批准执行只读测试与测试批次（测试批次使用专门测试用户并标记，可回收）；回滚演练仅限新表/开关/新路由/前端；不改历史资产。
  - 禁止：新功能开发、模型重训、修改旧表/旧路由/历史阶段代码、清理历史文件、修改 Compose/系统环境、使用测试集做调参/模型选择、进入下一大阶段（P5 等）。
- **任务**：
  1. 端到端用例：模型列表/详情/metrics（含不可用/缺失模型）；推荐查询（新批次/无批次 legacy/无结果 404/冷启动回退）；generate 异步与幂等/冲突；批次查询；兴趣查询（有/无画像/平台用户）；预测接口 fail-closed（无用户/含 user_id/模型不可用）；事件接口若实现则重复/时间/来源；鉴权 401/403；
  2. 旧系统回归：旧 14 路由核心 GET（`/api/summary`、`/api/books`、`/api/popular`、`/api/users/{id}`、`/api/recommend/{id}`、`/api/model/metrics`、`/api/meta/system` 等）只读检查；旧 Tab 前端可用；
  3. 资源/性能：记录测试时内存/磁盘；API 响应时间（不压测写库）；生成任务耗时与批量大小；确认无 OOM/磁盘告警；
  4. 安全/合规检查：写接口鉴权、未知字段、SQL 注入尝试（参数化）、超大 limit/负值、错误信息不泄露、日志不带 token/密码/PII；文案边界（NCF vs Bias、MCCLK 非 SOTA、P3 不可横比、P2 静态、历史回放非实时）；
  5. 历史资产保护：全量快照比对（排除新增报告目录），确认历史 920 文件 0 修改/0 删除；P1/P2/P3 manifest 只读复核；
  6. 回滚演练（在批准窗口）：关闭新功能开关/路由回退/前端 dist 回退/新表测试批次撤回，验证旧系统正常；不删除旧数据；演练后恢复或保持关闭状态由人工决定；
  7. 汇总遗留问题与建议（是否进入生产/下一阶段），输出最终验收报告并停止等待人工验收。
- **验收标准**：
  - 端到端/旧回归/安全用例通过或明确记录未通过项；无假数据/伪实时/越界文案；
  - 资源在门限内，无历史资产变化（前后快照 0 修改/0 删除除新增文件）；
  - 回滚演练成功（仅新对象），旧链路可用；
  - 交付文档齐全，结论明确（通过/有条件通过/不通过及修订项）。
- **风险**：测试写入污染（测试用户/批次标记、可回收；不写旧表）；测试时资源超限（先检查、串行）；回滚演练误触旧数据（限定范围+双人核对）；时间/范围蔓延（本阶段不开发新功能）。
- **回滚**：按演练结论关闭新功能/路由/前端并保留旧链路；新表数据保留或按批准回收；历史资产未动。
- **人工验收点**：**最终人工验收**：审阅全部报告、快照比对、问题清单，决定 P4 是否通过及是否进入下一阶段（P5 等另行任务书）。

---

## 9. 跨阶段检查清单（每阶段执行）

1. **开始前**：只读检查 Git 状态；全量快照（保存到仓库外临时目录）；检查内存（≥0.35 GB）、磁盘（建议 ≥8 GB，待确认）；确认上一阶段人工验收意见与允许范围。
2. **执行中**：只读引用历史资产；只写允许目录/新表；输出先 `.tmp` 后原子重命名，不覆盖已有文件；不安装依赖/不改环境/不重启无关容器；任何异常停止并报告。
3. **结束后**：重新全量快照并对比（输出新增/修改/删除数量）；只读复核 P1/P2/P3 manifest 哈希；写阶段报告；提交交付物；**立即停止等待人工验收**，不自动进入下一阶段。

## 10. 待人工确认

1. P4-1 后是否允许 P4-3 接入 LightGCN/MCCLK，或首批只做 Popularity + P2；
2. P4-2 是否创建 `t_platform_user`；是否允许新增数据库账号；是否同意仅新表迁移/旧表零改动；
3. P4-4 是否批准追加式修改 `bigdata-lab/app/api.py` 并重启 `api` 容器；dev token 管理方式；
4. P4-5 是否启用 Kafka 与创建 topic，或仅交付事件表/outbox/接口；
5. P4-6 是否批准 `npm run build` 与 frontend 镜像重建及回滚方式；
6. 是否接受 P4 范围内不补齐/不重训 E2 Ridge、Bias、scaler 等缺失产物，仅如实登记为不可用。
