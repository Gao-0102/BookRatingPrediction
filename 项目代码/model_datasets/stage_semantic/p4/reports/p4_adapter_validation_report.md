# P4-1 · 适配器验证报告（p4_adapter_validation_report）

- 阶段：P4-1 阶段二～阶段八（接口设计、语义适配器优先验证、LightGCN/MCCLK/Popularity/评分预测核查、统一验证）
- 完成日期：2026-12-29（UTC+8）
- 执行环境：宿主机 Python 3.11.3 / torch 2.11.0+cu126（全程仅 CPU，未使用 GPU）

---

## 1. 统一接口（阶段二）

`p4/adapters/base_adapter.py` 定义 `RecommendationAdapter` 统一契约：

- **输入** `RecommendRequest`：`user_id` + `user_id_type`（仅 `bx_user_id`；`platform_user_id` 体系未建立，请求一律拒绝）、`top_k ∈ [1,100]`、`exclude_book_ids`、`recommendation_context`；
- **输出** `RecommendationResult`：`model_id / model_version / user_id(_type) / book_id(bx_book_id) / score / rank / candidate_source / recommendation_reason / is_fallback / fallback_reason`；
- **ID 空间**：局部索引（`user_index / semantic_profile_index / embedding_index / model_book_index`）禁止作为对外 ID；BX 用户与（未来）平台用户严格隔离；
- **score 不可跨模型比较**：每个适配器必须声明 `score_semantics`（LightGCN 内积、语义余弦 [0,1]、Popularity 计数、Bias/NCF 评分值），本阶段不实现跨模型分数融合，禁止混合排序；
- **fail-closed**：异常返回明确状态（`UNKNOWN_USER / NO_SEMANTIC_PROFILE / INVALID_INPUT / MODEL_UNAVAILABLE / INTERNAL_ERROR`），不静默回退、不伪造结果；
- **统一输出校验**：rank 连续、book 唯一、score 有限。

## 2. SemanticAdapter（阶段三，本阶段重点）

### 2.1 StaticSemanticAdapter（模式 A）——通过

只读读取 P2 Top-20 CSV（706,120 行），按 `bx_user_id` 查询，保留 P2 原始排序。

| 验证项 | 结果 |
|---|---|
| 抽样 30 个画像用户（seed=42）Top-20 与 P2 CSV 逐行全等（rank/顺序/book/score） | **30/30 通过** |
| 排除指定图书 | 返回剩余项、顺序保持；`short_of_top_k` 如实标注，**不凑数回补** |
| top_k 边界 | k=1→1 条；k=100→仅 20 条（不足不补）；k=0/101 → `INVALID_INPUT` |
| 不存在用户 | `UNKNOWN_USER` |
| 无画像 / 无训练正样本用户 | `NO_SEMANTIC_PROFILE` |
| 运行 | 载入 + 30 用户查询共 20.1 s，峰值 RSS 312 MB |

### 2.2 DynamicSemanticAdapter（模式 B）——通过（附浮点近同分归因）

P1 图书向量（36,044×384）+ P2 用户画像（35,306×384）现场余弦 Top-K，协议与 P2 一致（候选=全部语义图书、排除训练集全部已交互（任意评分，经 stage4 映射换回 bx 空间）、同分 bx_book_id 升序）。

| 验证项 | 结果 |
|---|---|
| 资产形状/映射 | book_emb (36,044,384)、user_emb (35,306,384)；语义训练交互对 = **224,183**（与 P2 一致） |
| 用户向量有限性与 L2 范数 | 通过（norm≈1，无 NaN/Inf） |
| **画像向量重建核对**（仅训练正交互，非测试数据） | 5/5 用户 `cos(saved, rebuilt) > 0.99999`，证明 `semantic_profile_index ↔ bx_user_id ↔ 画像向量` 映射一致 |
| Top-20 集合 vs P2 | **30/30 完全一致** |
| Top-20 顺序 vs P2 | **29/30 完全一致**；1 用户（202729）rank6/7 互换 |
| 分数单调/同分规则/有限/范围 | 通过 |
| 推荐图书均有语义向量 | 通过 |
| 排除行为 | 候选充足，正常补足 20 条 |

**差异归因（任务书 §5.2 要求，不判定 P2 有错）**：用户 202729 的 rank6/7 两书（24316 / 22284）在 P2 中的分差仅 **5.96e-8**，低于 float32 在 0.568 量级的 ULP（≈1.19e-7）；GPU 与 CPU float32 矩阵乘求和顺序不同导致近同分对微排序翻转。候选集合与排除完全一致，最大分数绝对差 5.96e-7。**结论：浮点重算差异；P2 已保存顺序仍为权威（静态适配器以 P2 为准）**。

### 2.3 语义编码器资产（§5.3）

`stage_semantic/model/all-MiniLM-L6-v2/` 10 文件 91,578,299 B 完整（含 tokenizer、`model.safetensors`，SHA `53aa5117…`）；commit `1110a243…`。本阶段未重新运行编码（P4-0 已验证 31 文件 manifest 全匹配），也未联网下载任何内容。

## 3. LightGCN 离线适配条件验证（阶段四）——通过

`p4/adapters/lightgcn_adapter.py` 只读适配器原型 + `validate_lightgcn_adapter.py` 冒烟（**8/8 通过**）：

1. **checkpoint 跨版本加载**：Py3.13/torch 2.16 保存的 `lightgcn_final.pt` 在 Py3.11/torch 2.11 下 `weights_only=True` **加载成功**（严格校验通过；state_dict 仅 `E0`，(142,611, 64)）——P4-0 遗留的"未验证"问题闭环；
2. **图局部索引复现**：由 `train_positive.csv`（升序重编号规则）重建 warm 47,020 用户 × 95,591 图书、正向边 213,559，与阶段五一致；
3. **传播**：本地复现 `A_hat=A+I、D^(-1/2)A_hat D^(-1/2)`、2 层传播取 E0..E2 均值（未导入历史源码目录，避免向历史 `__pycache__` 写 .pyc）；
4. **推理冒烟**：5 个 warm 用户（seed=42）Top-20 生成；训练已交互（任意评分）全部排除、无命中；rank 连续、book 唯一、score 有限；冷用户返回 `UNKNOWN_USER`+冷用户说明；请求排除生效；
5. **资源实测**：全图传播冒烟总耗时 10.7 s，**峰值 RSS 802 MB**（含 torch 加载与稀疏矩阵）——未来全量导出（47,020 用户）必须分块/分时执行，宿主机可用内存常在 0.4–0.8 GB；
6. 结论：`rec.lightgcn` **具备离线推荐生成条件（offline_ready）**；仅 CPU 即可，无需 GPU；写库属 P4-3。

## 4. MCCLK 各实验核查（阶段五）——逐实验独立结论

| 实验 | checkpoint | SHA vs manifest | CPU 加载 | CPU 前向 | 适配器 | 结论 |
|---|---|---|---|---|---|---|
| E1_MCCLK_BCE | 存在（49,562,992 B） | 一致 | 成功 | 未验证 | 未实现 | registered / blocked-offline |
| E2_MCCLK_BPR | 存在（49,546,608 B） | 一致 | 成功 | 未验证 | 未实现 | registered / blocked-offline（达 80 epoch 上限） |
| E4_MCCLK_BCE_no_contrast | 存在（49,565,168 B） | 一致 | 成功 | 未验证 | 未实现 | registered / blocked-offline |
| E5_MCCLK_BCE_no_KG | 存在（48,199,280 B） | 一致 | 成功 | 未验证 | 未实现 | registered / blocked-offline（阶段六最佳，仍低于 LightGCN/Popularity） |

按任务书"不得为了显示可用而降低标准"：checkpoint 完整且可加载，但多视图模型前向与 kNN/KG 视图装配未验证，**不实现 MCCLKAdapter 前向原型**，全部如实标记 blocked-offline（阻断原因见 `p4_blocked_models.md`）。

## 5. Popularity / Bias / NCF / 书级口碑（阶段六）

- **Popularity**：以训练正向交互（213,559 行，已批准口径）在 P4 独立目录生成热度 Top-20/300 池（确定性、同计数 bx_book_id 升序、秒级）；**只证明新批次生成能力**，与旧链路 `t_recommendation` 口径（全部评分人数≥25 前 300 本）不同，不得混用；未读任何测试集交互；
- **Bias Model**：`baseline_parameters.json` 仅 `global_mean=7.63093667726698`、`bias_lambda=5.0`；user/item 偏置数组缺失 → **不可推理**；未从 MAE/RMSE 反推参数；
- **NCF**：`ncf_best.pt` CPU 加载成功（state_dict=`eu/ei/mlp/out` + 内嵌 config；映射在 stage4 映射文件中）；无适配器；评分预测模型不参与 Top-K；**劣于 Bias**；
- **书级口碑**：阶段二/三 5 个权重文件存在；`StandardScaler`/OOF 目标编码/SVD 变换**全部未保存**；E2 Ridge 权重未保存（仅预测 CSV）→ 全部 **blocked**。

## 6. 统一验证（阶段八）

汇总文件 `p4/results/p4_adapter_smoke_results.json`。统一检查项：输入字段合法性、ID 空间正确性、输出字段完整性、Top-K 数量、rank 连续性、book 唯一性、score 有限性、来源准确性、排除列表生效、未知用户处理、空结果处理、错误状态处理、运行耗时、内存使用——全部按适配器逐项执行并记录（非"返回了若干条就算通过"）。

| 适配器 | 结果 | 运行 | 峰值 RSS |
|---|---|---|---|
| StaticSemanticAdapter | 通过（13/14 项检查 + 1 项浮点归因分析） | 20.1 s | 312 MB |
| DynamicSemanticAdapter | 通过（集合一致；29/30 顺序；1 例浮点近同分已归因） | 同上 | 312 MB |
| LightGCNAdapter | 通过（8/8） | 10.7 s | 802 MB |
| Popularity 生成冒烟 | 通过 | 秒级 | 低 |
| MCCLK ×4 | 仅登记+加载核查（blocked-offline） | 加载 <10 s/个 | — |
| NCF | 加载核查通过；无适配器 | <5 s | — |
| Bias / book_quality.* | blocked（资产缺失） | — | — |

**每用户查询性能**：静态适配器 O(1) 区间切片（<1ms/用户）；动态适配器 36,044×384 float32 矩阵乘（<0.1s/用户）；LightGCN 每用户 95,591 维内积（<0.05s/用户，传播已缓存）。

## 7. 结论

- 语义适配器（静态+动态）验证**通过**，StaticSemanticAdapter 与 P2 逐行全等，可作为 P4-3 静态导入与查询的工程基础；
- LightGCN **具备离线推理条件**（跨版本兼容闭环、冒烟 8/8），P4-3 可实现导出（注意 802 MB 峰值与串行纪律）；
- MCCLK/BPR/ItemKNN/NCF 为 registered+blocked（如实标注阻断原因），不进入首批；
- Bias 与 book_quality.\* 因历史资产缺失 **不可用**（如需可服务模型须另立训练任务并重新验收，本阶段未重训）；
- API 容器不适合承载任何模型推理（无 torch/numpy/pandas/transformers、512 MiB）；后续需独立离线 worker。
