# P4-0 · 数据、模型与实验产物盘点（p4_asset_inventory）

- 阶段：P4-0 工程集成前置审查与总体设计
- 审查时间：2026-12-28（UTC+8）
- 审查方式：**只读**静态扫描仓库文件、报告、JSON、配置、SQL、源码与运行中的 OpenAPI；未执行 SQL、未连接数据库写入、未运行训练/推理、未修改任何业务代码。
- 证据根目录：仓库根 `工程项目实习/`（下同，路径均相对该根目录）。
- 审计前全量快照：`C:\Users\高静雯\AppData\Local\Temp\p4\p4_snapshot_before.json`（920 个文件，排除 `.git/`、`node_modules/`、`__pycache__/`、`.idea/`；逐文件记录 `size/sha256/mtime`）。

> 说明：本文件中涉及 MySQL 行数、表清单的数据引用自 `项目代码/stage7_system_audit/stage7_system_audit.md`（2026-12-27 只读实测）及其修订补充；按本阶段"不执行 SQL"的约束，**本轮未再次连库复核**，在 P4-2 前需复核一次。代码/文件级事实为本轮直接读取源码与文件得到。

---

## 1. 仓库真实结构与组件定位

| 目录 | 角色 | 关键证据 |
|---|---|---|
| `bigdata-lab/` | 工程系统（阶段一至阶段八）：Docker Compose、Spark、Kafka、MySQL DDL、FastAPI、Vue3 | `compose.yaml`、`compose.host.yaml`、`app/`、`sql/`、`web/src/`、`docker/` |
| `bigdata-lab/p_book/` | 阶段四清洗/特征、阶段五/六回放、阶段七 MLP/NCF 训练、阶段八离线导出与个性化验证 | `spark/*.py`、`stream/*.py`、`model/*.py` |
| `bigdata-lab/data/` | 在线/演示用原始数据：Book-Crossing CSV 与 Open Library 采集结果 | `data/bookcrossing/*.csv`、`data/openlibrary/*` |
| `项目代码/model_datasets/` | 阶段一至阶段六规范化实验产物 + P1/P2/P3 语义实验产物 | `processed/`、`splits/`、`stage3_text/`、`stage4_ncf/`、`stage5_lightgcn/`、`stage6_mcclk/`、`stage_semantic/` |
| `项目代码/model_experiments/` | 阶段二书级口碑预测（Ridge/MLP） | `rating_prediction/` |
| `项目代码/bookcrossing_zhengda/` | 公开项目图书文本/简介来源与文本特征 | `processed/books_content.jsonl`、`processed/bx_text_features_map.csv`、`reports/match_summary.json` |
| `项目代码/openlibrary_collector/` | 阶段二爬虫与扩展采集（磁盘扩展集，未入 MySQL） | `collect.py`、`expanded_dataset/`（5,040 本去重、2,803 条简介）、`output/`（2,443 本） |
| `docs/` | 三份正式文档（需求/设计/模型实验与效能评估）与阶段进度文档 | `图书个性化推荐系统*.md`、`阶段*.md` |
| `项目代码/stage7_system_audit/` | 2026-12-27 阶段七前置审查与实施计划 v2（**规划，未实施**） | `stage7_system_audit.md`、`stage7_implementation_plan.md`、`stage7_module_matrix.md` |
| `项目代码/model_datasets/stage_semantic/p4/design/` | 本阶段新增的 P4-0 设计文档目录（此前不存在） | 本目录 |

**目录说明**：仓库根没有直接名为 `stage_semantic/` 的目录；实际的 P1/P2/P3 目录为 `项目代码/model_datasets/stage_semantic/`。`docs/` 是正式文档目录，`项目代码/stage7_system_audit/` 是审查/规划目录，均无 P4 设计子目录。因此本阶段按任务书优先路径创建在 `项目代码/model_datasets/stage_semantic/p4/design/`，不改动 `docs/` 与 `stage7_system_audit/`。

---

## 2. 数据资产盘点

### 2.1 原始与中间数据

| 资产 | 实际路径 | 格式与字段 | 规模 | 主键/ID 空间 | 生成阶段 | 下游用途 | 工程可用性 |
|---|---|---|---|---|---|---|---|
| BX 原始图书 | `bigdata-lab/data/bookcrossing/Books.csv` | CSV：`ISBN, Book-Title, Book-Author, Year-Of-Publication, Publisher, Image-URL-S/M/L` | 73,293,635 B；271,360 条数据（去重/清洗后入库 270,930） | 原始 ISBN 字符串 | 阶段一数据导入 | Spark 清洗、统一图书表 | 需清洗后才可用 |
| BX 原始评分 | `bigdata-lab/data/bookcrossing/Ratings.csv` | CSV：`User-ID, ISBN, Book-Rating(0–10)` | 22,633,892 B；1,149,780 条数据 | `(User-ID, ISBN)` | 阶段一 | 清洗为显式评分；Kafka 历史回放 | 需清洗（剔除 0 分隐式） |
| BX 原始用户 | `bigdata-lab/data/bookcrossing/Users.csv` | CSV：`User-ID, Location, Age` | 11,017,438 B；278,859 条数据 | `User-ID` | 阶段一 | 清洗用户表 | 需清洗 |
| Open Library 在线采集 | `bigdata-lab/data/openlibrary/openlibrary_books.csv`、`collect_summary.json`、`raw/*.json` | CSV/JSONL：`isbn, work_key, title, authors, first_publish_year, publishers, subjects, languages, pages_median, ratings_count, average_rating, isbn_all, source_url, license_note, collected_at` | 2,443 条唯一记录（26 次请求，9 个主题） | ISBN（13 位为主） | 阶段二 | `ol_books_clean`、富化、冷启动演示 | 在线库可用；但无简介/封面列、`average_rating` 实测全 NULL |
| Open Library 扩展采集（磁盘） | `项目代码/openlibrary_collector/expanded_dataset/`：`processed/books_enriched.jsonl`、`descriptions.jsonl`、`descriptions_new.jsonl`、`new_books_dedup.jsonl`、`book_isbn_mapping.csv` | JSONL/CSV；含 `cover_url`、`description` | 去重 5,040 本；有简介 2,803 条（55.6%）；含封面 URL | ISBN / work_key | 阶段二扩展（2026-12-24） | 阶段一统一图书简介来源之一；**未入 MySQL** | 离线可用；按阶段七审查决定本轮不导入在线库 |
| 统一图书主表 | `项目代码/model_datasets/processed/unified_books.csv` / `.jsonl` | CSV 23 列（`bx_book_id, isbn, isbn_norm, isbn10, isbn13, isbn_checksum_valid, title, author, publisher, publish_year, language, page_count, subjects, work_key, description, description_source, description_language, description_len_class, description_duplicate, n_description_sources, has_explicit_rating, explicit_rating_count`） | CSV 270,997 条、68,209,486 B；jsonl 183,095,046 B；有简介 36,044 本 | `bx_book_id`：0..270,996 连续行号（按规范 ISBN 排序） | 阶段一 | 书目元数据主表、P1 语义范围、阶段四映射来源 | 字段完整，可直接离线使用 |
| 清洗后简介 | `项目代码/model_datasets/processed/cleaned_descriptions.jsonl` | JSONL：`bx_book_id, isbn, source, raw_text, cleaned_text, ...`（36,186 行，其中空文本 5 行；唯一非空 ID 36,044） | 58,149,202 B | `bx_book_id` | 阶段一 | P1 编码语料 | 需按 P1 对齐规则去重（重复 ID 137 个） |
| 显式评分表 | `项目代码/model_datasets/processed/explicit_ratings.csv` | CSV：`user_id, isbn, isbn13, bx_book_id, rating(1–10)` | 433,632 行、16,967,017 B | `(user_id, isbn)` 逻辑主键 | 阶段一 | 阶段二/三标签、阶段四评分预测 | 可直接离线使用 |
| 书级评分统计 | `项目代码/model_datasets/processed/book_rating_statistics.csv` | CSV：`isbn_norm, bx_book_id, rating_count, rating_mean, rating_std, rating_median` | 149,734 行、4,814,287 B | `bx_book_id` | 阶段一 | 阶段二/三书级口碑标签 | 可直接使用（注意阶段二手动构造的口碑数据集有自有口径） |
| 扩展书表 | `项目代码/model_datasets/processed/extended_books.csv` | CSV：`isbn, work_key, title, author, description, desc_fetch_status, subjects, publisher, publish_year, language, page_count, cover_url, source, collected_at` | 10,125 行、3,004,380 B | ISBN | 阶段一 | 无法可靠匹配 BX 的 OL 扩展书 | 可离线使用；未入 MySQL |
| 阶段一口碑固定划分 | `项目代码/model_datasets/splits/book_rating_{train,validation,test}.csv` + `split_manifest.json` | CSV 17 列（`bx_book_id, isbn, isbn13, title, author, publisher, publish_year, page_count, language, subjects, description, description_source, description_language, rating_count, rating_mean, rating_std, rating_median`） | Train 5,121 / Val 1,097 / Test 1,099 | `bx_book_id`（书级互斥） | 阶段一 | 阶段二/三训练与评估（`rating_count≥8`，70/15/15，seed=42） | 直接使用；是阶段二/三的唯一固定划分 |
| 来源文本特征（zhengda） | `项目代码/bookcrossing_zhengda/processed/books_content.jsonl`、`bx_book_abstract.npy`(101 MB)、`bx_book_title.npy`(101 MB)、`bx_text_features_map.csv` | JSONL：`bx_book_id, isbn, source, raw_text, ...`；npy 为旧 BERT 向量 | 内容 JSONL 30,375,857 B；两个 npy 各 105,824,384 B | `bx_book_id` | 公开项目资产（阶段一前） | 阶段一统一简介来源；**旧 BERT 向量未用于 P1**（语义空间不同） | 离线参考；不可与 MiniLM 向量混用 |

### 2.2 模型训练/评估数据

| 资产 | 路径 | 字段/规模 | 主键/索引 | 生成阶段 | 用途 |
|---|---|---|---|---|---|
| 阶段四交互数据（显式） | `项目代码/model_datasets/stage4_ncf/data/{train,validation,test}.csv`、`interactions_{train,validation,test}.csv` | 评分回归：Train 365,398 / Val 9,338 / Test 9,338（按用户留一法，合格用户 9,338，评分≥7 条）；`interactions_*.csv` 字段 `user_index, book_index, rating` | `user_index`(0..68,159) × `book_index`(0..149,733) | 阶段四 | 阶段四 NCF/Bias、阶段五/六交互基础 |
| 阶段四隐式训练视图 | `.../stage4_ncf/data/interactions_train_implicit.csv` | rating≥8 的 213,559 对（与阶段五 `train_positive.csv` 一致） | 同上 | 阶段四 | 负采样/图训练输入 |
| 阶段四 ID 映射 | `.../stage4_ncf/mappings/user_id_map.json`（68,160 条）、`book_id_map.json`（149,734 条） | `user_id_map`: `{bx_user_id_str: user_index}`；`book_id_map`: `{bx_book_id_str: {model_book_index, isbn, work_key}}` | 见 §3 | 阶段四 | 所有阶段四至六模型、P2 映射基础 |
| 阶段五正向交互 | `.../stage5_lightgcn/data/train_positive.csv`（213,559 行）、`validation_positive.csv`（5,197）、`test_positive.csv`（5,200） | 字段 `user_index, book_index, rating`；rating≥8 | 同上 | 阶段五（沿用阶段四） | LightGCN/BPR/ItemKNN、MCCLK 训练/评估；P2 用户画像唯一正样本来源 |
| 阶段五评估候选 | `.../stage5_lightgcn/data/eval_candidates_{validation,test}.pkl` | 4.5 MB/个；5,197/5,200 用户 ×（1 正 + 99 负，共 100 候选） | `user_index` | 阶段五 | 阶段五/六/部分 P3 评估固定协议 |
| 阶段六图/视图数据 | `.../stage6_mcclk/training_v2_1/`、`.../final_test_v2_1/`、`.../pretrain_review_v2/` | 训练运行产物约 4.7 GB；含作者 KG、top-10,000 kNN 结构视图、逐 epoch 哈希/日志；最终 Test 目录 3.3 MB（含逐用户指标 CSV、模型结果 JSON、checkpoint manifest） | 同阶段五候选协议 | 阶段六 | MCCLK v2.1 实验（仅实验，不接入服务） |
| P1 编码语料/向量 | `.../stage_semantic/embeddings/encoding_corpus.jsonl`（36,854,513 B）、`book_embeddings.npy`（55,363,712 B，shape 36,044×384 float32） | `embedding_index` 0..36,043 | 见 §3 | P1 | P2 用户画像、语义推荐 |
| P1 图书映射 | `.../stage_semantic/mappings/book_embedding_mapping.csv` | 36,044 行；`embedding_index, bx_book_id, title_chars, author_chars, cleaned_text_chars, has_title, has_author, description_sha256` | `embedding_index` ↔ `bx_book_id` | P1 | P1/P2/P3 语义对齐 |
| P2 用户语义画像 | `.../stage_semantic/embeddings/user_semantic_embeddings.npy`（54,230,144 B，shape 35,306×384 float32） | `semantic_profile_index` 0..35,305 | 见 §3 | P2 | 语义 Top-20、P3 E1/E3 |
| P2 用户映射 | `.../stage_semantic/mappings/user_semantic_mapping.csv` | 68,160 行；`user_index, bx_user_id, semantic_profile_index, status, num_train_positive, num_semantic_positive_books, semantic_positive_ratio` | `user_index` ↔ `bx_user_id` ↔ `semantic_profile_index` | P2 | 画像/用户身份对照 |
| P2 Top-20 语义推荐 | `.../stage_semantic/predictions/semantic_recommendations_top20.csv` | 706,120 行、33,973,556 B；`user_index, bx_user_id, rank(1..20), bx_book_id, embedding_index, cosine_similarity, in_stage4_book_universe` | `(user_index, rank)` | P2 | 离线语义推荐结果（静态）；P3 E2 参考 |
| P3 评估产物 | `.../stage_semantic/p3/results/*.json`、`p3/predictions/*.csv`、`p3/reports/` | `p3_e1_results.json`(157,976 B)、`p3_e2_results.json`(48,437 B)、`p3_e3_results.json`(220,601 B)、`p3_group_results.json`(1,077,834 B)、基线/逐用户 CSV、最终报告/校验/metadata/manifest；6 个逐用户排序 CSV（E1-A/E1-B/E3 × test/val，最大 48.6 MB） | 以 `(user_index/bx_user_id)` 对齐 | P3-0..P3-7 | 语义评估、分组、校验、报告；**不是可部署模型** |

### 2.3 数据规模口径差异（必须保留说明）

- 原始 BX 评分 1,149,780 条 → 清洗后显式评分 383,793 条（MySQL `bx_ratings_clean`；0 分隐式不参训、未作标签）。
- 阶段一 `explicit_ratings.csv` 433,632 行是"统一表对齐后的显式评分底表"；阶段四仅关联到 384,074 条（`bx_book_id` 可关联），49,556 条无法关联保留在原始文件、不入阶段四数据集（见 `stage4_ncf/reports/metrics_summary.json` 的 `audit`）。
- `unified_books.csv` 270,997 本、`bx_books_clean` 270,930 本、OL 在线 `ol_books_clean` 2,443 本、OL 扩展集 5,040 本：**四个图书口径不相同**，跨表关联必须显式声明口径，禁止直接按数量视为同一集合。
- 阶段五训练图：47,020 用户 × 95,591 图书、213,559 条正向边；相对阶段四全部 68,160 用户/149,734 图书，冷用户 21,140、冷图书 54,143（见 `stage5_lightgcn/reports/metrics_summary.json` 的 `graph`）。
- P1 语义图书 36,044 本中，位于阶段四已评分图书空间 33,535 本，之外 2,509 本（`stage_semantic/results/coverage_summary.json`；`semantic_candidate_coverage.json`）。

---

## 3. ID 空间与映射关系（严禁假设可互换）

| ID 名称 | 来源/含义 | 取值范围与规模（实测） | 映射文件/方式 | 下游使用 | 工程注意事项 |
|---|---|---|---|---|---|
| `bx_book_id` | 阶段一 `unified_books` 行号（按规范化 ISBN 排序） | 0..270,996 连续；270,997 本 | 阶段四 `book_id_map.json` 的 **键**（仅 149,734 个有评分的 bx_book_id，稀疏）；P1 `book_embedding_mapping.csv` 的 `bx_book_id` 列（36,044 个） | 阶段一至三、P1、P2/P3 语义 | 不是 `model_book_index`；也不要与 MySQL `bx_books_clean` 行数（270,930）混同 |
| `model_book_index` / `book_index` | 阶段四模型图书索引 | 0..149,733 连续；149,734 本 | `book_id_map.json` 值字段 `model_book_index`；`interactions_*.csv`/`train_positive.csv` 的 `book_index` | 阶段四至六模型、阶段五候选 pkl | 需先由 `bx_book_id` 查 `book_id_map` 得到；Python 中键为字符串 |
| `bx_user_id`（MySQL `user_id`） | Book-Crossing 原始 `User-ID` 整数 | 映射表键范围 8..278,854，68,160 个；MySQL `bx_users_clean` 278,189 个 | `user_id_map.json` 的 **键**；P2 `user_semantic_mapping.csv` 的 `bx_user_id`；MySQL `t_user_profile.user_id` / `t_recommendation.user_id` 同为该空间 | 阶段四至六、P1/P2、现有 API/前端 | 现有 `t_user_profile`/`t_recommendation` **没有** `user_id_type`，默认 bx_user；平台用户严禁写入或按数值相等关联 |
| `user_index` | 阶段四模型用户索引 | 0..68,159 连续；68,160 用户 | `user_id_map.json` 值；`interactions_*`/`user_semantic_mapping.csv` 的 `user_index` | 阶段四至六、P2/P3 | 同一用户的 `user_index` 与 `bx_user_id` 数值一般不同 |
| `embedding_index` | P1 语义图书向量行号 | 0..36,043 连续；36,044 本 | `book_embedding_mapping.csv`：`embedding_index` ↔ `bx_book_id`；`book_embeddings.npy` 行号 | P1/P2/P3 语义 | 不得用 `model_book_index` 直接索引 `book_embeddings.npy`；先经 `bx_book_id` 映射 |
| `semantic_profile_index` | P2 用户语义画像行号（仅 `has_semantic_profile`） | 0..35,305 连续；35,306 用户 | `user_semantic_mapping.csv` 的 `semantic_profile_index`；`user_semantic_embeddings.npy` 行号 | P2/P3 | `no_semantic_profile`(11,714) 与 `no_train_positive`(21,140) 的该列为空；不得当作 0 行索引 |
| 阶段五图内局部索引 | `graph_builder.build_graph`：warm 用户/图书按全局索引升序重编号 | 用户 0..47,019（47020）；图书 0..95,590（95591） | 运行时由 `train_positive.csv` 确定性重建；未单独存盘 | LightGCN 训练/推理 | 导出时**必须复现 `graph_builder.py`**，不得用全局 `user_index`/`book_index` 直接查 `E0` |
| `platform_user_id` | 平台用户（规划） | **当前系统不存在**（代码/表/接口均无） | 无 | 规划 P4-2/P4-6 | 必须使用独立自增空间；禁止与 bx_user_id 共用列或比较数值；事件/推荐需 `subject_type` 区分 |

**链式示例（防止错位）**：
- P1 向量第 0 行 → `book_embedding_mapping.csv[embedding_index=0]` → `bx_book_id=99` → `book_id_map["99"]` → `model_book_index=149151` → 才能在阶段五/阶段六的 `book_index` 空间中使用（若该图书在 95,591 warm items 内则再映射到图内局部索引）。
- 用户 `user_index=0` → `user_id_map` 反查得 `bx_user_id=100002` → `user_semantic_mapping.csv` 得 `semantic_profile_index=0`（`has_semantic_profile`，训练正样本 1，语义正样本 1，比例 1.0）。

---

## 4. 模型/实验产物清单（路径与关键哈希）

| 产物 | 路径 | 大小（字节） | SHA256（前 16 位 / 关键完整值） | 证据/状态 |
|---|---|---:|---|---|
| 阶段二 Ridge-B | `项目代码/model_experiments/rating_prediction/ridge/model_schemeB.joblib` | 730 | `a77fb70843a3720d…` | 权重存在；**预处理（插补/编码/标准化/目标编码映射）未随模型保存**，无推理入口 |
| 阶段二 MLP-B | `.../mlp/model_schemeB.pt` | 47,893 | — | 仅 state_dict + d_in；同上无预处理产物 |
| 阶段三 E1 Ridge 严格版 | `.../model_datasets/stage3_text/models/ridge_E1_strict.joblib` | 730 | `96afb4bbe17a4248…` | 同上；`StandardScaler` 未保存 |
| 阶段三 E2 Ridge（最佳口碑模型，Test MAE 0.4755） | **未保存模型文件**（仅有 `predictions/E2_ridge_tfidf.csv`、`tfidf_vectorizer.joblib`） | — | — | **不具备直接在线服务条件**；须在 P4-1 记录该缺口 |
| 阶段三 MLP E1 / E2m | `.../stage3_text/models/mlp_E1_strict.pt`(47,893)、`mlp_E2m_tfidf_svd.pt`(113,429) | — | — | 仅权重；预处理/SVD 未保存 |
| 阶段四 NCF Regression | `.../stage4_ncf/models/ncf_best.pt` | 27,969,221 | `3af4e7ae2d4982b4…` | checkpoint 含 `state_dict/users/items/eval_protocol`；无在线加载器 |
| 阶段四 Bias Model | **参数未落盘**（`baseline_parameters.json` 仅记录 `global_mean=7.63093667726698`、`bias_lambda=5.0`，注明 user/item bias 数组未保存） | 177（JSON） | `04ea62021e79d37b…` | **无可用模型参数文件**；仅有 test 预测 CSV；不具备直接服务条件 |
| 阶段五 LightGCN final | `.../stage5_lightgcn/checkpoints/lightgcn_final.pt` | 36,510,057 | `787b35f234585200…` | 裸 `state_dict`；训练配置 `emb64_L2_lr1e-3_reg1e-3`；无导出/加载入口；checkpoint 内部键名未在 P4-0 加载核验 |
| 阶段五 BPR-MF / ItemKNN | `.../checkpoints/bpr_mf_final.pt`、`models/itemknn_similarity_top80.npz` | 18,256,037 / 9,518,834 | — | 参考基线，不计划上线 |
| 阶段六 MCCLK 四组 checkpoint | `.../stage6_mcclk/training_v2_1/runs/formal/<E1|E2|E4|E5>/grid/lr0.001_reg0.001/best_checkpoint.pt` | 约 45.97–49.56 MB/个 | 见 `final_test_v2_1/checkpoint_manifest.json`（E1 `b551a1f0…`、E2 `2e552f5e…`、E4 `33ec31e8…`、E5 `c6843034…`） | 含 model_state_dict、knn_state、config 等；GPU 实验模型，仅登记不设默认 |
| P1 MiniLM 编码器 | `.../stage_semantic/model/all-MiniLM-L6-v2/`（10 文件，91,578,299 B；`model.safetensors` 90,868,376 B） | 90.9 MB 权重 | `53aa51172d142c89…` | commit `1110a243…`；P1 用 transformers `BertModel`（非 sentence-transformers 包）；无在线服务封装 |
| P1 图书向量 | `.../stage_semantic/embeddings/book_embeddings.npy` | 55,363,712 | `bfc9fb1138604f1f…` | 36,044×384 float32 L2 归一化 |
| P2 用户向量 / Top-20 | `.../embeddings/user_semantic_embeddings.npy`(54,230,144)；`.../predictions/semantic_recommendations_top20.csv`(33,973,556) | — | `48e9d3b74262fa11…` / `fd023a5dfab1f4d6…` | 离线静态产物；35,306 用户 |
| P3 最终报告/校验/元数据 | `.../stage_semantic/p3/reports/p3_evaluation_report.md`、`results/p3_validation_report.json`、`p3_metadata.json`、`p3_manifest.json` | 39,196 / 25,156 / 57,138 / 12,020 | 见 `p3_manifest.json` | 40/40 校验通过；只读 |

其余关键受保护哈希（审计前实测）：

| 文件 | 大小（字节） | SHA256 |
|---|---:|---|
| `项目代码/model_datasets/stage4_ncf/mappings/user_id_map.json` | 1,188,647 | `188d6620c4578d7800c1489fe747a0b869d3cd84a07fc614a2a855c69524abc8` |
| `项目代码/model_datasets/stage4_ncf/mappings/book_id_map.json` | 11,515,132 | `47fa254a3eb51a371d53c1faf09c619235ec6891a183af767cf7044f7e7bfc07` |
| `项目代码/model_datasets/stage5_lightgcn/data/train_positive.csv` | 3,303,695 | `eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176` |
| `项目代码/model_datasets/stage5_lightgcn/data/eval_candidates_test.pkl` | 4,514,762 | `7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c` |
| `项目代码/model_datasets/stage_semantic/embeddings/book_embeddings.npy` | 55,363,712 | `bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62` |
| `项目代码/model_datasets/stage_semantic/embeddings/user_semantic_embeddings.npy` | 54,230,144 | `48e9d3b74262fa1104397826c4952613fc19df11e2f9654eb13d0abfab0e0d2a` |
| `项目代码/model_datasets/stage_semantic/p3/reports/p3_evaluation_report.md` | 39,196 | `00ca3700a8a5e9bf98ff5260082708875e4d891f9ac04320bf2bde00e0e9a9ee` |
| `bigdata-lab/app/api.py` | 12,825 | `7c6a0690d43dd71b64d8825069960abc12199f3544bfd8e40bcc469eec3c077a` |
| `bigdata-lab/sql/03_web_tables.sql` | 2,335 | `91d361cee9762174637f279bfee3eb193b5c71032d4bbbfed6c66596b3712073` |
| `bigdata-lab/p_book/model/export_recommendations.py` | 3,724 | `3f02ac1afaf40384a093ef42d7c623644a3a892b0ac7ef265d41fdbcfc7052cb` |

---

## 5. 工程系统现有资产（截至审查时）

### 5.1 数据库（引用 2026-12-27 只读审查实测；本轮未执行 SQL）

`practicum` 现有 12 表：

| 表 | 行数 | 用途 | 建表位置（静态证据） |
|---|---:|---|---|
| `bx_books_clean` | 270,930 | BX 清洗书目（ISBN 主键） | `bigdata-lab/p_book/spark/clean_bookcrossing.py:115` |
| `bx_ratings_clean` | 383,793 | BX 显式评分 1–10 | 同文件 `:128` |
| `bx_users_clean` | 278,189 | BX 用户 | 同文件 `:142` |
| `ol_books_clean` | 2,443 | Open Library 在线书目（13 位 ISBN 为主） | `p_book/spark/clean_openlibrary.py:88` |
| `feat_books` | 7,312 | 口碑特征表（评分≥8） | `p_book/spark/build_features.py:216` |
| `etl_metrics` | 27 | 清洗账目 | 多个 Spark 脚本 |
| `bx_replay_stats` | 39 | 历史回放窗口统计（1 个 run，模拟时间） | `p_book/stream/replay_stats.py:53` |
| `model_metrics` | 10 | 阶段七旧模型指标（无 LightGCN/MCCLK） | `p_book/model/model_common.py:21` |
| `t_user_profile` | 68,089 | BX 用户画像聚合（`sql_agg`） | `bigdata-lab/sql/03_web_tables.sql:8` |
| `t_recommendation` | 33,050 | 离线 Popularity 推荐（3,305 用户×Top10）；无批次/版本/类型 | `bigdata-lab/sql/03_web_tables.sql:18` |
| `batch_stats` | 3 | 课程演示批处理 | `bigdata-lab/sql/01-schema.sql` |
| `stream_stats` | 3 | 课程演示流处理 | 同文件 |

静态 DDL 缺口：`bigdata-lab/sql/` 仅有 `01-schema.sql` 和 `03_web_tables.sql`；`AGENTS.md` 提及的 `02-features.sql` 不存在，`bx_*`/`ol_books_clean`/`feat_books`/`model_metrics`/`bx_replay_stats` 的建表散落在各脚本内。

### 5.2 后端 API（`bigdata-lab/app/api.py`，318 行，14 条 GET，无写接口/鉴权）

- 已运行：`GET /api/summary`、`/api/ratings/distribution`、`/api/etl/metrics`、`/api/books`、`/api/books/{isbn}`、`/api/popular`、`/api/users`、`/api/users/{user_id}`、`/api/recommend/{user_id}`、`/api/recommend/popular`、`/api/predict/baseline`、`/api/stream/replay`、`/api/model/metrics`、`/api/meta/system`（本轮 OpenAPI 实测 14 路径，全部 `get`）。
- 明确现状：**API 只查 MySQL 表，不加载任何模型**；推荐仅 `t_recommendation`(popularity) + `_popular_fallback`；预测排序 `/api/predict/baseline` 为 SQL 规则（高口碑按 avg、冷启动按 OL ratings_count）；`/api/model/metrics` 只读旧 `model_metrics` 10 行。
- 已存在的代码缺陷（源码级可复现，P4 必须处理，不在 P4-0 修改）：
  1. `GET /api/books` 关键词条件 `WHERE %s='' OR ...` 在 `kw` 非空时第一参数为 `""` 导致恒真（`api.py:104-121`）；`page` 无 `ge=1`，`page<=0` 会产生负 `OFFSET`（B14/B15，阶段七审查实测）。
  2. `GET /api/recommend/{user_id}`（`:223`）定义在 `GET /api/recommend/popular`（`:229`）之前，后者被路由遮蔽，恒 422（B1）。
  3. 导出表 popularity（候选限 `LIMIT 300`、用户≥20）与兜底 `_popular_fallback`（全量 `cnt>=25`）口径不一致（`:200-231` vs `export_recommendations.py:24-57`）。
  4. `/api/books/{isbn}` 对 `ol_books_clean` 等值 JOIN 命中 0（13 位 vs 10 位 ISBN）；OL 富化恒 null。
  5. `/api/users/{user_id}` 的 `recent_ratings` 按 `rating DESC` 排序而非时间（BX 无时间戳）。

### 5.3 前端（`bigdata-lab/web/`）

- Vue 3.5.13 + ECharts 5.6.0 + Vite 6；8 个 Tab（数据大屏/书目检索与画像/评分预测排序/个性化推荐/用户兴趣引导/回放实时监测/模型分析/系统说明），无 vue-router、无状态管理；构建产物 `web/dist` 由 nginx 提供并反代 `/api`。
- 现有页面均为只读展示；推荐页只选择 BX 活跃用户（≥50 条评分）并调用 `/api/recommend/{id}`；`ProfileView` 的“兴趣引导/评分满 5 条并入协同过滤”仅为文案，无实现；模型页有硬编码 MAE 文案且仅展示 `model_metrics` 旧数据。
- 变更约束：修改前端需宿主机 `npm run build` 后重建 frontend 镜像/容器（`web/Dockerfile` 为 `COPY dist`），本阶段不动。

### 5.4 实时/批处理链路

- 历史回放：`p_book/stream/replay_ratings.py`（383,793 条评分按模拟时间回放，3 分区）→ `replay_stats.py`（Spark Structured Streaming 10s 窗口/30s watermark）→ `bx_replay_stats`（39 窗口，单 run）。**是历史数据回放，不是真实平台行为采集**。
- `app/events.py`、`app/stream.py`、`app/batch.py`、`app/check.py` 为课程样例脚本（4 条中文 JSON、订单样例），不是平台业务链路。
- Kafka 实际镜像 4.3.1（由 `compose.host.yaml` 覆盖），broker 禁止自动建 topic；当前无活跃 consumer group（回放为 `trigger(availableNow=True)`）。
- 无平台用户、无行为事件表/接口、无 Outbox、无平台实时兴趣状态、无异步推荐任务。

### 5.5 运行环境与资源（证据）

- 宿主机：Windows 11；物理内存 15.75 GB；C 盘剩余约 26 GB（阶段七审查实测）；另含无关 `cinelab` 3 个容器（禁止触碰）。
- Docker：9 个项目容器运行中（namenode + 3 datanode + mysql + kafka + workspace + api + frontend）；`api` 容器 512 MiB/0.5 CPU、无 torch/numpy/pandas；`workspace` 3 GiB/2 CPU、无 torch；`/lab` 容器只读挂载。
- 宿主机 Python 3.11.3 装有 torch 2.11.0+cu126、numpy 2.2.6、psutil 5.9.8、pymysql、transformers 5.8.0；另有阶段二至五使用的 Python 3.13.14 + torch 2.16.0+cpu 环境（见 `stage5_lightgcn/reports/metrics_summary.json` `runtime`），**两套环境不一致**。
- GPU：NVIDIA GeForce RTX 4050 Laptop 6 GB（P1 编码峰值 allocated 0.159 GB；阶段六推理峰值 363.8 MB，训练峰值最高 1,605.9 MB）。
- 内存风险：阶段七审查实测可用内存最低约 0.40 GB；P3 执行期间最低 0.3469 GB；所有离线脚本必须继续遵守 `≥0.35 GB 启动 / <0.20 GB 中止` 的轻量内存保护（或人工确认的等效保护）。

---

## 6. 资产可用性结论（面向工程系统）

| 资产 | 是否可直接被现有在线系统读取 | 是否可直接用于离线推荐生成 | 是否具备在线推理条件 | 说明 |
|---|---|---|---|---|
| BX/OL 清洗数据、映射 | 否（当前 API 无模型/映射服务） | 是（Python 3.11 + pymysql 可读文件/写库） | 不适用 | 映射需按 §3 严格转换 |
| Popularity 规则 | 是（已有 `t_recommendation` 与 API 兜底） | 是 | 是（查表/规则） | 两处口径不一致，P4-3 需统一 |
| LightGCN | 否 | 是（需先做只读加载兼容性验证） | 否（API 无 torch，未接服务） | 主要 CF 候选，需批次导出 |
| MCCLK v2.1 | 否 | 理论可离线，但无接入计划 | 否 | 仅实验；四组均低于基线，不得设默认 |
| 阶段三/二书级口碑模型 | 否 | 可离线为已有书目批量打分 | 否（最佳 E2 Ridge 未保存模型；预处理产物缺失） | 仅登记与后续评估 |
| 阶段四 NCF/Bias | 否 | 否（Bias 参数未保存；NCF 有 ckpt 无加载器） | 否 | 无在线评分预测能力 |
| P1 MiniLM 编码器 | 否 | 是（GPU/CPU 离线可编码新书） | 否（API 无 torch/transformers） | 仅离线语义管道 |
| P2 用户向量/Top-20 | 否（无接口） | 是（静态产物，35,306 用户） | 否（非动态画像） | 不得描述为在线动态用户画像 |
| P3 E1/E2/E3 评估产物 | 否 | 仅参考；E3 是策略不是模型 | 否 | 不可称作已训练好的独立模型 |

---

## 7. 审计发现的数据/文档一致性问题（只记录，不修复）

| 编号 | 问题 | 证据 | 影响 |
|---|---|---|---|
| A1 | `book_id_map.json` 的键是 `bx_book_id` 且稀疏（0..270,996），值才是连续 `model_book_index`（0..149,733）；容易误以为键=模型索引 | 本轮实测 | 导出/评估错位风险，必须按值字段转换 |
| A2 | P1 `embedding_index` 与阶段四 `model_book_index` 是两套独立连续索引，只能经 `bx_book_id` 桥接 | `book_embedding_mapping.csv`、`book_id_map.json` | 直接拼接会错位 |
| A3 | 阶段四 Bias Model 参数未保存（JSON 仅注释"未保存到 JSON"）；阶段三最佳 E2 Ridge 未保存模型；阶段二/三预处理 scaler/编码器未完整持久化 | 上述源码与文件实测 | "已完成实验"≠"可直接部署"；必须如实登记为未就绪 |
| A4 | 阶段二原版目标编码存在训练样本自包含（阶段三审计已指出并修正）；阶段二报告中 Ridge-B MAE 0.4826 是修正前数值 | `stage3_text/reports/stage3_report.md` 第一节 | 阶段二模型不得作为线上"最佳口碑模型"口径，引用时应使用阶段三严格版或注明 |
| A5 | MySQL 12 表中 `t_recommendation` 无批次/版本/ID 类型；`model_metrics` 不含 LightGCN/MCCLK；`sql/` 缺 README 宣称的 `02-features.sql` | 静态 DDL 与阶段七审查 | P4-2 需新增表，不能只改旧表 |
| A6 | 文档（README/AGENTS/ModelsView）仍含旧口径（NCF 为双模型之一、MLP 0.4845、模型页硬编码）；阶段七审查已在正式文档加"规划"标注，但代码未改 | `README.md`、`web/src/components/ModelsView.vue`、`docs/` | P4-5 需同步展示口径，避免答辩/验收误导 |
| A7 | `ol_books_clean` 2,443 条全为 13 位 ISBN，`bx_books_clean` 以 10 位为主，直接 JOIN 命中 0；扩展集 5,040 本仍在磁盘 | 阶段七审查与本轮文件核对 | 书目富化/冷启动入口需 ISBN 映射表或明确说明未覆盖 |

---

## 8. 本阶段只读保护自检（审计前）

- 全量快照 920 个文件，覆盖 `bigdata-lab/**`、`项目代码/**`、`docs/**`、`第一阶段_需求分析与设计/**`、`README.md`、`AGENTS.md` 等；排除 `.git`、`node_modules`、`__pycache__`、`.idea`。
- 关键 P1/P2/P3 manifest 与 checkpoint 哈希见 §4；P1 31/31、P2 23/23、P3 40/40 校验状态见各自 manifest/validation（本轮不重跑，交付前复核）。
- 本阶段只新增 `stage_semantic/p4/design/` 下设计文档；未执行任何 SQL、未修改任何系统代码、未训练模型、未重新生成推荐结果。审计后快照对比见 `p4_acceptance_report.md`。
