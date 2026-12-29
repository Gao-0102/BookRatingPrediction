# P4-0 · 工程集成前置审查与总体设计验收报告（p4_acceptance_report）

- 阶段：P4-0
- 完成日期：2026-12-28（UTC+8）
- 交付目录：`项目代码/model_datasets/stage_semantic/p4/design/`
- 文档性质：**审查与设计验收报告**。本阶段只做读取、审查、分析与设计文档编写；**未修改任何系统代码、未连接数据库执行写操作、未训练/重训模型、未修改/删除/覆盖历史资产、未重启/新增容器、未安装依赖、未进入 P4-1**。
- 审计前快照：`C:\Users\高静雯\AppData\Local\Temp\p4\p4_snapshot_before.json`（920 个文件）
- 审计后快照：`C:\Users\高静雯\AppData\Local\Temp\p4\p4_snapshot_after.json`
- 审计比对结果：`C:\Users\高静雯\AppData\Local\Temp\p4\p4_audit_compare.json`

---

## 1. 交付物清单（10 份设计文档）

| # | 文件 | 大小（B） | SHA256 |
|---|---|---|---|
| 1 | `p4_asset_inventory.md` | 32,402 | `aacd62d0c4348c8e67f21a9ec1a16a329fbe1d45d9d3559fa75ff5fcf17c6a4f` |
| 2 | `p4_model_responsibility.md` | 24,718 | `190ef3b6ef26812d20355b918422e8972a8db63c2c546e672e60159e06abc3ee` |
| 3 | `p4_system_architecture.md` | 34,741 | `207d127d5d5447a94dc1dacfbba1418c697ec977ecf828f4e52347fe4a251d7f` |
| 4 | `p4_model_registry_design.md` | 36,073 | `765254103fe3b3d61d17a1693a5c6a3737cb8a3b360489bebed9aa3c2771e3ac` |
| 5 | `p4_recommendation_data_design.md` | 33,052 | `5b9cb2cc43d27f53e395eaa9505a5225e3fcbed8da4dd53febf2c3f0d21ad3c9` |
| 6 | `p4_api_contract.md` | 43,194 | `23d171cbc52ebec626c0e0d37591fc42406afc9717ce7e9dd1ac02287a7d2eac` |
| 7 | `p4_database_design.md` | 31,336 | `198983248db21e7a6bbb27cd37624270f9bc89298560a5633a55f32754ff5cab` |
| 8 | `p4_risk_assessment.md` | 20,964 | `120a275a0db6f203a1e6beec1e1c204171b747e53d9a5f882d28a89e775c1c90` |
| 9 | `p4_implementation_plan.md` | 35,879 | `42e34458abb028dccdd2af68b9de0327c4d50de260766cfceb4f7c928fa8205a` |
| 10 | `p4_acceptance_report.md`（本文件） | — | 自身哈希记录在 `p4_audit_compare.json` 的 `after` 清单中（避免自引用） |

> 本文件写入后再做最终审计后快照（包含全部 10 份文档）；`p4_audit_compare.json` 记录包括本文件在内的 10 个新增文件哈希。

---

## 2. 只读审计与历史资产保护结果

### 2.1 方法

- **审计前快照**：在创建 `p4/design/` 文档之前，对仓库根 `C:/Users/高静雯/Desktop/工程项目实习` 做全量文件扫描，排除 `.git/`、`node_modules/`、`__pycache__/`、`.idea/`，逐文件记录 `size/sha256/mtime`，共 **920** 个文件。
- **审计后快照**：10 份设计文档写入完成后，以同一规则、同一排除项重新全量扫描。
- **对比口径**：以相对仓库根路径为键，比较 `sha256` 与 `size`；输出了新增/修改/删除清单。

### 2.2 结果

| 指标 | 审计前 | 审计后 | 结论 |
|---|---|---|---|
| 快照文件总数 | 920 | 930 | +10（全部为 P4-0 交付文档） |
| 历史文件被修改（sha256/size 变化） | — | **0** | 通过：历史资产零修改 |
| 历史文件被删除 | — | **0** | 通过 |
| 新增文件 | — | **10** | 全部位于 `项目代码/model_datasets/stage_semantic/p4/design/` |
| 其他目录新增/修改 | — | **0** | 通过：未改系统代码/配置/Compose/前端/SQL/模型/数据 |
| `__pycache__`/临时 `.tmp` 残留 | — | **0**（排除规则内；实际也未新增） | 通过 |

**结论**：审计前后对比确认阶段一至六、P1、P2、P3、`bigdata-lab`、`docs`、`stage7_system_audit` 等历史文件 **920 个全部哈希不变，0 修改、0 删除**；仓库唯一变化是新增 10 份 P4-0 设计文档。

### 2.3 P1/P2/P3 manifest 只读复核

| 实验 | manifest | 声明条目/总字节 | 实际校验 | manifest SHA256（本轮只读计算） |
|---|---|---|---|---|
| P1 | `stage_semantic/results/file_manifest.json` | 31 / 187,193,308 | 31/31 全部匹配（sha256+size） | `88f0c7345e41f040eaeffe4cbb2b4056f73012a4f13ac0139e33db1087fad8e7` |
| P2 | `stage_semantic/results/p2_manifest.json` | 23 / 92,011,272 | 23/23 全部匹配 | `3eb189c58c283de48c72f7e636106787e925b0b8615282950bcee29aaa9b5433` |
| P3 | `stage_semantic/p3/results/p3_manifest.json` | 58 / 143,972,786 | 58/58 全部匹配 | `76732260eb616b491fc5105ea0c4da71c051ebee2316aca98e0f5c2b00da97cc` |

未重跑任何评估/训练/推荐；仅读取 manifest 与文件计算哈希。P1/P2/P3 的固定划分、模型产物、评估报告与校验记录均未被修改。

### 2.4 关键保护对象哈希抽检（均与审计前一致）

| 对象 | 路径 | SHA256（与快照一致） |
|---|---|---|
| 阶段五 LightGCN checkpoint | `model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt` | `787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea` |
| 阶段四 NCF checkpoint | `model_datasets/stage4_ncf/models/ncf_best.pt` | `3af4e7ae2d4982b4…`（完整见快照） |
| P1 图书向量 | `stage_semantic/embeddings/book_embeddings.npy` | `bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62` |
| P2 用户向量 | `stage_semantic/embeddings/user_semantic_embeddings.npy` | `48e9d3b74262fa1104397826c4952613fc19df11e2f9654eb13d0abfab0e0d2a` |
| P2 Top-20 结果 | `stage_semantic/predictions/semantic_recommendations_top20.csv` | `fd023a5dfab1f4d6f5e6b9521573b32eed70d06eb4f703ce73904d12d25b01bc` |
| 阶段五训练正样本 | `stage5_lightgcn/data/train_positive.csv` | `eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176` |
| 阶段五测试候选 | `stage5_lightgcn/data/eval_candidates_test.pkl` | `7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c` |
| P3 评估报告 | `stage_semantic/p3/reports/p3_evaluation_report.md` | `00ca3700a8a5e9bf98ff5260082708875e4d891f9ac04320bf2bde00e0e9a9ee` |
| 阶段六 E5 checkpoint | `stage6_mcclk/training_v2_1/runs/formal/E5_MCCLK_BCE_no_KG/grid/lr0.001_reg0.001/best_checkpoint.pt` | 48,199,280 B；SHA256 见 `checkpoint_manifest.json`，与快照一致 |

（完整 920 文件逐项哈希见 `p4_snapshot_before.json` 与 `p4_audit_compare.json`。）

---

## 3. 最终审查结论（逐项回答 14 个问题）

### 问题 1：现有系统真实具备哪些能力？

**结论：已完成离线数据/实验与"只读展示型"工程系统，尚不具备在线推理、平台用户、批次推荐与实时链路。**

- **数据与实验能力（已实现/实验完成）**：阶段一至六的数据清洗、固定划分、阶段二/三口碑、阶段四评分、阶段五 LightGCN、阶段六 MCCLK 实验及 P1/P2/P3 语义实验均已有数据集/模型产物/报告/部分 manifest；P1/P2/P3 校验通过（P3 40/40）。这是研究与离线资产，不等于工程服务能力。
- **工程系统现状**：Docker 9 个运行容器（frontend/api/mysql/kafka/namenode/datanode×3/workspace）；MySQL `practicum` 12 表；FastAPI 现有 14 条 **GET**（只查 MySQL，不加载模型、无推理、无写接口、无鉴权、无请求日志）；Vue3 前端 8 个 Tab；`t_recommendation` 33,050 行仅 `method=popularity`（3,305 用户×Top10）；`t_user_profile` 68,089 行 BX 口径；Kafka 仅历史回放演示（`/api/stream/replay`）且现有 2 个 topic、禁止自动建 topic。
- **已知缺陷未修**：B1–B18（如 `/api/recommend/popular` 被遮蔽、OL 富化 JOIN 命中 0、`t_recommendation` 覆盖写、`model_metrics` 缺 LightGCN/MCCLK、前端硬编码 MLP 0.4845、`/api/books` 慢查询/过滤缺陷等）均如实记录，本阶段未修改。
- **缺失能力**：无模型注册表/批次表/理由表/兴趣状态表/事件表；无 `platform_user_id`；无在线行为接收与兴趣更新；无在线模型加载/推理服务。

### 问题 2：当前有哪些模型可以直接用于离线推荐？

**结论：严格意义上的"可直接离线推荐"只有 Popularity；P2 语义 Top-20 静态结果可直接导入（不是模型）；LightGCN/MCCLK 产物完整但必须先补离线适配器。**

| 来源 | 能否直接离线推荐 | 说明与证据 |
|---|---|---|
| Popularity（`rec.popularity`） | **可以**（旧链路已实现） | `export_recommendations.py` 已有 `build_popularity`，结果已写 `t_recommendation`；但只写旧表、无批次/版本/理由，候选与兜底口径不一致（B5），新链路需 P4-3 重新按新表生成 |
| P2 语义 Top-20 静态结果（`rec.semantic_p2_top20`） | **可直接导入**（属数据产品，不是可加载模型） | `semantic_recommendations_top20.csv` 706,120 行（35,306 用户×20，SHA256 `fd023a5d…`）；是 P2 离线静态画像结果，非动态在线画像；导入需 `user_index→bx_user_id`、`embedding_index→bx_book_id` 映射 |
| 阶段五 LightGCN（`rec.lightgcn`） | **不能直接**（需 P4-3 适配器） | checkpoint 完整（`lightgcn_final.pt` 36,510,057 B，SHA256 `787b35f2…`）+ `graph_builder` 局部索引规则；但无导出脚本、依赖 Py3.13/torch 2.16 与 API 容器不兼容 |
| 阶段六 MCCLK v2.1 E1/E2/E4/E5 | **不能直接**（需适配器 + 环境/视图验证；E5 为阶段六最佳但非 SOTA） | 4 组 `best_checkpoint.pt` 完整（约 48–49 MB/个），E5 Test R@20 0.541650 < LightGCN 0.5942 < Popularity 0.6088；v2.1 项目适配版；kNN 仅 top-10,000、KG 以作者为主；CUDA 验证、CPU 未验证 |
| 阶段五 BPR-MF / ItemKNN | 仅基线产物（checkpoint/npz 存在），不建议进入首批 | Test R@20 0.4130 / 0.2953，低于 LightGCN/Popularity |
| 阶段二/三口碑、阶段四评分 | **不能用于图书推荐**（任务不同；且部分产物不完整） | 阶段三 E2 Ridge 权重缺失；阶段二/三 scaler 未保存；阶段四 Bias 参数缺失、NCF 劣于 Bias |

### 问题 3：具备在线推理条件的模型有几个？

**结论：0 个。**

- 现有 `api` 容器（`docker/api/Dockerfile`、`compose.yaml`）：Python 3.10.22，**无 torch/numpy/pandas**，内存限额 512 MB、0.5 CPU；`app/api.py` 只查表，不加载模型；没有任何在线推理路由。
- 阶段五/六/P1 训练/评估环境为 Python 3.11.3（torch 2.11.0+cu126/CUDA 12.6/RTX 4050 6 GB）或 Python 3.13.14（torch 2.16.0+cpu），与 API 容器不一致；容器 GPU 透传未证实；MCCLK CPU 推理未验证。
- 旧 `/api/predict/baseline` 是规则演示（高口碑 + OL 冷启动规则），不是 NCF/Bias/口碑模型推理；P2 静态 CSV 是结果导入，不是推理。
- 因此 P4 契约中的 `POST /api/predictions/rating`、`POST /api/predictions/book-quality` 设计为在无可用模型时返回明确的 501/503/409（fail-closed），不得返回假分数。

### 问题 4：哪些模型需要补加载器/推理接口？

| 模型 | 需补内容 | 当前阻塞 |
|---|---|---|
| `rec.popularity` | 新批次生成器（固定口径、写新表、理由/回退） | 无 checkpoint；现有脚本只写旧表；口径 B5 |
| `rec.semantic_p2_top20` | 静态导入器（CSV→新表，映射/理由/校验） | 不是模型加载器；仅覆盖 35,306 有画像用户；需标明静态来源 |
| `rec.lightgcn` | 离线导出适配器（加载 state_dict、局部索引 `user_index/book_index→bx_user_id/bx_book_id`、输出 Top-N） | 无适配器；Py3.13/torch2.16 与 API 不兼容；CPU 可跑但需生成 worker 环境验证 |
| `rec.mcclk_e1/e2/e4/e5` | 离线适配器 + checkpoint 结构/kNN/KG 视图加载 + 环境验证 | 仅 CUDA 验证；v2.1 适配版；CPU 未验证；E5 效果低于 LightGCN/Popularity R@20 |
| `rating.ncf_neumf` | 推理接口/独立 worker 或离线预计算（torch 依赖） | API 容器无 torch；NCF 劣于 Bias；不能宣称最佳 |
| `rating.bias` | 补全 bias 数组 + 加载/推理接口 | **bias 参数未保存**，仅 `baseline_parameters.json`（global_mean=7.63093667726698、bias_lambda=5.0，SHA256 `04ea6202…`），当前不可还原 |
| `book_quality.*`（阶段二/三） | 补全预处理 scaler + 加载器/接口；E2 Ridge 需补权重 | 阶段三 E2 Ridge 权重**未保存**；阶段二/三 `StandardScaler` 未保存；阶段二模型仅保存权重/state_dict；当前无可用口碑服务模型 |
| `rec.bpr_mf` / `rec.itemknn` | 加载器（如有需要） | 仅基线，不建议优先 |
| `strategy.e3_hybrid` | 规则策略实现（非模型） | 非独立模型；`e3b_executed=false`、`is_pure_semantic=false`、`fallback_used=true`；不得当模型加载 |

### 问题 5：推荐链路如何组织？

**结论：坚持"离线生成 + MySQL 只读查询"主干，新增模型注册与批次化结果；在线只读不推理；实时链路后置且默认关闭。**

- **当前已实现链路**：Spark 清洗 → `export_recommendations.py`（Popularity）→ MySQL `t_recommendation` → FastAPI `/api/recommend/{user_id}`（只读）→ Vue `RecommendView`（选 BX 活跃用户 ≥50 评）。仅 Popularity 单策略，无批次/版本/理由。
- **P4 目标链路（设计，未实现）**：
  1. 离线资产登记：模型产物 + 不可变 manifest/SHA256 → `t_model_registry`（+部署/事件）；
  2. 离线推荐生成（P4-3 worker，异步/批量）：Popularity 新批次、P2 静态导入，条件性 LightGCN/MCCLK 适配器；融合/去重/冷启动回退 → `t_rec_batch` / `t_rec_item` / `t_rec_reason`（带模型版本、候选来源、推荐类型、数据版本、理由证据）；
  3. 在线查询：FastAPI 新契约 `/api/recommendations/{user_id}`、`/api/recommendation-batches/{batch_id}`、`/api/models*`、`/api/users/{user_id}/interest` 只读 MySQL；`POST /api/recommendations/generate` 仅返回 202 + `batch_id`，由离线 worker 执行；无新批次时对 BX 用户可显式回退旧表并标 `legacy_popularity`；
  4. 未来准实时（P4-5，默认关闭）：`POST /api/events` → `t_behavior_event` + outbox（同事务）→ Kafka → consumer → `t_user_interest`/dirty → 触发生成；需人工批准建 topic，仅承诺分钟级准实时。
- **架构不推翻**：旧 Spark 清洗、旧表、旧 14 条 GET、旧前端继续保留；新表并存，feature flag 可退回旧链路。

### 问题 6：平台用户 ID 与 BX 用户 ID 如何隔离？

**结论：`platform_user_id` 目前不存在；必须显式类型并物理隔离，禁止互换或虚构映射。**

- 现有事实：`t_user_profile.user_id`、`t_recommendation.user_id` 均为 BX 用户 ID（BIGINT）；`bx_user_id` 来自 `bx_users_clean`/`user_id_map.json`；`user_index`（0..68,159）、`semantic_profile_index`（0..35,305）、`model_book_index`（0..149,733）、`embedding_index`（0..36,043）均是不同空间；仓库**无 `platform_user_id`**。
- 设计措施：
  - 所有新表使用 `user_id VARCHAR(64)` + `user_id_type`；所有接口强制 `user_id_type`（`platform_user_id`/`bx_user_id`），缺失 422，不设默认猜测；
  - 新 `t_platform_user` 独立主键 `platform_user_id`；可选 `legacy_bx_user_id` 仅显式绑定且唯一，**禁止自动映射**；平台用户表未建/未注册前相关请求返回 404/501/503，不复用 BX 用户；
  - 图书统一 `bx_book_id` + `book_id_type`；`model_book_index`/`embedding_index` 仅模型内部索引/证据，API 不接受为主键；
  - P2 静态画像仅通过 `user_semantic_mapping.csv` 的 `user_index↔bx_user_id↔semantic_profile_index` 对应，不生成平台用户画像。

### 问题 7：冷启动与新书如何处理？

- **新平台用户**：无 BX 历史、无 P2 画像、无交互 → `t_user_interest` 标 `profile_status='cold_start'`、`interest_source='none'`；推荐使用 Popularity 回退并显式标 `recommendation_type='cold_start_fallback'`、`is_fallback=1`、`fallback_reason='COLD_START_POPULARITY'`、`source_model_id='rec.popularity'`；不得假设新用户有 BX 历史或虚构 platform↔BX 映射。
- **无画像/无训练正样本 BX 用户**：P2 中 `no_semantic_profile` 11,714、`no_train_positive` 21,140（合计 32,854/68,160，剩余 35,306 有画像，全用户语义画像覆盖率 51.7987%、warm 覆盖 75.0872%）；这些用户不生成语义结果，走 Popularity 回退并显式标记；P2 结果覆盖 35,306 用户，不得把未覆盖用户当成已覆盖。
- **冷用户/冷图书（协同过滤）**：阶段五图含 47,020 warm 用户×95,591 warm 图书、冷用户 21,140、冷图书 54,143；阶段五/六对冷用户 62 人的回退评估（Popularity R@20 0.693548 / N@20 0.459128）仅作参考；冷图书不得用模型常数 0 分冒充推荐；新批次中无能力时回退 Popularity 并标记。
- **新书（无评分）**：
  - 口碑模型可基于内容/元数据预测，但阶段三最佳 E2 Ridge 权重缺失、阶段二/三 scaler 未保存，当前**没有可服务的新书口碑模型**；不得用测试集预测 CSV 冒充；
  - 推荐侧新书仅当具备简介进入 P1 语义候选宇宙（36,044 本有简介，其中阶段四书空间外 2,509 本）才可能被语义通道覆盖；无简介新书无内容向量；
  - OL 磁盘扩展 5,040 本（有简介 2,803）未入 MySQL（B17），OL 富化 JOIN 命中 0（B2），因此当前新书冷启动数据基础有限；
  - 阶段五/六推荐候选 universe 为图内图书，新书不在图内无法由 LightGCN/MCCLK 直接推荐（需内容/语义通道或回退），不得虚构。

### 问题 8：数据库需要增加哪些能力？

**结论：新增 10 张新表（不改旧 12 表），覆盖模型注册、推荐批次/明细/理由、兴趣状态、事件/outbox、平台用户；旧表零迁移并保留兼容读取。**

| 能力 | 表 | 关键点 |
|---|---|---|
| 模型注册/部署/审计 | `t_model_registry`、`t_model_deployment`、`t_model_registry_event` | 15 必备字段（model_id/model_name/algorithm/stage/version/checkpoint_path/config_path/metrics_path/training_data_version/feature_version/id_mapping_version/dependency_version/device_requirement/model_status/created_at）+ manifest/SHA256/状态机；实验版本 vs 部署版本分离；回滚只切部署 |
| 推荐批次/明细/理由 | `t_rec_batch`、`t_rec_item`、`t_rec_reason` | 批次含 `batch_id/model_id/model_version/user_id/user_id_type/candidate_source/recommendation_type/generated_at/recommendation_status/recommendation_reason/source_data_version` 等；明细/理由支持审计、回退标记、证据 |
| 用户兴趣状态 | `t_user_interest` | `interest_source` 区分 `p2_offline_static` 与 `online_behavior`（规划）；`profile_status`/`state_version`/`is_dirty`；导入 P2 静态状态，不伪造动态画像 |
| 行为事件/outbox | `t_behavior_event`、`t_event_outbox` | `event_id` 幂等、`event_time` 与 `received_at` 分离、`source` 隔离回放/实时、outbox 同事务 |
| 平台用户 | `t_platform_user` | 独立 `platform_user_id`，可选 `legacy_bx_user_id` 仅显式绑定；与 BX 用户隔离（建表时机待人工确认） |

迁移方案：新增 `bigdata-lab/sql/04_platform_tables.sql`（仅幂等 `CREATE TABLE IF NOT EXISTS` 新表）；先只读盘点 + 备份（仓库外）+ 手动 `mysql` 客户端执行（initdb 不会对现有库重跑）；失败仅 `DROP` 新表回滚；**绝不 ALTER/DROP 旧表**；旧 `t_recommendation` 不迁移，新接口缺失时按 `legacy_popularity` 显式回退。容量/索引/保留策略（默认每用户每来源保留 3 批次、事件 90 天，待确认）见 `p4_database_design.md`。

### 问题 9：FastAPI 需要增加哪些接口？

**结论：新增 10 条契约接口；现有 14 条 GET 保持不变；全部新接口当前未实现。**

| 接口 | 类型 | 目的与要点 | 当前状态 |
|---|---|---|---|
| `GET /api/models` | 同步只读 | 模型版本列表、状态/产物/可用性 | 未实现（P4-4） |
| `GET /api/models/{model_id}` | 同步只读 | 模型详情、版本解析、依赖/限制/`unavailable_reason` | 未实现（P4-4） |
| `GET /api/models/{model_id}/metrics` | 同步只读 | 指标 + `eval_protocol` + `caveats`，替代硬编码 | 未实现（P4-4） |
| `GET /api/recommendations/{user_id}` | 同步只读 | 最新已完成批次明细/理由/来源/回退；`user_id_type` 必填；legacy 显式回退 | 未实现（P4-4） |
| `POST /api/recommendations/generate` | **异步**（202） | 建批次，`request_id` 幂等、冲突 409，不在请求内推理；Bearer 鉴权 | 未实现（P4-4 + P4-3 worker） |
| `GET /api/recommendation-batches/{batch_id}` | 同步只读 | 批次状态/元数据/明细分页，用于轮询与审计 | 未实现（P4-4） |
| `POST /api/predictions/rating` | 同步（目标） | 必须 user+book 及类型；无可用模型返回 503/409/501，不返回假分数 | 未实现，受模型产物缺失阻塞 |
| `POST /api/predictions/book-quality` | 同步（目标） | 仅 book，禁止 `user_id`（422）；书级口碑≠个性化评分 | 未实现，受权重/scaler 缺失阻塞 |
| `POST /api/events` | **异步接收**（202） | `event_id` 幂等、`event_time/received_at` 分离、服务端生成 `received_at`；历史回放标 `historical_replay` | 未实现（P4-5，默认关闭） |
| `GET /api/users/{user_id}/interest` | 同步只读 | 兴趣来源/画像状态/证据/`caveats`，区分静态 P2 与在线行为 | 未实现（P4-4） |

通用约定：强制 `user_id_type`/`book_id_type`；统一错误体与错误码；写接口/预测接口需 Bearer（现状无鉴权，P4-4/P4-5 补）；`generate` 不得伪装同步；无模型时 fail-closed。详见 `p4_api_contract.md`。

### 问题 10：Vue 前端需要增加哪些功能？

- **模型页面（增强/新增）**：读取 `/api/models`、`/api/models/{id}`、`/api/models/{id}/metrics`，展示模型状态/版本/产物完整性/可用性/`caveats`；**替换 `ModelsView.vue` 硬编码 "MLP 0.4845…"（B7）**；展示"Bias 优于 NCF""MCCLK E5 R@20 低于 LightGCN/Popularity""P3 协议不可横比"等边界，不做误导排名。
- **推荐页面（增强/新增）**：显式 `user_id_type`（平台用户未落地前仅 BX）；展示 `batch_id`、`model_id/model_version`、`candidate_source`、`recommendation_type`、`is_fallback/fallback_reason`、推荐理由与可验证证据；支持异步生成按钮（202→轮询 `/api/recommendation-batches/{batch_id}`→completed），不伪装同步；保留旧 `RecommendView` 作为历史/兼容入口或渐进切换。
- **兴趣页面（新增）**：展示 `interest_source=p2_offline_static`、`profile_status`、`semantic_profile_index`、`caveats`（非实时画像）；无画像/冷启动明确展示。
- **批次/事件（可选）**：批次状态与明细查看；P4-5 启用事件后再做行为事件说明/状态页面（不承诺实时）。
- **约束**：保留旧 8 个 Tab 与旧 API 兼容；不删除旧功能；不把静态画像写成实时、不展示未实现模型为可用；改前端需 `npm run build` 且前端镜像 `COPY dist`，重建容器必须人工批准并备份旧 dist/镜像；P4-0 不做任何前端修改。

### 问题 11：Kafka 实时链路完成度如何？

**结论：未实现（完成度 0）；当前只有历史回放演示，不能表述为实时采集。**

- 现有：`/api/stream/replay`、`p_book/stream/`、`bx_replay_stats`/`stream_stats` 属历史评分回放演示；Kafka 容器现有 2 个 topic、禁止自动建 topic；默认 compose 网络 `internal: true`（host override 合并后 `internal=false`）；阶段七规划 P3-A（事件+outbox）与 P3-B（Kafka relay+Spark）均未执行。
- 缺失：`POST /api/events`、`t_behavior_event`/`t_event_outbox`、Kafka producer/consumer、在线兴趣状态更新、平台用户/登录、事件驱动推荐生成。
- P4-5 方案：先落事件表+outbox（同事务、幂等、`event_time/received_at`、`source` 隔离），再经人工批准手动创建候选 topic（`platform-behavior-events-v1`，3 分区为阶段七建议）并由最小 consumer 更新 `t_user_interest`；默认 feature flag 关闭；只做分钟级准实时，**不做在线模型推理、不承诺秒级**；若资源/平台用户条件不满足，可只交付表与接口不启用 Kafka。
- 结论边界：现有回放统计不能作为实时指标；任何前端/文档不得写"实时行为采集/实时兴趣/秒级更新"。

### 问题 12：P4 后续阶段如何安排？

| 阶段 | 目标与交付 | 人工验收点 |
|---|---|---|
| P4-1 | 模型 manifest/SHA256 登记、完整性判定、有限加载冒烟（只读历史，不写库、不安装依赖、不重训）；输出 `p4/registry/` 与报告 | 登记/缺失清单、候选来源、LightGCN/MCCLK 是否具备接入条件 |
| P4-2 | 新增 `sql/04_platform_tables.sql`、建 10 张新表（旧表零改动）、备份、导入注册表/P2 静态兴趣；输出迁移报告 | 备份可读、新表结构/行数、旧表前后一致、回滚仅新表 |
| P4-3 | 离线生成适配器/导入器：Popularity 新批次、P2 静态 Top20 批次（条件性 LightGCN/MCCLK），写批次/明细/理由；输出生成报告 | 样例用户批次/理由/回退、旧表零改动、资源/覆盖统计 |
| P4-4 | FastAPI 新契约：models*、recommendations、batches、generate（202/幂等/鉴权）、interest、predictions fail-closed；旧 14 路由回归 | OpenAPI/契约测试、旧接口/旧前端回归、鉴权/错误码、无假分数 |
| P4-5 | 事件接口 + 事件/outbox 表 + （可选、需审批）Kafka relay/consumer、平台用户最小表；默认关闭 | 幂等/时间字段/来源隔离、是否启用 Kafka/topic、资源 |
| P4-6 | Vue 新页面与去硬编码、旧 Tab 回归；`npm run build` + （批准后）镜像重建 | 数据真实/边界文案/异步交互/旧 Tab/回滚镜像 |
| P4-7 | 端到端测试、性能/安全审计、回滚演练、最终验收与快照 | 全部报告与历史资产 0 变化、回滚演练、最终结论 |

每阶段：前置快照 → 只写允许范围 → 后置快照对比 → 报告 → **立即停止等待人工验收**，不自动进入下一阶段。详见 `p4_implementation_plan.md`。

### 问题 13：有哪些问题会阻止进入 P4-1？

**结论：对 P4-1 本身（只读登记 + 哈希 + 有限冒烟，不写库、不重训、不改系统）不存在历史资产或技术硬阻断；进入 P4-1 前需人工确认范围与运行环境。真正会阻断 P4-3/P4-4"可服务模型"的因素如下。**

- **P4-1 启动前需人工确认（条件，非历史资产阻断）**：
  1. 确认 P4-0 10 份设计文档及 6 项待确认决策（manifest 注册根、`rec.mcclk_e1/e2/e4/e5` 独立 `model_id` 拆分、旧表零迁移策略、保留期/资源阈值、P4-2 `t_platform_user` 时机、P4-5 Kafka 范围）；
  2. 确认 P4-1 允许写入范围（仅 `stage_semantic/p4/registry/`、`p4/reports/`）；
  3. 确认 P4-1 冒烟使用的现有运行环境（不安装依赖/不改 API 容器）：若需加载 LightGCN/MCCLK 而现有环境不匹配，P4-1 只能如实记录 `dependency_mismatch`/未验证，不能临时装包。
- **会阻断后续"模型可服务"的问题（需人工决策，不在 P4-0 擅自处理）**：
  1. 阶段三最佳 E2 Ridge **权重未保存**、阶段二/三 **scaler 未保存** → 口碑预测无可服务模型；
  2. 阶段四最佳 Bias **bias 数组未保存**、NCF 劣于 Bias 且 API 无 torch → 评分预测无可服务模型；
  3. 阶段五/六 checkpoint 依赖环境与 API 容器不兼容、无离线导出适配器、MCCLK 仅 CUDA 验证 → 推荐只能先从 `rec.popularity` 与 P2 静态导入起步；
  4. `platform_user_id` 尚不存在 → 平台用户/在线事件/兴趣更新无法真实启用（需先建用户体系）；
  5. Kafka 新 topic 禁止自动创建、资源紧张 → P4-5 可能仅交付表/接口不启消费；
  6. 资源门限（可用内存 0.40–0.84 GB、C 盘 25–26 GB）限制全量生成与前端镜像重建需分时/分批。

### 问题 14：有哪些会破坏历史资产的风险？如何控制？

- **主要风险**：误改/覆盖/删除阶段一至六与 P1–P3 数据集/权重/配置/报告/manifest；误重训模型（历史产物多不可再生，如 E2 权重、Bias 参数已缺失）；误清理"无用文件"；误改旧 SQL 表/旧 API/旧前端/Compose/Docker/系统依赖；误用测试集做训练或模型选择；在数据库迁移中 ALTER/DROP 旧表；容器重启/升级导致运行环境变化；输出文件覆盖已有文件。
- **控制措施**：
  1. 每阶段前后全量 SHA256 快照比对（本阶段 920→930，0 修改/0 删除）；
  2. 新文件只写 `stage_semantic/p4/` 新目录；输出 `.tmp` + 原子重命名、拒绝覆盖；
  3. 不重训、不复制 checkpoint、不改阶段源码/旧表/旧路由/旧组件；P4-2 只建新表；P4-4 追加式挂载旧路由不改逻辑；P4-6 旧 Tab 保留；
  4. 模型登记 fail-closed（SHA256/配置/映射/依赖校验）；缺失产物如实标 `unavailable/experimental`，不伪造；
  5. 实时/回放隔离、平台/BX ID 隔离、P2 静态与在线兴趣隔离，避免概念与数据污染；
  6. 发现历史文件异常 → 立即停止、保留差异证据、报告人工，不自行恢复/覆盖；
  7. 不自动进入 P4-1，等待人工验收。

---

## 4. 结论

**有条件通过**（修订/确认以下指定设计问题与启动条件后，方可进入 P4-1）：

**A. 设计层面需在 P4-1 任务书中确认/小修的指定问题（不涉及修改历史资产或系统代码）：**

1. 确认 `model_id` 拆分策略：阶段六 E1/E2/E4/E5 作为独立 `model_id`（本设计建议）还是 `rec.mcclk` 的 4 个 `version`；
2. 明确 `platform_user_id`/`t_platform_user` 的引入时机（P4-2 或 P4-5 前）与登录/鉴权方案（dev token 起步）；
3. 明确 `POST /api/recommendations/generate` 在 worker 未就绪时的行为（返回 503 或允许创建由 worker 消费的 `pending` 批次），以及预测接口在模型不可用时是否只 fail-closed（本设计默认 fail-closed，不接受静默均值回退）；
4. 确认保留期/资源阈值默认值（批次 3 个/事件 90 天/磁盘余量建议 ≥8 GB）与 `t_event_outbox` 是否在 P4-2 预建；
5. 确认阶段三 E2 权重、阶段四 Bias 参数、scaler 缺失的处理：本设计接受"仅历史实验登记为 `unavailable/experimental`、P4 内不重训"；若要求其成为可服务模型，需另立训练任务并重新验收；
6. 确认 P4-5 是否启用 Kafka/创建 topic，或仅交付事件表/outbox/接口。

**B. 进入 P4-1 的硬条件（必须满足）：**

- 人工确认本报告与 10 份设计文档；确认历史资产快照比对结果（920 文件零修改、零删除；新增 10 文档）；确认 P4-1 只读登记/冒烟范围与写入目录，且启动前再次快照与资源检查（可用内存 ≥0.35 GB、磁盘余量充足）。
- 满足后 P4-1 可开展；**P4-0 至此停止，不自动进入 P4-1**。

**C. 不属于本次验收放行的事项（明确不宣称）：**

- 不存在可直接上线的完整模型推荐服务；不存在任何具备在线推理条件的模型；Kafka 实时链路未实现；平台用户、批次、理由、模型注册表均未落地；现有系统缺陷 B1–B18 未修复。上述均为 P4-1 以后的工作，须逐阶段人工验收。

---

## 5. 本阶段执行声明

- **已做**：只读扫描仓库/报告/JSON/配置/SQL/源码/OpenAPI；全量审计前/后哈希快照比对；P1/P2/P3 manifest 只读复核；编写 10 份设计文档（含本报告）。
- **未做**：未修改/删除/覆盖任何历史资产；未训练/重训模型；未生成/改写推荐结果；未修改系统代码（FastAPI/Vue/Spark/Kafka）；未执行 SQL、未连接数据库写操作；未建表；未改 Docker Compose/镜像/容器；未安装/升级依赖；未结束未知进程；未清理任何文件；未进入 P4-1。
- **等待**：人工审查本报告与设计文档，给出验收意见与 P4-1 任务书。

---

## 6. 待人工确认清单（汇总）

1. 是否接受 `model_id` 独立拆分（`rec.mcclk_e1/e2/e4/e5`）；
2. `t_platform_user` 与认证方案引入时机；
3. 生成接口 worker 未就绪时的行为与预测接口 fail-closed 策略；
4. 保留期/磁盘阈值默认值、`t_event_outbox` 预建时机；
5. 缺失模型产物（E2 Ridge/Bias/scaler）是否接受只登记不重训；
6. P4-5 是否启用 Kafka/创建 topic（人工审批）。
