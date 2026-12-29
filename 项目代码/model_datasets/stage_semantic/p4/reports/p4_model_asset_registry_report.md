# P4-1 · 模型资产统一登记报告（p4_model_asset_registry_report）

- 阶段：P4-1 模型资产登记与离线推理适配器验证
- 完成日期：2026-12-29（UTC+8）
- 执行环境：宿主机 Python 3.11.3 / torch 2.11.0+cu126（全程仅 CPU）；`C:\Users\高静雯\AppData\Local\Programs\Python\Python311\python.exe`
- 性质：**只读登记 + 冒烟验证**。未修改任何历史资产、未训练、未写库、未改 API/前端/Docker、未安装依赖。

---

## 1. 登记范围与命名决策

- **登记 19 条模型/资产条目**（任务书要求至少 10 条；按 P4-0 `p4_model_registry_design.md` §5 全量登记，不按模型家族合并）。
- **model_id 命名**：沿用 P4-0 已确立的 `<业务域>.<模型简称>`（`book_quality` / `rating` / `rec` / `semantic`）。任务书建议的 `rec.semantic_v1`、`pred.bias_v1`、`pred.ncf_v1`、`pred.book_quality_v1` 作为 `aliases` 记录在注册表（`alias_map`），不覆盖 P4-0 命名。
- **版本**：`v<major>.<minor>.<patch>-<stage>`；manifest 路径 `p4/registry/manifests/<model_id>/<version>.json`（model_id 内 `.` 替换为 `__` 作为目录名）。
- **哈希来源**：审计前全量快照 `p4/results/p4_1_snapshot_before.json`（932 文件，含 SHA256），登记脚本从快照索引取哈希，逐文件与实际存在性核对（19 条模型的全部登记文件均存在，缺失产物以 `blocking_reasons`/`feature_version=MISSING` 显式记录）。

## 2. 注册表状态总览（P4-1 更新后）

| model_id | 名称 | version | artifact_status | model_status | offline_usable | online_usable |
|---|---|---|---|---|---|---|
| rec.popularity | Popularity 热度基线 | v1.0.0-legacy | complete | **validated** | **True**（生成能力冒烟通过） | False |
| rec.lightgcn | LightGCN（阶段五） | v1.0.0-stage5 | complete | **validated** | **True**（加载+推理冒烟 8/8） | False |
| rec.bpr_mf | BPR-MF 基线 | v1.0.0-stage5 | complete | registered | False（无适配器，基线不进首批） | False |
| rec.itemknn | ItemKNN K=80 基线 | v1.0.0-stage5 | complete | registered | False（同上） | False |
| rec.mcclk_e1 | MCCLK E1（BCE） | v2.1.0-stage6-e1 | complete | registered | False（无适配器、CPU 前向未验证） | False |
| rec.mcclk_e2 | MCCLK E2（BPR） | v2.1.0-stage6-e2 | complete | registered | False（同上；E2 达 80 epoch 上限） | False |
| rec.mcclk_e4 | MCCLK E4（去对比） | v2.1.0-stage6-e4 | complete | registered | False（同上） | False |
| rec.mcclk_e5 | MCCLK E5（去 KG，阶段六最佳） | v2.1.0-stage6-e5 | complete | registered | False（同上） | False |
| rec.semantic_p2_top20 | P2 语义 Top-20（静态数据产品） | v1.0.0-p2 | complete | **validated** | **True**（静态 30/30 全等；动态 29/30 顺序全等） | False |
| semantic.encoder_minilm | MiniLM 编码器（依赖登记） | v1.0.0-p1 | complete | registered | True（离线编码已完成；不用于在线编码） | False |
| book_quality.ridge_b | Ridge 方案 B | v1.0.0-stage2 | incomplete | experimental | False（scaler/目标编码缺失） | False |
| book_quality.mlp_b | MLP 方案 B | v1.0.0-stage2 | incomplete | experimental | False | False |
| book_quality.ridge_e1_strict | E1 Ridge | v1.0.0-stage3 | incomplete | experimental | False | False |
| book_quality.mlp_e1_strict | E1 MLP | v1.0.0-stage3 | incomplete | experimental | False | False |
| book_quality.ridge_e2_tfidf | E2 Ridge+TF-IDF（阶段三最佳） | v1.0.0-stage3 | incomplete | **unavailable** | False（**权重未保存**） | False |
| book_quality.mlp_e2m_tfidf_svd | E2m MLP TF-IDF+SVD | v1.0.0-stage3 | incomplete | experimental | False（SVD/scaler 缺失） | False |
| rating.bias | Bias Model（阶段四最佳） | v1.0.0-stage4 | incomplete | **unavailable** | False（**bias 数组未保存**） | False |
| rating.ncf_neumf | NCF NeuMF | v1.0.0-stage4 | complete | registered | False（无适配器；劣于 Bias） | False |
| strategy.e3_hybrid | E3 混合策略（非模型） | v1.0.0-p3 | complete | experimental | False（策略配置，不伪装成模型） | False |

状态变更事件（`p4_1_status_events`，3 条）：`rec.popularity`、`rec.lightgcn`、`rec.semantic_p2_top20` 由 `registered` → `validated`，证据为 P4-1 冒烟验证。**manifest 保持登记时状态不动，状态只更新注册表**（与 P4-0 事件化设计一致）。

## 3. 每模型关键登记事实（抽要）

- **rec.lightgcn**：`lightgcn_final.pt`（36,510,057 B，SHA256 `787b35f2…`）；state_dict 仅 `E0`，形状 (142,611, 64)；配置 emb64_L2_lr1e-3_reg1e-3（dim=64，layer_num=2，final retrain best_epoch 68）；映射 `user_id_map.json`（68,160）/`book_id_map.json`（149,734）；图局部索引规则 = train_positive 升序重编号（P4-1 复现：47,020 × 95,591、边 213,559，与阶段五一致）。
- **rec.mcclk_e1/e2/e4/e5**：四组 `best_checkpoint.pt`（48.2–49.6 MB）SHA256 与 `final_test_v2_1/checkpoint_manifest.json` **全部一致**；checkpoint 内含 `config / model_state_dict / knn_state / val_metrics / epoch_plan_sha256` 等；4 组均可在 CPU torch2.11 `weights_only=True` 只读加载。
- **rec.semantic_p2_top20**：Top-20 CSV（706,120 行，SHA `fd023a5d…`）+ `user_semantic_embeddings.npy`（35,306×384）+ 两份映射；依赖 `semantic.encoder_minilm`（10 文件 91,578,299 B，commit `1110a243…`）。
- **rec.popularity**：无 checkpoint（`artifact_type=baseline`）；生成逻辑 `export_recommendations.py`；P4-1 用训练正向交互（213,559 行）冒烟生成 Top-20/300 池，确定性、秒级。
- **rating.bias**：`baseline_parameters.json` 仅含 `global_mean=7.63093667726698`、`bias_lambda=5.0`；user/item 偏置数组缺失 → `unavailable`。
- **book_quality.\***：5 个权重文件存在（ridge/MLP）；`StandardScaler`/OOF 目标编码/SVD 全部未保存；E2 Ridge 权重未保存 → 不得作为可服务模型。
- **rating.ncf_neumf**：`ncf_best.pt`（27,969,221 B，SHA `3af4e7ae…`）CPU 加载成功；state_dict = `eu/ei/mlp/out`；映射不在 checkpoint 内（已单独登记哈希）。

## 4. 交付文件

- `p4/registry/model_registry.json`（19 条完整登记）
- `p4/registry/model_asset_manifest.json`（索引）
- `p4/registry/manifests/<model_id>/<version>.json`（19 份不可变 manifest）
- `p4/registry/checks/p4_1_asset_existence_check.json`
- `p4/results/p4_1_snapshot_before.json`（审计前快照，932 文件）

## 5. 声明

- 未重训、未重算推荐、未复制/移动 checkpoint、未写库、未改 API/Vue/Docker/依赖；
- 任务书建议 ID 已以别名形式保留，未丢弃任何登记要求字段（29 个必填字段全部落库于 `model_registry.json`）；
- 状态取保守值：证据不足一律 `registered`/`experimental`，冒烟通过才升 `validated`。
