# P4-0 · 模型注册与版本管理设计（p4_model_registry_design）

- 阶段：P4-0 工程集成前置审查与总体设计
- 编写日期：2026-12-28（UTC+8）
- 文档性质：**设计文档，未建表、未改模型、未写代码**。文中 `model_registry` 为逻辑表名，物理表名见 `p4_database_design.md`（`t_model_registry` / `t_model_deployment` / `t_model_registry_event`）。
- 证据来源：`p4_asset_inventory.md` §4、`p4_model_responsibility.md` §1；各阶段 `reports/metrics_summary.json`、`config.json`、`config_used.json`、`environment.json`、manifest 文件。

---

## 1. 目标与边界

**目标**：为所有"可被工程系统引用的模型/数据产物"建立统一的身份、版本、产物路径、SHA256 校验、训练数据/特征/映射/依赖版本、设备要求、状态与生命周期管理，保证：

1. 任一推荐批次都能追溯到唯一的 `model_id + version` 及其不可变产物；
2. 产物被替换、移动、损坏或依赖不兼容时能被发现并阻止使用（fail-closed）；
3. 部署版本可发布、可回滚，实验版本永不覆盖；
4. 模型不可用时 API 与生成任务有明确、可解释的降级/报错行为，不静默替换。

**边界**：
- 本阶段只定义模型与 manifest 规范，**不创建目录/文件/表**，不修改任何 checkpoint、配置、映射。
- 注册表管理"模型产物与数据产品"，不把评估策略（P3 E3）伪装成已训练模型，也不把 P2 静态 Top-20 描述为在线画像模型。
- 不要求所有模型都能在线推理；`deployed` 仅表示"允许离线生成任务引用"，`GET /api/models*` 只返回元数据。

---

## 2. 概念模型：实验版本 vs 部署版本

### 2.1 四个对象

| 对象 | 含义 | 存储形态（设计） | 是否可变 |
|---|---|---|---|
| 产物 Artifact | checkpoint/权重/向量/静态结果/配置/指标等实际文件 | 原地文件（不复制），由 manifest 记录路径与 SHA256 | **不可变**（禁止覆盖写） |
| 模型记录 `model_registry` | 一个逻辑模型的**一个实验版本**的完整元数据 | MySQL 表 `t_model_registry` + 不可变 `manifest.json` | 登记后除状态/备注外不可变 |
| 部署记录 `model_deployment` | 某业务槽位当前启用哪个 `model_id + version`，形成"部署版本" | MySQL 表 `t_model_deployment` + 审计事件表 | 可切换（发布/回滚），保留历史 |
| 注册事件 `model_registry_event` | 状态变更、发布、回滚、校验失败的审计日志 | MySQL 表 `t_model_registry_event` | 只追加 |

### 2.2 实验版本（Experiment Version）

- 标识：`(model_id, version)`，其中 `version` 形如 `v1.0.0-stage5`（见 §4.2）。
- 语义：**一次实验/训练的固定产物集合**。一旦登记，`checkpoint_path`、各文件 SHA256、`training_data_version`、`feature_version`、`id_mapping_version`、`dependency_version` 不得修改。
- 不因部署、回滚而改变；同一实验版本可以被多个部署版本引用，也可以被回滚后重新启用。
- 反例（禁止）：直接覆盖 `stage5_lightgcn/checkpoints/lightgcn_final.pt` 后仍沿用旧 `version`；这会被 SHA256 校验拦截并置 `unavailable`。

### 2.3 部署版本（Deployment Version）

- 标识：`deployment_version`（形如 `rel-2026.12.28-01`）+ `scope`（业务槽位，如 `recommendation.candidate_source`、`book_quality`、`rating`、`semantic_encoder`）。
- 语义：**某一时刻、某一业务槽位对外提供结果的一组模型版本快照**。一个部署版本可包含多条部署槽位记录（例如推荐候选源同时启用 `rec.popularity` 与 `rec.lightgcn`）；同一槽位同一时刻只有一个 `active` 记录。
- 发布：人工验收后写入新的 `model_deployment` 行，`status='active'`，旧记录置 `status='previous'`；**不会删除或修改旧批次引用的记录**。
- 回滚：新建一条部署记录把 `active` 指回旧版本（或把 `previous` 重新置 `active`），并写 `model_registry_event`（`event_type='rollback'`）。旧批次仍按自身记录的 `model_id + model_version` 解读，不随回滚改变。
- 为什么分离：阶段五 LightGCN 有 `lightgcn_final.pt` 与 `lightgcn_best_val.pt` 两个 checkpoint、阶段六有 4 组 E1/E2/E4/E5 checkpoint，若把"当前用哪个"编码进模型记录本身，会导致重新部署时改动实验事实，无法审计。

### 2.4 状态机

```mermaid
stateDiagram-v2
  [*] --> experimental: 实验完成但产物未完整登记
  experimental --> registered: 产物完整 + manifest/SHA256 写入
  registered --> validated: P4-1 冒烟/配置/映射/依赖校验通过
  validated --> deployed: 人工批准发布到某业务槽位
  deployed --> deprecated: 被新版本替换或业务下线
  deprecated --> archived: 历史批次保留期结束/归档
  deployed --> unavailable: SHA256 不匹配/依赖缺失/运行失败
  validated --> unavailable: 校验失败/产物丢失
  registered --> unavailable: 文件缺失/哈希不符
  unavailable --> registered: 修复/重新定位产物并通过校验
  unavailable --> archived: 确认不再使用
  experimental --> archived: 废弃实验
  archived --> [*]
```

| `model_status` | 含义 | 是否可被生成任务引用 | 是否可被 API 作为可用模型展示 |
|---|---|---|---|
| `experimental` | 实验阶段/产物不完整，未完成登记 | 否 | 是（标记不可用原因） |
| `registered` | 已登记产物，未通过 P4-1 验证 | 否 | 是（标记未验证） |
| `validated` | 通过产物/配置/映射/依赖冒烟校验 | 仅经人工批准的生成任务 | 是（`available_for_generation=true`） |
| `deployed` | 已发布到业务槽位，可用于离线生成 | 是 | 是（`available_for_generation=true`） |
| `deprecated` | 已停止新批次使用，仅历史可读 | 否（历史批次仍可读） | 是（`deprecated=true`） |
| `unavailable` | 产物缺失/哈希不符/依赖不可用，禁止使用 | 否（必须 fail-closed） | 是（返回不可用原因） |
| `archived` | 归档，仅审计 | 否 | 否（默认列表隐藏，详情可查） |

> 说明：`deployed` 不是"在线推理服务已上线"的同义词。本项目 P4 中所有模型推理/生成仍在离线 worker 完成；`deployed` 仅代表"作为离线批量生成的已批准来源"。

---

## 3. `model_registry` 字段设计

任务书要求的 15 个字段全部保留；扩展字段用于可校验性与审计。类型为 MySQL 逻辑类型（P4-2 建表时落实）。

| # | 字段 | 类型 | 必填 | 说明 | 示例 / 取值约束 |
|---|---|---|---|---|---|
| 1 | `model_id` | VARCHAR(64) | 是 | 逻辑模型稳定标识（小写、点分、不含版本） | `rec.lightgcn`、`rec.mcclk_e5`、`rec.popularity`、`rating.ncf_neumf`、`book_quality.ridge_b`、`semantic.encoder_minilm`、`semantic.p2_top20` |
| 2 | `model_name` | VARCHAR(128) | 是 | 人类可读名称 | `LightGCN（阶段五）`、`MCCLK v2.1 E5（无KG）` |
| 3 | `algorithm` | VARCHAR(64) | 是 | 算法族 | `LightGCN`、`MCCLK`、`Popularity`、`NeuMF(NCF)`、`Ridge`、`MLP`、`Bias`、`MiniLM-encoder`、`SemanticProfileTop20` |
| 4 | `stage` | VARCHAR(32) | 是 | 来源阶段/实验阶段 | `stage2`、`stage3_text`、`stage4_ncf`、`stage5_lightgcn`、`stage6_mcclk`、`stage_semantic_p1`、`stage_semantic_p2`、`legacy_export` |
| 5 | `version` | VARCHAR(32) | 是 | **实验版本**，与 `model_id` 联合唯一 | `v1.0.0-stage5`、`v2.1.0-stage6-e5`、`v1.0.0-legacy` |
| 6 | `checkpoint_path` | VARCHAR(512) | 视类型 | 主产物路径（相对仓库根或注册根；禁止绝对临时路径）；数据产品可为空 | `项目代码/model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt` |
| 7 | `config_path` | VARCHAR(512) | 是 | 训练/导出配置或配置快照路径；若配置内嵌 checkpoint 则指向包含配置的 JSON/报告并置 `config_embedded=true` | `.../stage6_mcclk/training_v2_1/runs/formal/E5_MCCLK_BCE_no_KG/grid/lr0.001_reg0.001/config_used.json` |
| 8 | `metrics_path` | VARCHAR(512) | 是 | 评估指标 JSON/报告路径（只读引用，不复制） | `项目代码/model_datasets/stage5_lightgcn/reports/metrics_summary.json` |
| 9 | `training_data_version` | VARCHAR(256) | 是 | 训练/拟合数据的版本标识（路径 + 关键文件 SHA256 或 split manifest 版本）；数据产品填上游依赖版本 | `stage5.train_positive:eb9f8c1f…; split_manifest:v1` |
| 10 | `feature_version` | VARCHAR(256) | 是 | 特征/预处理版本（TF-IDF 配置哈希、SVD、归一化/编码器、语义编码语料版本等）；若依赖未保存需显式记 `MISSING` | `tfidf:v1:sha256(…); scaler:MISSING` |
| 11 | `id_mapping_version` | VARCHAR(256) | 是 | ID 映射版本：`user_id_map.json`、`book_id_map.json`、`book_embedding_mapping.csv`、`user_semantic_mapping.csv`、阶段五图内局部索引规则的 SHA256/版本 | `u_map:sha256(a1b2…); b_map:sha256(c3d4…); graph_local_index:v1` |
| 12 | `dependency_version` | JSON / TEXT | 是 | 运行依赖版本快照（Python、torch、numpy、sklearn、transformers、CUDA 等） | `{"python":"3.11.3","torch":"2.11.0+cu126","numpy":"2.2.6"}` |
| 13 | `device_requirement` | VARCHAR(64) | 是 | 产物被加载/生成所需设备 | `cpu`、`cuda_6gb`、`cpu_or_cuda`、`none_static_import` |
| 14 | `model_status` | VARCHAR(16) | 是 | 生命周期/可用状态（见 §2.4） | `experimental` / `registered` / `validated` / `deployed` / `deprecated` / `unavailable` / `archived` |
| 15 | `created_at` | DATETIME(6) | 是 | 登记时间（UTC） | `2026-12-28T10:00:00Z` |
| 16 | `artifact_manifest_path` | VARCHAR(512) | 是（扩展） | 该版本不可变 manifest 文件路径；包含全部产物及 SHA256 | `stage_semantic/p4/registry/manifests/rec.lightgcn/v1.0.0-stage5.json` |
| 17 | `artifact_sha256` | CHAR(64) | 视类型 | 主产物 SHA256（便于快速校验；完整列表在 manifest） | `787b35f2…` |
| 18 | `artifact_size_bytes` | BIGINT | 视类型 | 主产物大小 | `36510057` |
| 19 | `artifact_status` | VARCHAR(16) | 是（扩展） | 产物完整性：`complete` / `incomplete` / `missing` / `hash_mismatch` | 与 `model_status=unavailable` 联动 |
| 20 | `artifact_type` | VARCHAR(16) | 是（扩展） | `model_checkpoint` / `encoder` / `data_product` / `baseline` | P2 Top-20 为 `data_product`；Popularity 为 `baseline` |
| 21 | `input_schema` / `output_schema` | VARCHAR(64) | 是（扩展） | 输入/输出契约版本（与 `p4_api_contract.md` 对齐） | `rating_input.v1`、`book_quality_output.v1` |
| 22 | `eval_protocol` | VARCHAR(128) | 是 | 指标对应的评估协议（测试集/候选/口径），防止跨协议横比 | `stage5_100cand_test_seed4242`、`p3_e2_top20_test`、`stage1_book_split_test` |
| 23 | `code_path` / `code_commit` | VARCHAR(256) | 否 | 训练/导出代码路径与仓库 commit（可空，尽量记录） | `.../stage5_lightgcn/stage5_lightgcn.py`、`8465b71` |
| 24 | `owner` / `notes` / `updated_at` | — | 否 | 维护说明；`notes` 记录已知限制（如"禁止宣称 SOTA"） | — |

**约束建议**：
- 唯一键 `uk_model_version (model_id, version)`；
- 检查约束（应用层/DB 均校验）：`model_status`、`artifact_status`、`artifact_type` 枚举合法；
- `checkpoint_path`/`config_path`/`metrics_path` 指向仓库内受控路径，禁止 `..` 越界与临时目录；
- `model_status IN ('validated','deployed')` 时必须 `artifact_status='complete'` 且 `artifact_sha256` 非空；
- 不存二进制，只存路径与哈希；不复制 checkpoint（C 盘仅剩约 25 GB）。

---

## 4. 版本命名与校验规则

### 4.1 `model_id` 命名规范

`<业务域>.<模型简称>`，小写字母/数字/下划线/点；业务域：`book_quality`、`rating`、`rec`、`semantic`。同一逻辑模型的不同实验（E1/E2/E4/E5）用独立 `model_id` 还是同 `model_id` 不同 `version`？

- 结论：**同一算法族不同实验配置用同一 `model_id` + 不同 `version`**（如 `rec.mcclk` 的 E1/E2/E4/E5 为同 `model_id` 不同版本，或按阶段七规划拆为 `rec.mcclk_e1/e2/e4/e5` 独立模型）。
- 为与阶段七规划种子一致并减少歧义，**本设计采用独立 `model_id`**：`rec.mcclk_e1`、`rec.mcclk_e2`、`rec.mcclk_e4`、`rec.mcclk_e5`；因为 E1–E5 损失函数/视图不同，评估与职责不同，独立注册更清晰。LightGCN 不同历史版本才用同 `model_id` 不同 `version`。

### 4.2 `version` 规则

- 形如 `v<major>.<minor>.<patch>-<stage-tag>`，如 `v1.0.0-stage5`；
- 登记后不可变；重新导出同一 checkpoint 但配置/映射不同 → 新 `version`（如 `v1.0.1-stage5`）；
- 禁止用 `latest`、`final`、`best` 作为 version；文件名可保留原样（如 `lightgcn_final.pt`），版本以注册表为准；
- `deployment_version` 独立于 `version`，形如 `rel-YYYY.MM.DD-NN`，记录在 `t_model_deployment`，不写回 `t_model_registry`。

### 4.3 `training_data_version` / `feature_version` / `id_mapping_version`

- `training_data_version`：至少包含训练文件路径 + SHA256（或引用已固化的 split/interaction manifest 路径+哈希）；训练数据涉及的每份文件在 manifest 中列出；
- `feature_version`：模型输入的特征/预处理器版本。**注意**：阶段二/三部分模型只保存模型文件，`StandardScaler` 未保存；这类模型必须写 `scaler:MISSING` 且 `artifact_status=incomplete`，不得登记为 `validated`；
- `id_mapping_version`：必须列出该模型推理/生成时使用的全部映射（`user_id_map.json`、`book_id_map.json`、`book_embedding_mapping.csv`、`user_semantic_mapping.csv`），以及阶段五图局部索引生成规则（warm 用户按 `user_index` 升序 0..47,019、图书按 `book_index` 升序 0..95,590，见 `stage5_lightgcn/graph_builder.py`）。映射变更必须生成新版本，禁止沿用旧版本号。

### 4.4 依赖与设备版本

- `dependency_version` 至少记录 Python、torch、numpy；语义模型另记 transformers/sentence-transformers、模型 commit；sklearn 模型记 sklearn 版本；CUDA 模型记 CUDA/torch CUDA 版本。
- 已有实测差异必须显式登记（证据：各阶段报告/环境文件）：
  - 阶段五运行时：Python 3.13.14 / torch 2.16.0+cpu / numpy 2.5.5；
  - 阶段六：Python 3.11.3 / torch 2.11.0+cu126 / CUDA 12.6 / numpy 2.2.6（RTX 4050 6 GB）；
  - P1：Python 3.11.3 / torch 2.11.0+cu126 / transformers 5.8.0 / numpy 2.2.6；
  - API 容器：Python 3.10.22，无 torch/numpy/pandas。
- 不同 Python/torch 版本（3.13/torch 2.16 vs 3.11/torch 2.11）不能假定 checkpoint 可直接互载；P4-1 必须做加载冒烟验证，失败则置 `unavailable` 并记录原因。

---

## 5. 模型清单与首次登记建议

> 下表"首次登记状态建议"是 P4-1 完成 manifest/SHA256 与冒烟校验后**可申请**的状态，P4-0 不写入任何表。缺失权重/参数的模型不得登记为 `validated`/`deployed`。

| `model_id` | 算法/阶段 | 主产物与路径 | 配置/指标证据 | 主要映射/数据依赖 | 设备要求 | 产物完整性（现状） | 首次登记状态建议 / 阻塞原因 |
|---|---|---|---|---|---|---|---|
| `rec.popularity` | Popularity / `legacy_export` | 无 checkpoint；生成逻辑 `bigdata-lab/p_book/model/export_recommendations.py`（`build_popularity`） | 指标见 `stage5_lightgcn/reports/metrics_summary.json`、`stage6_mcclk/final_test_v2_1/model_results/Popularity.json`；配置内嵌脚本 | `bx_user_id`、`bx_book_id`；现写 `t_recommendation` | `none_static_import`（离线 SQL 生成） | 逻辑完整但无统一 manifest；候选口径与兜底口径不一致（B5） | `validated`（候选）；需 P4-1 固定导出规则与口径，P4-3 改造成本表写入 |
| `rec.lightgcn` | LightGCN / `stage5_lightgcn` | `stage5_lightgcn/checkpoints/lightgcn_final.pt`（36,510,057 B，SHA256 `787b35f2…`）；另有 `lightgcn_best_val.pt`、`models/lightgcn.py` | 配置记录于 `reports/metrics_summary.json`、`reports/experiment_report.md`；指标 Test R@20 0.5942 / N@20 0.4053 / MRR@20 0.3497 | `user_id_map.json`、`book_id_map.json`；图局部索引由 `graph_builder.py` 生成；训练 `train_positive.csv`（SHA256 `eb9f8c1f…`） | `cpu`（CPU 可跑；运行时 Py3.13/torch2.16+cpu） | 产物完整，**无导出适配器/无配置独立 JSON** | `validated`（候选，需 P4-1 加载冒烟 + P4-3 适配器）；不得描述为在线服务就绪 |
| `rec.bpr_mf` | BPR-MF / `stage5_lightgcn` | `stage5_lightgcn/checkpoints/bpr_mf_final.pt`、`bpr_mf_best_val.pt`、`models/bpr_mf.py` | `reports/metrics_summary.json`：Test R@20 0.4130 | 同阶段五映射 | `cpu` | 产物完整；仅作为基线 | `registered` 或 `experimental`（不进入首批候选，除非回归需要） |
| `rec.itemknn` | ItemKNN / `stage5_lightgcn` | `stage5_lightgcn/models/itemknn_similarity_top80.npz`（K=80）、`itemknn.py` | Test R@20 0.2953 | 同阶段五映射 | `cpu` | 产物存在；仅基线 | `experimental`/`registered`（不进入首批候选） |
| `rec.mcclk_e1` | MCCLK BCE / `stage6_mcclk` | `training_v2_1/runs/formal/E1_MCCLK_BCE/grid/lr0.001_reg0.001/best_checkpoint.pt`（49,562,992 B） | `config_used.json`、`final_test_v2_1/model_results/E1_MCCLK_BCE.json`；Test R@20 0.487349 | 阶段五图/候选；kNN top-10,000；KG 作者视图 | `cuda_6gb`（推理峰值显存 293–364 MB） | checkpoint 完整，SHA256 见 `checkpoint_manifest.json` | `registered`（需 P4-1 依赖/结构校验；CPU 未验证） |
| `rec.mcclk_e2` | MCCLK BPR / `stage6_mcclk` | `.../E2_MCCLK_BPR/grid/lr0.001_reg0.001/best_checkpoint.pt`（49,546,608 B） | 同上；Test R@20 0.520825 | 同上 | `cuda_6gb` | 完整；E2 达 80 epoch 上限（训练设置限制须在 notes 记录） | `registered` |
| `rec.mcclk_e4` | MCCLK BCE no contrast / `stage6_mcclk` | `.../E4_MCCLK_BCE_no_contrast/grid/lr0.001_reg0.001/best_checkpoint.pt`（49,565,168 B） | 同上；Test R@20 0.487738 | 同上 | `cuda_6gb` | 完整 | `registered` |
| `rec.mcclk_e5` | MCCLK BCE no KG / `stage6_mcclk`（阶段六最佳） | `.../E5_MCCLK_BCE_no_KG/grid/lr0.001_reg0.001/best_checkpoint.pt`（48,199,280 B）；另有 `lr0.001_reg0.0001` 等 grid 子目录，须选 `reg0.001` | `config_used.json`、`environment.json`、`summary.json`、`model_results/E5_MCCLK_BCE_no_KG.json`；Test R@20 0.541650 / N@20 0.363113 / MRR@20 0.309912 | 阶段五映射 + kNN + 作者 KG（E5 无 KG） | `cuda_6gb` | 完整；v2.1 项目适配版，非原版 MCCLK；**仍低于 LightGCN/Popularity 的 R@20** | `validated`（候选；notes 必须写清限制与测试结果，禁止称 SOTA） |
| `rec.semantic_p2_top20` | P2 语义 Top-20 数据产品 / `stage_semantic_p2` | 非 checkpoint；`stage_semantic/predictions/semantic_recommendations_top20.csv`（706,120 行，SHA256 `fd023a5d…`） | `stage_semantic/results/p2_validation_report.json`、`p2_top20_stats.json`、`reports/p2_validation_report.md` | `user_semantic_mapping.csv`（`user_index→bx_user_id→semantic_profile_index`）；候选 `book_embedding_mapping.csv`（`embedding_index→bx_book_id`）；依赖 `semantic.encoder_minilm` | `none_static_import` | 完整（静态结果）；仅覆盖 35,306 个有画像用户 | `validated`（作为离线静态来源导入；**不是动态在线画像**） |
| `semantic.encoder_minilm` | 句向量编码器 / `stage_semantic_p1` | `stage_semantic/model/all-MiniLM-L6-v2/`（10 文件 91,578,299 B；`model.safetensors` 90,868,376 B，SHA256 `53aa5117…`） | `configs/model_e1_minilm.json`、`results/embedding_metadata.json`、`results/file_manifest.json`（31 文件 SHA256 `88f0c734…`） | 编码语料 `encoding_corpus.jsonl`、`book_embedding_mapping.csv`；模型 commit `1110a243…` | `cuda_6gb`（GPU 峰值 0.159 GB；CPU 编码未实测） | 完整；P2/P3 依赖 | `registered`（P4 阶段仅作依赖登记，不用于在线编码） |
| `book_quality.ridge_b` | Ridge 方案 B / `stage2` | `model_experiments/rating_prediction/ridge/model_schemeB.joblib`（730 B，SHA256 `a77fb708…`） | `ridge/config.json`、`ridge/metrics.json`（MAE 0.4826 / RMSE 0.6335 / R² 0.1912） | 阶段一口碑 split `book_rating_*.csv`；特征编码器/scaler **未保存** | `cpu` | **不完整（特征预处理缺失，无法对新输入复现）** | `experimental` / `unavailable`（禁止作为可服务模型；若要用需重新训练并保存预处理，属新实验） |
| `book_quality.mlp_b` | MLP 方案 B / `stage2` | `model_experiments/rating_prediction/mlp/model_schemeB.pt`（47,893 B，仅 state_dict + d_in） | `mlp/config.json`、`mlp/metrics.json`（MAE 0.4883） | 同上；预处理/scaler 未保存 | `cpu` | **不完整** | `experimental` / `unavailable` |
| `book_quality.ridge_e1_strict` | E1 Ridge / `stage3_text` | `stage3_text/models/ridge_E1_strict.joblib`（730 B，SHA256 `96afb4bb…`） | `reports/experiments_summary.json`、`stage3_report.md`；MAE 0.4828 | 阶段一 split；`StandardScaler` **未保存** | `cpu` | **不完整（预处理缺失）** | `experimental` / `unavailable` |
| `book_quality.mlp_e1_strict` | E1 MLP / `stage3_text` | `stage3_text/models/mlp_E1_strict.pt`（47,893 B） | 同上；MAE 0.4794 | 同上；scaler 未保存 | `cpu` | **不完整** | `experimental` / `unavailable` |
| `book_quality.ridge_e2_tfidf` | E2 Ridge+TF-IDF（阶段三最佳） / `stage3_text` | **权重未保存**（无 `.joblib` 文件；仅 `predictions/E2_ridge_tfidf.csv`） | `experiments_summary.json`（MAE 0.4755 / RMSE 0.6237 / R² 0.2159）；`tfidf_config.json`、`tfidf_vectorizer.joblib`（472 KB） | `tfidf_vectorizer.joblib`；`StandardScaler` 未保存；无模型权重 | `cpu` | **缺失主产物** | `experimental` / `unavailable`（**P4-1 不得将其作为候选服务模型**；若 P4 需要最佳口碑模型，须人工决定是否重训，不得自动重训） |
| `book_quality.mlp_e2m_tfidf_svd` | E2m MLP TF-IDF+SVD / `stage3_text` | `stage3_text/models/mlp_E2m_tfidf_svd.pt`（113,429 B） | `experiments_summary.json`；MAE 0.4833 | TF-IDF、SVD、scaler 未保存（待核对） | `cpu` | 部分/不完整 | `experimental` |
| `rating.bias` | Bias Model λ=5 / `stage4_ncf` | **bias 数组未保存**；仅 `models/baseline_parameters.json`（`global_mean=7.63093667726698`, `bias_lambda=5.0`，SHA256 `04ea6202…`） | `reports/metrics_summary.json`（Test MAE 1.2703 / RMSE 1.6187 / R² 0.2310，优于 NCF） | `user_id_map.json`、`book_id_map.json`；全量 bias 参数缺失 | `cpu` | **不完整（无法还原用户/物品偏置）** | `experimental` / `unavailable`（**不得宣称 NCF 优于 Bias**；Bias 才是阶段四最佳评分预测器） |
| `rating.ncf_neumf` | NCF NeuMF / `stage4_ncf` | `stage4_ncf/models/ncf_best.pt`（27,969,221 B，SHA256 `3af4e7ae…`；含 state_dict/users/items/eval_protocol） | `ncf_train_log.json`、`reports/metrics_summary.json`（Test MAE 1.3040，裁剪 1.3034；劣于 Bias） | `user_id_map.json`、`book_id_map.json`；阶段四留一测试协议 | `cpu_or_cuda`（torch） | 产物完整；API 容器无 torch；工程实时推理未实现 | `registered`（仅研究/离线；notes 注明劣于 Bias） |
| `strategy.e3_hybrid` | E3 混合策略（非独立模型） / `stage_semantic_p3` | 无 checkpoint；P3 逐用户排名 CSV + `p3_e3_results.json` | `p3_metadata.json`（`is_pure_semantic=false`、`fallback_used=true`、`e3b_executed=false`） | 依赖 LightGCN/Popularity/P2 结果与 layer 规则 | `cpu`（规则） | 非模型，不应登记为 checkpoint 模型；**列为策略配置，不在 `model_registry` 中伪装成已训练模型**（或单列 `artifact_type='strategy'` 且 `model_status='experimental'`） | 不入首批可服务模型；P4-3 如实现规则需单独验收 |

> 注：以上"首次登记状态建议"仅用于 P4-1 执行时参考；`rec.popularity` 旧链路当前在运行，但未受注册表管理，不能因此将其写成"已注册/已验收"。

---

## 6. Manifest 规范与校验

### 6.1 Manifest 存放（设计，不创建）

- 注册根（建议）：`项目代码/model_datasets/stage_semantic/p4/registry/`
  - `manifests/<model_id>/<version>.json`：每版本一个不可变 manifest；
  - `index.json`：注册表文件索引（与 DB 同步的只读快照，便于离线核对）；
  - `checks/`：P4-1 生成的校验结果（新增文件，不覆盖历史）。
- 所有路径写**仓库相对路径**；SHA256 为小写 64 位十六进制；文件大小字节数。
- P4-1 只新增 `p4/` 下文件，不修改任何历史阶段目录。

### 6.2 Manifest 示例（以 `rec.lightgcn` 为例）

```json
{
  "schema_version": "p4.manifest.v1",
  "model_id": "rec.lightgcn",
  "model_name": "LightGCN（阶段五）",
  "algorithm": "LightGCN",
  "stage": "stage5_lightgcn",
  "version": "v1.0.0-stage5",
  "artifact_type": "model_checkpoint",
  "created_at": "2026-12-28T10:00:00Z",
  "training_data_version": {
    "train_positive": {
      "path": "项目代码/model_datasets/stage5_lightgcn/data/train_positive.csv",
      "sha256": "eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176"
    },
    "graph_local_index_rule": "stage5.graph_builder.v1（warm user/book 升序重编号）"
  },
  "feature_version": {
    "name": "graph_implicit_rating>=8",
    "note": "无特征预处理 scaler；输入为交互图"
  },
  "id_mapping_version": {
    "user_id_map": {
      "path": "项目代码/model_datasets/stage4_ncf/mappings/user_id_map.json",
      "sha256": "待 P4-1 计算并固化"
    },
    "book_id_map": {
      "path": "项目代码/model_datasets/stage4_ncf/mappings/book_id_map.json",
      "sha256": "待 P4-1 计算并固化"
    },
    "local_index_rule": "graph_builder.build_graph.v1"
  },
  "dependency_version": {
    "python": "3.13.14",
    "torch": "2.16.0+cpu",
    "numpy": "2.5.5"
  },
  "device_requirement": "cpu",
  "eval_protocol": "stage5_100cand_test_seed4242",
  "artifacts": [
    {
      "role": "checkpoint_final",
      "path": "项目代码/model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt",
      "size_bytes": 36510057,
      "sha256": "787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea"
    },
    {
      "role": "config_summary",
      "path": "项目代码/model_datasets/stage5_lightgcn/reports/metrics_summary.json",
      "size_bytes": "待 P4-1 计算",
      "sha256": "待 P4-1 计算"
    },
    {
      "role": "metrics",
      "path": "项目代码/model_datasets/stage5_lightgcn/reports/metrics_summary.json",
      "size_bytes": "待 P4-1 计算",
      "sha256": "待 P4-1 计算"
    }
  ],
  "config_embedded": false,
  "status_at_registration": "registered",
  "known_limitations": [
    "仅支持离线批量生成；无在线推理服务",
    "冷用户/冷图书需回退 Popularity，不得用常数 0 分冒充推荐",
    "项目代码/model_datasets/stage5_lightgcn 运行时为 Python 3.13/torch 2.16，与 API 容器 3.10 不兼容"
  ]
}
```

### 6.3 校验流程（P4-1 实施，本阶段只设计）

1. **存在性校验**：manifest 中列出的每个文件必须存在；`size_bytes` 与实际一致。
2. **SHA256 校验**：逐文件重算 SHA256 与 manifest 一致；不一致 → 该版本 `artifact_status='hash_mismatch'`、`model_status='unavailable'`，写 `model_registry_event`，**阻止任何生成任务引用**。
3. **配置校验**：`config_path` 存在且关键超参（如 LightGCN `emb64_L2_lr1e-3_reg1e-3`、MCCLK `lr0.001_reg0.001`）与注册记录一致；配置文件哈希纳入 manifest。
4. **映射校验**：`user_id_map.json`、`book_id_map.json` 等哈希与登记一致；抽查映射方向（`book_id_map` 键是 `bx_book_id`，值是 `model_book_index`，禁止反用）。
5. **依赖校验**：生成 worker 的 Python/torch/numpy 版本满足 `dependency_version` 约束；不满足时拒绝加载并报 `DEPENDENCY_MISMATCH`；禁止自动升级/安装依赖。
6. **加载冒烟（Smoke）**：从 checkpoint 构建模型、加载 state_dict、对固定 1–2 个用户产出 Top-5（不访问测试集标签，不写库），输出结构/维度/索引范围校验；失败即 `unavailable`。
7. **契约校验**：输出 item 的 bx_book_id 必须存在于 `book_id_map`/统一图书表；`user_id` 必须在对应映射中；禁止输出 NaN/越界索引。
8. **fail-closed**：任何校验失败都不得把该版本用于生成或展示为可用；API 返回 `MODEL_UNAVAILABLE` 并在 `model_registry` 中保留原因。不得自动重训、自动替换或静默回退到同名其他版本；回退必须按部署记录显式执行。

### 6.4 防替换 / 防篡改

- 所有历史产物目录保持只读使用；P4 不在原路径写文件，不移动/重命名 checkpoint；
- 生成任务加载前强制校验 manifest SHA256（至少主 checkpoint + 映射），不通过立即中止；
- manifest 自身路径与哈希登记在 DB/索引中，状态变更只追加事件，不修改历史 manifest；
- 检测到历史文件被改动：**停止相关生成/查询，报告人工**，不自行覆盖恢复（与全局历史资产保护规则一致）。

---

## 7. 回滚设计

| 场景 | 操作 | 影响 | 回滚对象 |
|---|---|---|---|
| 新模型上线后指标/行为异常 | 将上一部署版本重新置 `active`（新建 `deployment_version` 或恢复 `previous`），当前版本置 `deprecated` 或 `unavailable` | 后续生成走旧版本；**已有批次不变**，API 按各自 `model_version` 解释 | 部署记录 + 事件日志 |
| 某版本产物损坏 | 状态置 `unavailable`，生成任务拒绝该版本；若槽位有 `previous` 可用版本，按人工批准切回 | 该版本历史批次仍可读但标注不可用/需重生成 | 模型记录 + 部署记录 |
| 批次写错 | 新建新 batch（新 `batch_id`）覆盖为当前有效；旧 batch 置 `superseded`，不删除 | 查询默认取最新 `completed` 批次；审计可查旧批次 | 推荐批次表 |
| 数据库/代码层问题 | P4-2/P4-3 新表与新代码采用 feature flag；关闭开关回到旧 `/api/recommend/{user_id}` 链路 | 不影响旧 popularity 接口 | 配置开关 + 代码回滚（后续阶段） |

**回滚原则**：
1. 永远不覆盖旧 checkpoint、旧配置、旧映射、旧批次；回滚靠"切换指针"而非"还原文件"。
2. 回滚必须留下 `model_registry_event`（操作人/时间/原因/前后版本）。
3. 回滚后若需重新生成推荐，必须产生新 `batch_id`；不修改历史批次的 `model_version`。
4. 回滚不改变历史阶段实验报告与指标；不得为了"让新版本好看"重算旧指标。

---

## 8. 避免不兼容

| 不兼容维度 | 风险例子 | 控制手段 |
|---|---|---|
| 训练/推理框架版本 | 阶段五 Python 3.13/torch 2.16 vs 阶段六 3.11/torch 2.11 vs API 3.10 无 torch | `dependency_version` 登记 + P4-1 冒烟；生成 worker 独立环境；API 永不加载模型 |
| ID 映射 | 将 `book_id_map` 键/值反用（键是 `bx_book_id`，值是 `model_book_index`）；将 `embedding_index` 当 `bx_book_id` | `id_mapping_version` + 生成前校验索引范围 + 适配器单元测试（P4-3） |
| 特征/预处理 | 阶段二/三 scaler 未保存；TF-IDF/SVD 版本变化 | `feature_version` 标记 `MISSING`；缺预处理一律 `unavailable`，不得用默认 scaler 猜 |
| 特征/评估口径 | 阶段四测试协议（留一）与阶段五/六 100 候选协议不同；P3 各子集不同 | `eval_protocol` 必填；文档/API 返回协议字段，禁止跨协议排序展示为"同一榜单" |
| 输入/输出 schema | API 请求字段与生成结果字段不一致 | `input_schema`/`output_schema` 版本 + 契约测试（P4-4） |
| 设备 | MCCLK 仅 CUDA 验证，CPU 未验证；API/worker 无 GPU | `device_requirement` 登记；生成任务遇到设备不满足直接失败，不自动降级假装可用 |
| 数据口径 | 四个图书口径（270,997/270,930/2,443/5,040）；P2 候选含阶段四外 2,509 本 | `training_data_version` 与 manifest 明确图书口径；API 返回 `book_id`/`bx_book_id` 并校验存在性；跨口径展示标注 |

---

## 9. 模型不可用时的处理

| 场景 | `model_status` | API/生成行为 | 禁止行为 |
|---|---|---|---|
| 产物缺失（如 E2 Ridge 权重缺失） | `unavailable`（或 `experimental`） | `GET /api/models/{id}` 返回状态与 `unavailable_reason`；预测接口拒绝并提示不可用（不返回假分数） | 用测试集预测 CSV 冒充模型可服务；自动重训 |
| SHA256 不匹配 | `unavailable` + `artifact_status='hash_mismatch'` | 生成任务 fail-closed；事件日志记录；告警给人工 | 跳过校验继续加载；覆盖原文件"修复" |
| 依赖不满足（无 torch/版本不符） | `unavailable` 或 `registered` 但 `runtime_ready=false` | 生成任务拒绝；`/api/models` 显示 `runtime_ready` 与原因 | 在 API 容器临时 pip install；自动升级依赖 |
| 设备不满足（需 CUDA 无 GPU） | `registered` 但 `runtime_ready=false` | 生成任务只允许在具备设备的 worker 执行；API 只读元数据 | 在 CPU 上强行加载并输出未验证结果 |
| 无该用户结果（冷启动/无画像） | 模型可用但用户不可用 | 推荐接口按策略回退（Popularity），响应明确 `fallback=true`、`fallback_reason`、`batch_id` | 把 Popularity 结果标成 LightGCN/语义结果；伪造 `batch_id` |
| 模型未发布（`experimental`/`registered`） | — | 不允许作为生成来源；若请求指定则 409/422 明确错误 | 静默改用其他模型且不标注 |
| 部署回滚中 | 旧版本 `previous` 重新 `active` | 新请求走新 active；旧批次保留原版本 | 修改历史批次归属 |

**降级顺序（推荐场景，必须显式标记）**：
1. 最新 `completed` 且未过期的个性化批次（LightGCN/MCCLK/P2/E3，按已发布槽位）；
2. 若用户无有效批次或模型不可用：Popularity 批次/回退规则（`fallback=true`，`reason_code=COLD_START_OR_NO_BATCH`）；
3. 若 Popularity 也不可用：返回空列表 + 明确错误码/状态，不返回随机/假数据。

---

## 10. 与数据库、API 的衔接

- 物理表与迁移方案见 `p4_database_design.md`：`t_model_registry`（字段对应 §3）、`t_model_deployment`、`t_model_registry_event`。
- 模型元数据 API 见 `p4_api_contract.md`：`GET /api/models`、`GET /api/models/{model_id}`、`GET /api/models/{model_id}/metrics`；只读，不触发加载/推理。
- 推荐批次中的 `model_id`/`model_version` 外键逻辑引用 `t_model_registry(model_id, version)`；不强制物理外键（避免迁移锁表，P4-2 评估后决定），由生成任务写入前校验。
- `metrics` 返回必须带 `eval_protocol`、`split`、`dataset_version`、`caveats`（如"NCF 劣于 Bias"、"P3 协议不同不可横比"），避免前端硬编码错误结论（现有 `ModelsView.vue` 硬编码 MLP 0.4845 属 B7，P4-6 处理）。

---

## 11. 待人工确认

1. 是否为阶段六 E1/E2/E4/E5 建 4 个独立 `model_id`（本设计建议）还是合并为 `rec.mcclk` 的 4 个 `version`；
2. 阶段三 E2 Ridge 权重缺失、阶段四 Bias 参数缺失：是否接受其仅作历史实验记录（`experimental/unavailable`），不在 P4 内重训；若需要可服务的最佳口碑/评分模型，需另立训练任务（本阶段禁止重训）；
3. 是否允许 `rec.popularity` 作为唯一进入新批次表的基线来源（P4-1/P4-3 验收范围）；
4. manifest 注册根位置是否为 `项目代码/model_datasets/stage_semantic/p4/registry/`（不污染历史目录）；
5. 模型 `notes` 中必须保留的结论边界（NCF 非最佳评分；MCCLK E5 非 SOTA；P3 不可横比；E3 非纯语义）是否作为 API/UI 固定文案来源。
