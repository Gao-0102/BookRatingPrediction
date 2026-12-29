# P4-0 · 系统总体架构与推荐数据流设计（p4_system_architecture）

- 阶段：P4-0 工程集成前置审查与总体设计
- 编写日期：2026-12-28（UTC+8）
- 文档性质：**设计文档**。本文中的"当前状态"来自只读源码/配置/报告核查；标注"设计/规划/未实现"的内容均为后续阶段方案，**不是已完成功能**。
- 关联文档：`p4_asset_inventory.md`（资产与 ID）、`p4_model_responsibility.md`（模型职责）、`p4_model_registry_design.md`、`p4_recommendation_data_design.md`、`p4_api_contract.md`、`p4_database_design.md`、`p4_risk_assessment.md`、`p4_implementation_plan.md`、`p4_acceptance_report.md`

---

## 1. 设计前提与不可越过的边界

1. **不推翻现有离线架构**：阶段一至阶段八形成的"离线清洗 → 离线训练/实验 → 离线导出 → MySQL → FastAPI 只读查询 → Vue 展示"仍是工程系统的主干。P4 只做**增量扩展**（模型登记、批次化推荐结果、契约化接口、事件表与可选的准实时链路），不改写既有 Spark/清洗/训练实现。
2. **在线查询与离线计算分离**：当前 `bigdata-lab/app/api.py` 只查询 MySQL 表，不加载任何模型、不执行推理（证据：`bigdata-lab/app/api.py` 全文 318 行；`docker/api/Dockerfile` 未安装 torch/numpy/pandas；`bigdata-lab/docker/api/Dockerfile` 与 `compose.yaml` 的 `api` 服务）。因此本文绝不把 API 描述为"在线推理服务"。
3. **历史回放 ≠ 实时采集**：现有 Kafka 链路只有历史评分回放（`bigdata-lab/app/api.py` 的 `/api/stream/replay` 与 `bigdata-lab/p_book/stream/` 回放脚本，Kafka 主题为回放用途），属于**离线演示**，不是在线行为接收。任何实时链路的描述必须标注"规划/未实现"。
4. **不把离线实验产物等同于在线服务**：阶段五 LightGCN、阶段六 MCCLK、P2 语义 Top-20、P3 E3 混合策略均为**离线产物**；P3 E3 是策略而非已训练独立模型；P2 用户画像是静态离线聚合结果，不是动态在线画像。
5. **不修改历史资产与系统代码**：本阶段仅编写设计文档；不建表、不写接口、不改 Docker/Compose/前端、不加载模型。
6. **YAGNI 与资源约束**：宿主机可用内存约 0.40–0.84 GB、C 盘剩约 25–26 GB、API 容器限额 512 MB/0.5 CPU（证据：`项目代码/stage7_system_audit/stage7_system_audit.md` 资源实测章节；`bigdata-lab/compose.yaml`）。架构必须能在该约束下运行，重模型不进入在线请求路径。

### 1.1 六类环节的定义

| 环节类别 | 含义 | 是否可在用户请求时发生 | 本项目当前是否有 |
|---|---|---|---|
| 离线批处理 | 对全量/增量数据做清洗、特征、训练样本、结果导入等批任务 | 否 | 是（Spark/脚本） |
| 离线训练 | 使用历史数据训练模型并保存 checkpoint/权重 | 否 | 是（阶段二/三/四/五/六、P1 编码器、P2 聚合） |
| 离线结果生成 | 加载已训练模型/策略，批量生成推荐或预测结果并写入存储 | 否 | 部分（仅 Popularity 已写 `t_recommendation`；其余未接入） |
| 在线行为接收 | 接收前端/服务端上报的用户行为事件并持久化 | 是 | **否**（仅历史回放演示） |
| 在线兴趣状态更新 | 根据新事件增量更新用户兴趣状态/触发重算 | 是（或准实时） | **否**（P2 为静态离线画像） |
| 在线推荐查询 | 响应前端请求，读取已生成结果/元数据并返回 | 是 | 是（旧 FastAPI 只读查询 MySQL，不含推理） |

---

## 2. 总体分层架构

```mermaid
flowchart TB
  subgraph SRC["数据源（离线）"]
    BX["Book-Crossing 原始 CSV<br/>Books/Ratings/Users"]
    OL["Open Library 在线采集 2,443 本<br/>+ 磁盘扩展集 5,040 本（未入库）"]
    ZD["bookcrossing_zhengda 文本/简介<br/>（旧 BERT 向量未用于 P1）"]
  end

  subgraph OFF["离线处理层（批处理）"]
    SPARK["Spark 清洗/聚合<br/>p_book/spark/*.py"]
    DS["规范化数据集<br/>model_datasets/processed + splits"]
    SEM["P1/P2/P3 语义实验<br/>MiniLM 编码 / 画像 / 评估"]
  end

  subgraph TRAIN["离线训练与评估层"]
    M2["阶段二/三 书级口碑模型<br/>Ridge/MLP/TF-IDF"]
    M4["阶段四 评分预测<br/>Bias / NCF NeuMF"]
    M5["阶段五 推荐<br/>LightGCN / BPR-MF / ItemKNN / Popularity"]
    M6["阶段六 推荐<br/>MCCLK v2.1 E1/E2/E4/E5"]
  end

  subgraph REG["模型产物与注册层（P4 设计）"]
    ART["不可变产物：checkpoint/config/<br/>metrics/mapping（SHA256 清单）"]
    REGT["模型注册表 model_registry<br/>实验版本/部署版本/状态（设计）"]
  end

  subgraph GEN["离线推荐生成层（P4 设计，部分已有）"]
    GENP["Popularity 生成器<br/>export_recommendations.py（已有）"]
    GENA["模型适配器（规划）<br/>LightGCN / MCCLK / P2 Top20 / E3 策略"]
    FUSE["排序/融合/冷启动回退<br/>（策略层，规则+模板理由）"]
    JOBS["异步生成任务 worker（规划）"]
  end

  subgraph STORE["存储层"]
    MYSQL["MySQL（practicum）<br/>旧表 12 张 + 新表（设计）"]
    FILES["本地/HDFS 文件产物<br/>checkpoint、映射、报告"]
    KAFKA["Kafka（当前仅回放）<br/>后续 topic 规划"]
  end

  subgraph SERVE["在线服务层"]
    API["FastAPI（只读 MySQL，无推理）<br/>现有 14 条 GET + P4 新接口（设计）"]
    VUE["Vue3 + ECharts 前端<br/>现有 8 个 Tab + P4 新页面（设计）"]
  end

  subgraph RT["在线行为与准实时链路（规划，默认关闭）"]
    EV["POST /api/events（设计）<br/>user_behavior_events + outbox"]
    RELAY["outbox relay / Kafka producer（规划）"]
    CONS["consumer → 兴趣状态/脏用户（规划）"]
  end

  BX --> SPARK
  OL --> SPARK
  ZD --> DS
  SPARK --> DS
  DS --> SEM
  DS --> M2
  DS --> M4
  DS --> M5
  DS --> M6
  M2 --> ART
  M4 --> ART
  M5 --> ART
  M6 --> ART
  SEM --> ART
  ART --> REGT
  REGT --> GENA
  REGT --> GENP
  GENA --> FUSE
  GENP --> FUSE
  FUSE --> JOBS
  JOBS --> MYSQL
  JOBS --> FILES
  MYSQL --> API
  FILES --> API
  API --> VUE
  VUE -. "用户行为（规划）" .-> EV
  EV --> MYSQL
  EV -. "outbox" .-> RELAY
  RELAY -. "Kafka（规划）" .-> KAFKA
  KAFKA -. "消费（规划）" .-> CONS
  CONS -. "兴趣状态/触发重算（规划）" .-> MYSQL
  CONS -. "触发离线生成（规划）" .-> JOBS
```

图例说明：
- 实线框/实线箭头：**当前已存在**的组件或数据流，或 P4 明确设计的"离线生成 → MySQL → API → Vue"主干；
- 虚线箭头：**规划中、尚未实现**的在线行为/准实时链路；
- `Kafka（当前仅回放）` 与 `Kafka（规划）` 是同一套容器实例的不同用途，必须分开表述，禁止把当前回放当作实时采集。

### 2.1 分层职责与现状对照

| 层级 | 组成（现状/设计） | 当前是否可用 | 证据/缺口 |
|---|---|---|---|
| 数据源层 | BX CSV、OL 在线 2,443、OL 扩展 5,040、zhengda 文本 | 可用（离线） | `bigdata-lab/data/`、`项目代码/openlibrary_collector/expanded_dataset/`、`项目代码/bookcrossing_zhengda/`；扩展集未入库 |
| 离线处理层 | Spark 清洗（`clean_bookcrossing.py`、`clean_openlibrary.py`、`build_features.py`）、阶段一规范化、P1/P2/P3 | 已实现 | `bigdata-lab/p_book/spark/`、`项目代码/model_datasets/`；OL 等值 JOIN 缺陷 B2、扩展集未入库 B17 |
| 离线训练与评估层 | 阶段二/三口碑、阶段四评分、阶段五 LightGCN、阶段六 MCCLK、P1 编码器、P2 画像 | 实验完成/部分 | `项目代码/model_experiments/rating_prediction/`、`model_datasets/stage3_text/`、`stage4_ncf/`、`stage5_lightgcn/`、`stage6_mcclk/`、`stage_semantic/`；阶段三 E2 权重未保存、阶段四 Bias 参数未保存 |
| 模型产物与注册层 | 文件产物 + manifest；`model_registry` 表与统一清单 | **未实现**（当前仅部分阶段有 manifest） | 仅有 P1 `results/file_manifest.json`、P2 `results/p2_manifest.json`、P3 `p3/results/p3_manifest.json`、阶段六 `checkpoint_manifest.json`；无统一模型注册表 |
| 离线推荐生成层 | 现有 `export_recommendations.py`（仅 Popularity）；P2 Top-20 CSV；P3 评估排名 CSV | **部分实现** | `bigdata-lab/p_book/model/export_recommendations.py`；`t_recommendation` 仅 `method=popularity`（阶段七审查：33,050 行、3,305 用户×Top10）；LightGCN/MCCLK/P2/E3 无适配器、无批次表写入 |
| 存储层 | MySQL 12 表 + 文件系统产物 + Kafka（回放） | MySQL/文件可用；Kafka 仅演示 | `项目代码/stage7_system_audit/stage7_system_audit.md`；新表与 outbox 未建 |
| 在线服务层 | FastAPI 14 条 GET；Vue 8 个 Tab | 可用（只读旧表） | `bigdata-lab/app/api.py`；`bigdata-lab/web/src/App.vue` 与组件；无鉴权/写接口/模型加载 |
| 在线行为与准实时层 | 事件接口、outbox、Kafka 生产/消费、兴趣状态更新 | **未实现** | 阶段七规划 `stage7_implementation_plan.md` 的 P3-A/P3-B；本 P4-0 仅设计 |

---

## 3. 端到端数据流：13 个环节

下表覆盖任务书要求的 13 个环节。"状态"严格使用：**已实现 / 部分实现 / 未实现（设计）**；"环节类型"对应 §1.1 六类。

| # | 环节 | 环节类型 | 当前状态 | 实现载体 / 证据 | 输入 → 输出 | 工程化缺口 |
|---|---|---|---|---|---|---|
| 1 | 数据接入与原始文件落盘（BX 三表、OL 采集结果、扩展集） | 离线批处理 | 已实现（数据就位） | `bigdata-lab/data/bookcrossing/{Books,Ratings,Users}.csv`；`bigdata-lab/data/openlibrary/`；`项目代码/openlibrary_collector/expanded_dataset/` | 原始 CSV/JSONL → 本地文件 | OL 扩展集 5,040 本未入 MySQL（B17）；无增量采集调度 |
| 2 | Book-Crossing 清洗与基础入库（Spark） | 离线批处理 | 已实现 | `bigdata-lab/p_book/spark/clean_bookcrossing.py`、`clean_openlibrary.py`；`sql/01-schema.sql`；MySQL `bx_books_clean` 270,930、`bx_ratings_clean` 383,793、`bx_users_clean` 278,189、`ol_books_clean` 2,443 | 原始 CSV → 清洗表 | `ol_books_clean.average_rating` 全 NULL（B16）；`02-features.sql` 缺失（DDL 分散在脚本中） |
| 3 | Open Library 富化与统一图书主表构建 | 离线批处理 | 部分实现 | `p_book/spark/build_features.py`；`项目代码/model_datasets/processed/unified_books.csv`（270,997 行，23 列）；`cleaned_descriptions.jsonl`（36,044 唯一非空） | OL/BX/zhengda → 统一图书与简介 | 等值 JOIN 命中 0（B2）；`feat_books.ol_enriched=1` 仅 26 行（B16）；四个图书口径不统一（A1/A2） |
| 4 | 训练/评估样本构建（口碑 split、阶段四交互、阶段五图、P1 语义语料、P2 画像样本） | 离线批处理 | 已实现 | `model_datasets/splits/book_rating_{train,validation,test}.csv`（5,121/1,097/1,099）；`stage4_ncf/data/`；`stage5_lightgcn/data/train_positive.csv`（213,559 行）；`stage_semantic/embeddings/encoding_corpus.jsonl`、`user_semantic_mapping.csv` | 清洗表/统一表 → 固定划分、图边、语义语料 | 阶段四 49,556 条显式评分无法关联（保留在原始文件）；各阶段 ID 映射版本需登记 |
| 5 | 离线模型训练（口碑/评分/推荐/语义编码/画像聚合） | 离线训练 | 已实现（阶段六为实验性训练器；部分产物不完整） | 阶段二/三 `model_experiments/rating_prediction/`、`stage3_text/`；阶段四 `stage4_ncf/`；阶段五 `stage5_lightgcn/`；阶段六 `stage6_mcclk/training_v2_1/`；P1 `stage_semantic/model/`（all-MiniLM-L6-v2） | 训练样本 + 配置 → checkpoint/权重/向量 | **阶段三 E2 Ridge 权重未保存**；**阶段四 Bias 数组未保存**（仅 global_mean、lambda）；阶段三 `StandardScaler` 未保存；阶段五/六训练环境与 API 容器不同 |
| 6 | 离线评估与产物固化（指标、报告、manifest、SHA256） | 离线批处理 | 已实现（P1/P2/P3 最完整） | P1 `results/file_manifest.json`（31 文件）；P2 `results/p2_manifest.json`（23 文件）；P3 `p3/results/p3_manifest.json`（58 文件）+ `p3_validation_report.json`（40/40）；阶段四/五/六 `reports/metrics_summary.json` / `final_test_v2_1/` | 模型 + 固定测试集 → 指标 JSON/报告/清单 | 阶段二/四/五/六无统一 manifest 格式；阶段五映射/训练数据哈希未在阶段五报告完整记录（B18）；`model_metrics` 表仅 10 行、无 LightGCN/MCCLK（B7） |
| 7 | 模型产物登记与版本管理（manifest → registry） | 离线批处理（管理动作，非训练） | **未实现（本阶段设计）** | 设计见 `p4_model_registry_design.md`；现状仅文件+部分 manifest | 产物清单（路径/SHA256/配置/指标/映射/依赖）→ `model_registry` + 不可变 manifest | 无统一 `model_id/version/status`；无产物完整性校验与回滚机制 |
| 8 | 离线候选生成（Popularity / LightGCN / MCCLK / P2 Top20 / E3 策略） | 离线结果生成 | 部分实现 | 已有：`export_recommendations.py`（Popularity 写入 `t_recommendation`）；`stage_semantic/predictions/semantic_recommendations_top20.csv`（706,120 行静态 Top-20）；阶段五/六评估候选与排名；`p3/predictions/` E3 离线结果 | 模型 checkpoint/静态结果 + 用户集 → 候选列表 | LightGCN/MCCLK 无导出适配器；P2 是静态文件非在线画像；E3 非独立模型且 `e3b_executed=false`；无统一输出 schema |
| 9 | 融合、排序、业务规则与冷启动回退 | 离线结果生成 | 部分实现（研究策略） | P3 E3 混合策略（layer 1–6，规则+回退）；现有 `_popular_fallback`（与导出 Popularity 口径不一致，B5）；MCCLK/LightGCN 冷用户回退 Popularity（`stage5_lightgcn/cold_start_analysis.json`、阶段六 final_test） | 多来源候选/分数 → 最终 Top-N + 回退标记 | P4 需把规则工程化：来源权重、去重、过滤、可解释理由；冷启动不能依赖不存在的 BX 历史 |
| 10 | 推荐结果批量落库（批次/明细/理由） | 离线结果生成 | 部分实现（仅旧表 popularity） | `bigdata-lab/p_book/model/export_recommendations.py`（主键 `(user_id, method, rank_no)`，`INSERT ... ON DUPLICATE KEY UPDATE`）；`t_recommendation` 33,050 行均为 `popularity` | 生成结果 → MySQL 表 | 旧表无 batch/model_version/candidate_source/type/source_data_version/理由；新表未建（设计见 `p4_recommendation_data_design.md`、`p4_database_design.md`） |
| 11 | 在线推荐查询（API 读取已生成结果/元数据） | 在线推荐查询 | 已实现（旧接口，只读 MySQL）；新接口未实现 | `bigdata-lab/app/api.py` 14 条 GET：`/api/recommend/{user_id}`、`/api/recommend/popular`（被遮蔽 B1）、`/api/books`、`/api/model/metrics` 等 | 请求（user_id 等）→ MySQL 查询 → JSON | **不加载模型、不推理**；B1 路由遮蔽、B6 无缓存（`/api/summary` 1.30s、`/api/books` 3.10s）、B14 关键词过滤恒真、B15 负 OFFSET 500、无鉴权/请求日志/写接口 |
| 12 | 前端展示与用户交互（Vue3/ECharts） | 在线推荐查询（展示） | 已实现（旧 8 Tab） | `bigdata-lab/web/src/App.vue`（Dashboard/Books/Predict/Recommend/Profile/Replay/Models/About）；`RecommendView.vue` 选 BX 活跃用户（≥50 评）；`PredictView.vue` 调 `/api/predict/baseline`；`ModelsView.vue` 硬编码 MLP 0.4845（B7） | API JSON → 图表/列表/表单 | 无模型注册/批次/兴趣/事件页面；ProfileView 兴趣勾选仅文案（B3）；BooksView 图表复用旧 DOM（B4）；改前端需 `npm run build` + 重建容器（`COPY dist`） |
| 13 | 在线行为接收与兴趣状态更新（事件 → 兴趣 → 触发重算） | 在线行为接收 + 在线兴趣状态更新 | **未实现**（当前 Kafka 仅历史回放） | 现有：`bigdata-lab/app/api.py` `/api/stream/replay`、`p_book/stream/` 回放、`compose.yaml` Kafka 服务（仅 streaming profile）、`bx_replay_stats`/`stream_stats` 表；规划：阶段七 `stage7_implementation_plan.md` 的 P3-A/P3-B | 用户行为 → 事件表/outbox → Kafka → 消费 → 兴趣状态/脏用户 → 触发离线生成 | 无 `POST /api/events`、无 event/outbox/interest 表、无 producer/consumer、Kafka 现有 2 topic 且禁止自动建 topic；P2 画像是静态离线结果，不能充当动态状态 |

### 3.1 六类环节的落点汇总

| 环节类型 | 对应环节 # | 一句话现状 |
|---|---|---|
| 离线批处理 | 1、2、3、4、6（以及 7 的管理动作） | 清洗/样本/评估链路已跑通；统一产物登记与 OL 富化有缺口 |
| 离线训练 | 5 | 阶段二至六 + P1/P2 训练/编码已完成；部分模型权重/参数不完整 |
| 离线结果生成 | 8、9、10 | 仅 Popularity 已生成并写旧表；LightGCN/MCCLK/P2/E3 尚无工程适配器与批次落库 |
| 在线行为接收 | 13（前半） | 未实现；现有 Kafka 只做历史回放 |
| 在线兴趣状态更新 | 13（后半） | 未实现；P2 用户语义画像是离线静态结果 |
| 在线推荐查询 | 11、12 | 已有只读查询 API 与前端；不执行在线推理，新契约未实现 |

---

## 4. 推荐流程图

### 4.1 当前已实现的离线链路（事实）

```mermaid
flowchart LR
  A["Spark 清洗<br/>bx_books_clean / bx_ratings_clean / t_user_profile"] --> B["export_recommendations.py<br/>build_popularity：用户≥20 评，候选 LIMIT 300，Top10"]
  B --> C["MySQL t_recommendation<br/>method='popularity'，33,050 行 / 3,305 用户"]
  C --> D["FastAPI GET /api/recommend/{user_id}<br/>只读查询，不加载模型"]
  C --> E["FastAPI GET /api/recommend/popular<br/>（当前被 /{user_id} 遮蔽返回 422，B1）"]
  D --> F["Vue RecommendView<br/>选 BX 活跃用户（≥50 评）展示 Top10"]
  E -. "路由修复前不可达" .-> F
  A -. "Kafka 历史回放（演示）" .-> G["stream 回放脚本<br/>/api/stream/replay（不是实时采集）"]
```

关键事实：
- 已实现链路只覆盖 **Popularity 单策略**，用户 ID 是 **BX 用户 ID**（`t_user_profile`、`t_recommendation.user_id` 均为 BX 口径，阶段七审查）。
- 前端 `RecommendView.vue` 只允许选 BX 活跃用户（≥50 评），没有平台用户注册/登录/冷启动入口。
- `t_recommendation` 无批次、模型版本、候选来源、推荐类型、理由字段；导出脚本使用 `ON DUPLICATE KEY UPDATE` 覆盖写，无法保留历史批次。

### 4.2 P4 目标：当前可实现的工程链路（设计，未实现）

```mermaid
flowchart TB
  subgraph OFF1["① 模型登记（离线，P4-1/P4-2）"]
    M1["模型产物 + manifest<br/>SHA256/配置/指标/映射/依赖"] --> R1["model_registry<br/>实验版本 + 部署版本 + 状态"]
  end
  subgraph OFF2["② 离线推荐生成（P4-3）"]
    R1 --> P1["适配器：Popularity（已有脚本包装）"]
    R1 --> P2["适配器：LightGCN<br/>checkpoint + graph_builder 局部索引"]
    R1 --> P3["适配器：MCCLK E5<br/>checkpoint + kNN/KG 视图（待评估）"]
    R1 --> P4["导入器：P2 静态语义 Top-20<br/>（bx_user_id 对齐；非动态画像）"]
    R1 --> P5["策略：E3 混合<br/>（规则实现，非独立模型；e3b 未执行）"]
    P1 --> S["融合/去重/过滤/冷启动回退<br/>输出 item + reason + evidence"]
    P2 --> S
    P3 --> S
    P4 --> S
    P5 --> S
    S --> B["批次任务 worker（异步）<br/>写 recommendation_batches /<br/>recommendations / recommendation_reasons"]
  end
  subgraph DB["③ 存储"]
    B --> DB1["MySQL 新表（设计）<br/>批次/明细/理由/注册表/兴趣/事件"]
    OLD["MySQL 旧表 t_recommendation<br/>保留只读兼容，不覆盖"]
  end
  subgraph ON["④ 在线服务（P4-4）"]
    DB1 --> A1["FastAPI 新契约<br/>/api/models*、/api/recommendations/*、<br/>/api/recommendation-batches/*、<br/>/api/predictions/*、/api/users/*/interest"]
    OLD -. "兼容桥接/回退" .-> A1
    A1 --> W["Vue 新页面（P4-6）<br/>模型/推荐/批次/兴趣"]
  end
  subgraph EV["⑤ 在线行为（P4-5，规划，默认关闭）"]
    W -. "POST /api/events" .-> E1["user_behavior_events + outbox"]
    E1 -. "relay → Kafka → consumer" .-> E2["user_interest_state / 脏用户<br/>触发重新生成"]
    E2 -. "准实时（分钟级）" .-> B
  end
```

**链路边界（必须坚持）**：
1. ①→②→③ 全部是**离线批处理**；② 可被定时任务或 P4-5 的事件触发，但执行体仍是离线 worker，不是在 API 请求里加载模型。
2. ④ 只读 MySQL（模型元数据、已生成推荐、批次状态、兴趣状态快照），**不直接加载 checkpoint、不做在线前向推理**；`POST /api/recommendations/generate` 只负责创建异步任务并返回 202，不允许同步跑模型。
3. ⑤ 是后续扩展，**当前未实现**；即使实现也应先落 outbox 再经 Kafka，且需人工批准建 topic。历史回放数据不得写入 `source='web'` 的实时事件流。
4. 旧表 `t_recommendation` 与新表并存：旧接口保持可读，新接口优先读新表；旧表不在 P4 中删除或改结构。

### 4.3 各模型进入工程链路的现实条件

| 模型/产物 | 离线产物状态 | 能否直接用于离线生成 | 进入在线查询的条件（设计） | 证据 |
|---|---|---|---|---|
| Popularity | 已有导出脚本与 `t_recommendation` 结果 | **能**（旧链路已实现） | 已有 `/api/recommend/{id}`；需修 B1/B5 并接入新批次表 | `export_recommendations.py`；阶段七审查 B1/B5 |
| 阶段五 LightGCN | `checkpoints/lightgcn_final.pt`（36,510,057 B，SHA256 `787b35f2…`）；`graph_builder.py` 局部索引（warm 用户 0..47,019、图书 0..95,590） | 需**新写离线导出适配器**（加载 state_dict、映射 user_index/book_index → bx_book_id） | 不需要在线加载模型；只需离线生成 Top-N 写入新表 | `stage5_lightgcn/checkpoints/lightgcn_final.pt`；`graph_builder.py`；`models/lightgcn.py` |
| 阶段六 MCCLK E5 | `training_v2_1/runs/formal/E5_MCCLK_BCE_no_KG/grid/lr0.001_reg0.001/best_checkpoint.pt`（48,199,280 B）；v2.1 项目适配版；kNN 仅 top-10,000、KG 以作者为主 | 需新写适配器，并先验证 checkpoint 结构与依赖（torch 版本不同） | 同上（离线生成）；不得宣称原版 MCCLK 或 SOTA | `stage6_mcclk/final_test_v2_1/`、`checkpoint_manifest.json`、`training_v2_1/trainer.py` |
| P2 语义 Top-20 | 706,120 行静态 CSV（35,306 用户，每用户 20 本）；cosine 相似度；排除训练交互 | **能作为静态离线结果导入**（不需要加载 MiniLM） | 直接导入新表；必须标注 `candidate_source=semantic_p2`、`recommendation_type=offline_batch`，并注明"非动态画像" | `stage_semantic/predictions/semantic_recommendations_top20.csv`；`p2_validation_report.md` |
| P3 E3 混合策略 | P3 评估产物（逐用户排名 CSV），`e3b_executed=false`、`is_pure_semantic=false`、`fallback_used=true` | 不能当作独立模型加载；可在 P4-3 用规则复现策略并重新生成（需单独验收） | 仅作为生成策略/回退层，不作为 `model_registry` 中的"已训练模型" | `p3/results/p3_e3_results.json`、`p3_metadata.json` |
| 阶段二/三口碑模型 | E1/E2/MLP 等（E2 Ridge 权重未保存；阶段二 scaler 未保存） | 仅可离线批预测研究；**不能直接上线** | 若 P4-4 实现 `/api/predictions/book-quality`，需先补齐可用模型产物或降级为已保存模型；契约不得承诺 E2 | `p4_model_responsibility.md` §1；`stage3_text/` |
| 阶段四评分模型 | Bias 参数未保存；NCF `ncf_best.pt` 27,969,221 B（含 users/items） | NCF 可离线加载但工程推理条件不足（依赖 torch/规模）；Bias 无法还原全量偏置 | `/api/predictions/rating` 设计为可插拔离线服务；在模型不可用时返回明确错误/回退，不伪造结果 | `stage4_ncf/reports/metrics_summary.json`；`baseline_parameters.json` |

---

## 5. 后续可扩展实时/准实时链路（设计，未实现）

> 本节只做架构设计，**不在 P4-0 实施**，也不代表当前系统具备实时能力。阶段七 `stage7_implementation_plan.md` 已规划 P3-A（事件 + outbox）与 P3-B（Kafka relay + Spark 消费），P4 仅在接口契约与风险中预留。

### 5.1 目标链路

```mermaid
sequenceDiagram
  autonumber
  participant U as 用户（Vue）
  participant API as FastAPI
  participant DB as MySQL
  participant R as Outbox Relay（规划）
  participant K as Kafka<br/>platform-behavior-events-v1（规划，3 分区）
  participant C as Consumer（规划）
  participant G as 离线生成 Worker（规划）
  participant W as 推荐查询 API

  U->>API: POST /api/events（event_id, event_time, user_id, book_id, event_type）
  API->>DB: 事务写 user_behavior_events（唯一 event_id）+ t_event_outbox
  API-->>U: 202 Accepted（accepted/duplicate，received_at）
  Note over API,DB: 只确认接收，不承诺推荐已更新
  R->>DB: 轮询未发送 outbox（按 id 递增）
  R->>K: produce（key=user_id，至少一次）
  K->>C: consume
  C->>DB: 更新 user_interest_state（state_version+1）/ t_rec_dirty_user
  C->>G: 触发（去抖/批量化）重新生成该用户推荐
  G->>DB: 写新 recommendation_batches / recommendations / recommendation_reasons
  U->>W: GET /api/recommendations/{user_id}?user_id_type=platform_user_id
  W->>DB: 读取最新 completed 批次；无则回退 Popularity 并明确标记
  W-->>U: 推荐列表 + 批次/模型/理由/回退标记
```

### 5.2 设计约束与降级原则

1. **只做准实时（分钟级）**：受资源限制（可用内存 0.4–0.84 GB、API 容器 512 MB/无 torch、Kafka 单容器），本阶段不承诺秒级实时推荐。实时链路的目标是"事件驱动重算"，不是在线模型推理。
2. **Outbox 优先**：事件写入与 outbox 同事务，避免"接口成功但消息丢失"或"消息发出但 DB 回滚"；relay 至少一次投递，consumer 用 `event_id` 幂等。
3. **Kafka 变更需人工批准**：当前 Kafka 现有 2 个 topic、禁止自动建 topic；`platform-behavior-events-v1` 仅作为阶段七/P4-5 规划名，**本轮不创建**。是否启用 Kafka 路径由人工在 P4-5 验收点决定。
4. **历史回放隔离**：现有 `stream/replay` 与 `bx_replay_stats`/`stream_stats` 属于演示回放；若导入事件表必须标 `source='historical_replay'`，不得用于在线兴趣状态实时更新，也不得伪装为实时采集。
5. **兴趣状态双来源**：
   - `p2_offline_static`：来自 `user_semantic_mapping.csv` 的 `semantic_profile_index`（35,306 个 `has_semantic_profile` 用户；静态，需批量重算才会变化）；
   - `online_behavior`：由事件消费增量更新（规划，未实现）。
   两者在 `user_interest_state` 中用 `interest_source` 明确区分，不允许把 P2 静态画像写成"实时兴趣"。
6. **无平台用户时不可伪造身份**：`platform_user_id` 尚不存在（仓库无该字段）；实时链路依赖平台用户体系与登录，P4-5 前必须先完成用户主数据设计（见 `p4_database_design.md`）。
7. **冷启动回退**：新平台用户无历史交互时，优先使用 Popularity/口碑/语义可用通道，回退结果必须在批次与理由中标记 `fallback=true`、`reason_code=COLD_START_POPULARITY` 等，不能冒充个性化结果。

---

## 6. 现状部署与资源约束（只读实测）

### 6.1 部署拓扑（当前）

- Docker Compose 服务（`bigdata-lab/compose.yaml`，224 行；`compose.host.yaml` 26 行）：`api`（FastAPI :18000）、`frontend`（Nginx :18080）、`mysql`（:13316）、`kafka`（streaming profile）、`namenode/datanode/workspace`（Spark/HDFS 集群）。实测运行中的项目容器 9 个（`docker ps` 只读）：frontend、api、datanode×3、namenode、workspace、kafka、mysql；另有无关 `cinelab-*` 容器禁止触碰。
- 网络：compose 网络默认 `internal: true`；`compose.host.yaml` 合并后对外暴露 `internal=false` 的 host 端口（阶段七审查）。HDFS 的 `/lab` 与容器内 `/lab` 不是同一路径（阶段七审查记录），不能混用。
- 前端镜像 `COPY dist`：任何前端修改需 `npm run build` 并重建容器；P4-0 不做。
- API 镜像（`docker/api/Dockerfile`）：Python 3.10.22、FastAPI 0.162.5、uvicorn 0.54.0、PyMySQL 1.1.1、kafka-python 2.0.2、pyspark 3.5.5；**无 torch/numpy/pandas**（阶段七实测），因此不可能在现有 API 容器内直接加载 LightGCN/MCCLK/embedding 模型。
- 资源限制：`api` 0.5 CPU / 512 MB；`workspace` 2 CPU / 3 GB；MySQL buffer pool 128 MB；宿主机内存 15.75 GB、可用约 0.40–0.84 GB；C 盘剩余约 25–26 GB；Docker 占用约 13 GB（阶段七审查）。

### 6.2 对架构的硬约束

| 约束 | 影响 | 设计响应 |
|---|---|---|
| API 容器无 torch/numpy，且内存 512 MB | 不能在 API 中加载 LightGCN/MCCLK/MiniLM 做实时推理 | 重计算全部离线；API 只读结果表与元数据；`POST /api/recommendations/generate` 异步 202 |
| 宿主机可用内存 0.4–0.84 GB；历史约束 ≥0.35 GB 启动、<0.20 GB 中止 | 生成任务不能与现有 Spark/MySQL/Kafka 同时重载 | 生成 worker 串行、小批量、按需启停；每个 P4 子阶段先测内存；不新增常驻重服务 |
| C 盘剩 25–26 GB；阶段六 `training_v2_1` 已占 4.7 GB | 不可再复制大模型/重复生成大文件 | 产物原地引用 + SHA256 校验，不复制 checkpoint；新结果表控制保留期 |
| Kafka 现有 2 topic、禁止自动建 topic、网络 internal | 实时链路不能默认启用 | P4-5 前仅设计；topic 创建列为人工审批项；feature flag 默认关闭 |
| MySQL buffer pool 128 MB | 新表不宜过多大字段/无索引查询；批量导入需分批 | 推荐明细/理由按批次写入，索引覆盖 `(user_id, status)` 等；事件表按月/按保留期清理 |

---

## 7. 架构决策记录（设计阶段）

| 编号 | 决策 | 理由 | 替代方案与否决原因 | 状态 |
|---|---|---|---|---|
| AD-1 | 保持"离线生成 + 在线只读查询"分层，API 不加载模型 | 现有 API 容器无 torch/numpy、内存仅 512 MB；保护既有稳定链路 | 在 API 内加载 LightGCN/MCCLK：依赖与内存不满足，且推理耗时不可控 | 已采纳（设计） |
| AD-2 | 新增独立推荐批次/明细/理由表，不改造旧 `t_recommendation` 结构 | 旧表无版本/来源/理由，删除或改造会破坏现有前端与历史结果 | 直接给旧表加列：迁移风险高、破坏旧接口；且无法支持多模型多批次 | 已采纳（设计） |
| AD-3 | 以不可变产物 + SHA256 清单 + `model_registry` 作为模型事实源 | 模型权重/配置/映射/依赖必须可追溯、防替换、可回滚 | 仅靠人工记忆/README：无法审计，历史阶段已出现权重未保存问题 | 已采纳（设计） |
| AD-4 | 所有接口/表显式携带 `user_id_type`（`platform_user_id` / `bx_user_id`）与图书标识类型 | 平台用户尚不存在，BX ID、user_index、embedding_index、semantic_profile_index 不可互换 | 沿用裸 `user_id`：必然发生 ID 错配（A1/A2） | 已采纳（设计） |
| AD-5 | 推荐生成批次化、状态化、理由结构化；写入用新 `batch_id`，不覆盖历史 | 支持审计、回滚、多策略对比、可解释 | `ON DUPLICATE KEY UPDATE` 覆盖：旧结果不可追溯（现状） | 已采纳（设计） |
| AD-6 | 异步生成：`POST /api/recommendations/generate` 返回 202 + `batch_id`；状态由 `GET /api/recommendation-batches/{batch_id}` 查询 | 禁止把异步生成伪装成同步；避免 API 超时与阻塞 | 同步返回推荐列表：生成耗时不可控且违背资源约束 | 已采纳（设计） |
| AD-7 | 推荐理由采用"模板 + 证据字段"，模型归因仅在可验证时使用 | 当前模型多为隐式反馈/图模型，无法提供可靠注意力解释；禁止编造 | 直接输出自然语言理由：无法保证真实性 | 已采纳（设计） |
| AD-8 | 实时/准实时链路后置为 P4-5，默认 feature flag 关闭，outbox-first | 当前无平台用户、无事件表、Kafka 约束多、资源紧张 | 立即上 Kafka 实时：范围过大、风险高、与阶段七 P3 重叠 | 已采纳（设计） |

---

## 8. 与阶段七规划的关系

- 阶段七 `项目代码/stage7_system_audit/stage7_implementation_plan.md`（v2，679 行）提出 P0–P6 路线与 `sql/04_platform_tables.sql` 16 张表；本 P4-0 不执行该计划，只在其基础上收敛为**可验收的 P4-1～P4-7**（见 `p4_implementation_plan.md`）。
- 表命名映射：阶段七规划用 `t_model_registry/t_rec_batch/t_rec_item/t_rec_request_log/t_behavior_event/t_event_outbox/t_user_interest/t_platform_user` 等物理名；本阶段逻辑分析使用任务书的 `model_registry/recommendation_batches/recommendations/recommendation_reasons/user_interest_state/user_behavior_events`，物理名在 `p4_database_design.md` 中统一映射，避免两套文档冲突。
- 阶段七识别的缺陷 B1–B18 中，P4 只在后续阶段按需修复与本项目直接相关的项；**P4-0 不修任何代码**。正式文档 `docs/` 中三份文档已标注阶段七未执行、平台用户不存在、LightGCN 未上线，本设计与其保持一致。

---

## 9. 待人工确认的架构问题

1. **平台用户体系**：是否在 P4-4/P4-5 引入 `t_platform_user` 与登录/会话？若引入，`platform_user_id` 的生成规则、与 BX 用户的隔离策略需确认；不引入则新接口只能服务 `bx_user_id`，冷启动演示受限。
2. **生成 worker 形态**：独立一次性脚本/容器任务，还是复用 `workspace` 容器串行执行？本设计建议先做一次性离线脚本，不新增常驻容器。
3. **Kafka 路径是否进入 P4**：P4-5 是否授权创建 `platform-behavior-events-v1`（3 分区）并启用；若资源或范围受限，P4-5 可只交付"事件表 + outbox + 接口"，消费与触发延后。
4. **推荐批次保留策略**：每用户每模型保留多少历史批次、事件表保留天数；需在 P4-2/P4-3 前确认，否则按"保留最近 N=3 个 active/superseded 批次、事件 90 天"的保守默认设计（待确认）。
5. **在线推理是否永远不做**：当前架构默认不做；若未来要做模型在线推理，需要单独立项评估容器资源与镜像依赖，不在 P4 范围。
