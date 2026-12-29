# P3 语义推荐评估实施前审查报告

> 审查日期：2026-12-28  
> 审查对象：`stage_semantic/p3_evaluation_plan.md`、`p3_metric_definitions.md`、`p3_data_protocol_audit.md`、`p3_implementation_checklist.md` 及实际 P1/P2、阶段四/五文件与代码。  
> 审查性质：**只读审查与执行准备检查**。本轮未编写 P3 评估脚本、未生成任何 P3 结果文件、未重训/重编码/重生成 P1/P2、未修改任何既有文件。  
> 结论摘要：**总体设计合理，数据与映射核对通过；阶段五 Popularity / LightGCN 可在当前环境精确复现（实测最大差 0.0）。发现 7 项需在编码前修订的问题，其中 5 项影响评估口径、结果解释或运行安全，必须修改；修订并完成人工确认后可进入 P3-0，P3-1/P3-2 需分别满足本文第 11 节的前置条件。**

---

## 1. 审查范围与方法

1. 读取 P1/P2 已验收产物、清单、补充审计报告与四份 P3 设计文档。
2. 读取阶段四映射/划分/训练交互，阶段五训练正样本、固定候选 pkl、LightGCN 代码/checkpoint、Popularity 实现与指标代码。
3. 只读校验文件哈希、字段、行数、集合关系、用户子集人数、候选集结构与 ID 映射。
4. 对阶段五基线做**只读内存复现**（不写文件、不产出 P3 指标文件），用于验证 checkpoint、构图与指标接口是否可用。
5. 对 E1/E2/E3 的候选、排序、回退、clip、短列表与指标元数据做静态审查和边界推算。
6. 检查当前 Python/PyTorch/CUDA/内存/显存与阶段五代码兼容性。

本轮未运行正式 P3 评估；下文所有“实测”均指只读核对或只读复现，不构成 P3 验收结果。

---

## 2. 真实文件结构与哈希核对

### 2.1 P3 设计文档

| 文件（`stage_semantic/` 下） | 存在 | 大小（bytes） | SHA256 |
|---|---|---:|---|
| `p3_evaluation_plan.md` | 是 | 36,498 | `aaaa72a4c0740ee3b43f1f686e779649952514c0277a8b483d859fd3b263d367` |
| `p3_metric_definitions.md` | 是 | 16,088 | `c6ca2f951b051ca7e23948cec05b3944756ecf5e0fc110936ebba70374d2210c` |
| `p3_data_protocol_audit.md` | 是 | 22,049 | `1d1f868ddcaa4d559e1554b64bf10fba1446edf236dd743761dcbfe292c39676` |
| `p3_implementation_checklist.md` | 是 | 25,280 | `d33ece98bbffc14429161e05d2a01376d1d6f900ccd591e5eafe1e7313a8b26c` |

### 2.2 P1 / P2 关键产物

下表路径均相对 `项目代码/model_datasets/`；全部存在，字段与结构已实际读取。

| 文件 | 实际路径 | 存在 | 关键字段/结构 | SHA256 |
|---|---|---|---|---|
| P1 图书向量 | `stage_semantic/embeddings/book_embeddings.npy` | 是 | 36,044 × 384，float32，L2 归一化 | `bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62` |
| P1 图书映射 | `stage_semantic/mappings/book_embedding_mapping.csv` | 是 | 36,044 行；`embedding_index,bx_book_id,...`；`embedding_index` 0..36,043，`bx_book_id` 唯一、数值升序 | `fbd65eb427b30c439956195fe2ca917d253fae5d5883365045ab561ccb47ee3c` |
| P2 用户向量 | `stage_semantic/embeddings/user_semantic_embeddings.npy` | 是 | 35,306 × 384，float32，L2 归一化 | `48e9d3b74262fa1104397826c4952613fc19df11e2f9654eb13d0abfab0e0d2a` |
| P2 用户映射 | `stage_semantic/mappings/user_semantic_mapping.csv` | 是 | 68,160 行；`user_index,bx_user_id,semantic_profile_index,status,num_train_positive,num_semantic_positive_books,semantic_positive_ratio`；仅 `has_semantic_profile` 有索引 0..35,305 | `068eabea89a28a62ebd2f6a80d500ac01ec1251f0fb51f047b3a8e945aefbb3a` |
| P2 Top-20 | `stage_semantic/predictions/semantic_recommendations_top20.csv` | 是 | 706,120 行；`user_index,bx_user_id,rank,bx_book_id,embedding_index,cosine_similarity,in_stage4_book_universe`；35,306 用户 × 20 | `fd023a5dfab1f4d6f5e6b9521573b32eed70d06eb4f703ce73904d12d25b01bc` |
| 候选覆盖明细 | `stage_semantic/results/semantic_eval_candidate_coverage.csv` | 是 | 10,397 行；`split,user_index,bx_user_id,is_warm,has_semantic_profile,num_semantic_candidates,target_has_semantic_vector,...` | `73c5fb5884d197d2989c36b3b40a2f2d9207a4243a188eff4b9833ff28903761` |
| 候选覆盖汇总 | `stage_semantic/results/semantic_candidate_coverage.json` | 是 | 验证/测试语义槽位、目标语义、m<20 汇总 | `5112d1ac300312c8998533a698721fac1359d91e8a6e54eb889bddce790e61ae` |
| P2 元数据 | `stage_semantic/results/p2_metadata.json` | 是 | P2 配置、输入、输出、运行环境 | `5834b7fc389ee1de09ad23dd56d4ed35b5b86537d26bc8d11efa09d0e42d298b` |
| P2 清单 | `stage_semantic/results/p2_manifest.json` | 是 | 23 个文件，size + SHA256 | `3eb189c58c283de48c72f7e636106787e925b0b8615282950bcee29aaa9b5433` |
| P1 清单 | `stage_semantic/results/file_manifest.json` | 是 | 31 个文件，size + SHA256 | `88f0c7345e41f040eaeffe4cbb2b4056f73012a4f13ac0139e33db1087fad8e7` |
| P2 补充审计 JSON | `stage_semantic/results/p2_supplementary_audit.json` | 是 | 54/54 检查、数值/分组/隔离/边界 | `f22d5be70b5ff12410b95d576c99eab24bdba5376c6d5ae5173f18658a45abf7` |
| P2 补充审计 MD | `stage_semantic/results/p2_supplementary_audit.md` | 是 | 同上可读报告 | `3d67edf72c427b2041e4182c060d438d8ae6f5712554d6d56e56c332cbabd2e4` |

### 2.3 阶段四 / 阶段五输入与基线

| 文件 | 实际路径 | 存在 | 关键字段/结构 | SHA256 |
|---|---|---|---|---|
| 图书映射 | `stage4_ncf/mappings/book_id_map.json` | 是 | 149,734 条；`bx_book_id(str) -> {model_book_index, isbn, work_key}`；`model_book_index` 0..149,733 连续 | `47fa254a3eb51a371d53c1faf09c619235ec6891a183af767cf7044f7e7bfc07` |
| 用户映射 | `stage4_ncf/mappings/user_id_map.json` | 是 | 68,160 条；`bx_user_id(str) -> user_index` 0..68,159 | `188d6620c4578d7800c1489fe747a0b869d3cd84a07fc614a2a855c69524abc8` |
| 训练全交互 | `stage4_ncf/data/interactions_train.csv` | 是 | 365,398 行；`user_index,book_index,rating` | `9060572bdd3a425d0f87069b7050b03ad492687e50692da8ef1bc422f12bd00d` |
| 验证交互 | `stage4_ncf/data/validation.csv` | 是 | 9,338 行；含 `bx_user_id,bx_book_id,rating,user_index,book_index` | `13a0c1849cdfdb308f588b3629faa844a753dedf7abc608a6cf22c9650376a49` |
| 测试交互 | `stage4_ncf/data/test.csv` | 是 | 9,338 行；同上 | `1aefd2a4d01277a3f873daaf4706cc7b269000f3e578e6cde200db7aa6ac509e` |
| 训练正样本 | `stage5_lightgcn/data/train_positive.csv` | 是 | 213,559 行；`user_index,book_index,rating`；rating≥8 | `eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176` |
| 验证正样本 | `stage5_lightgcn/data/validation_positive.csv` | 是 | 5,197 行 | `f5e5015c266a0282aba9cf3bebfa8372c21195448b97cd8ed9c3afd7bc8f982a` |
| 测试正样本 | `stage5_lightgcn/data/test_positive.csv` | 是 | 5,200 行 | `84b5d3bf408f2d2a55501693350d0bfad7fe26303bc352232fe6545bd53802af` |
| 验证固定候选 | `stage5_lightgcn/data/eval_candidates_validation.pkl` | 是 | dict：5,197 用户；value=(pos[1], neg[99])，int64；每用户 100 个互不重复、全部在阶段四图书集合 | `10924cae9124e6cdbe671247dd8de7776d53928ced84b2eee58f990f128e3018` |
| 测试固定候选 | `stage5_lightgcn/data/eval_candidates_test.pkl` | 是 | 同上；5,200 用户 | `7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c` |
| LightGCN checkpoint | `stage5_lightgcn/checkpoints/lightgcn_final.pt` | 是 | `torch.load(weights_only=True)` 得 OrderedDict，`E0` 形状 (142,611, 64) float32；142,611 = 47,020 用户 + 95,591 图书 | `787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea` |
| 阶段五指标摘要 | `stage5_lightgcn/reports/metrics_summary.json` | 是 | 四模型验证/测试 Recall/HR/NDCG/MRR；LightGCN 选中 `emb64_L2_lr1e-3_reg1e-3` | `4efcad8b15dca952a10b4ded2d45307c4dee2fae8f3d6ea265a7b22936b9cb66` |
| Popularity Top-20 | `stage5_lightgcn/predictions/test_top20_popularity.csv` | 是 | 测试 warm 用户 Top-20 | `a7cce7952df4e7b12302857e96b0f720b43e0b69beb0e5b51aad122327284119` |
| LightGCN Top-20 | `stage5_lightgcn/predictions/test_top20_lightgcn.csv` | 是 | 测试 warm 用户 Top-20 | `bafba95024bbd0743ec979efd8af39a7a6e130493b79b71a096e38735b06e8e0` |

### 2.4 文件一致性结果

- P1 清单 31 个文件、P2 清单 23 个文件逐一复核：**size 与 SHA256 全部一致，无变化**。
- 上述 26 个关键输入文件哈希与 `p3_data_protocol_audit.md` 一致。
- `stage_semantic/p3/` 目录当前**不存在**，无既有 P3 输出冲突。
- P1/P2 文件未被本轮审查修改。

---

## 3. 数据与 ID 映射核对

### 3.1 ID 命名空间

| 命名空间 | 规模 | 映射 | 审查结论 |
|---|---:|---|---|
| `bx_user_id` ↔ `user_index` | 68,160 | `user_id_map.json` | 双射；`user_semantic_mapping.csv` 的 `bx_user_id` 与阶段四一致；平台 `platform_user_id` 未参与，未混用 |
| `bx_book_id` ↔ `model_book_index` | 149,734 | `book_id_map.json` | 双射；`model_book_index` 0..149,733 连续；`book_index` 顺序**不等于** `bx_book_id` 数值顺序 |
| `bx_book_id` ↔ `embedding_index` | 36,044 | `book_embedding_mapping.csv` | 双射；`embedding_index` 0..36,043 连续；按 `bx_book_id` 数值升序排列 |
| 语义用户画像索引 | 35,306 | `user_semantic_mapping.csv` | 仅 `has_semantic_profile` 行有 0..35,305 连续索引 |

关键事实（已实测）：

- `book_index` 0..9 对应 `bx_book_id` = `[0, 1, 10, 100001, 100005, 100006, 100008, 10001, 100012, 100018]`；按 `bx_book_id` 数值排序的前 10 个是 `[0, 1, 2, 3, 5, 7, 9, 10, 11, 14]`。两者不同，因此阶段五 `book_index` 升序同分规则与语义 `bx_book_id` 升序规则**不等价**，这一点在设计文档中已被正确识别。
- P1 图书映射 36,044 本中，33,535 本在阶段四有评分图书集合内，2,509 本在其外；阶段四 149,734 本中 116,199 本无 P1 向量（固定候选并集 C 中为 116,082 本）。
- P2 Top-20 706,120 行中 `bx_book_id ↔ embedding_index` 逐行核对 **0 处不一致**；`in_stage4_book_universe` 标记与实际集合一致。
- 每用户语义候选数 `m` 与 `semantic_eval_candidate_coverage.csv` 逐用户核对 **0 处不一致**（验证 5,197、测试 5,200 用户）。
- 目标正样本 `target_has_semantic_vector` 与通过 `book_index → bx_book_id → P1` 实际判断逐用户核对 **0 处不一致**（验证目标有语义 3,513、测试 3,517）。

### 3.2 训练/验证/测试隔离

- `train_positive.csv` 213,559 行，与 `interactions_train.csv` 中 `rating ≥ 8` 的记录集合**完全相等**（双向差集 0，无重复对，最小评分 8）。
- 验证/测试各 9,338 行；`train ∩ validation = 0`、`train ∩ test = 0`、`validation ∩ test = 0`。
- P2 画像仅使用 `train_positive.csv`；P2 补充审计的 300 人抽样重算最大差 0.0；本轮静态检查未发现画像/推荐脚本引用验证或测试文件。
- 阶段五固定候选 pkl 每用户 1 正 + 99 负，共 100 个，无重复，全部属于阶段四 149,734 本；负样本采样排除训练全交互 + 当前目标正样本；候选 pkl 未被 P2/P3 修改。

### 3.3 用户子集与分组人数（独立复核）

| 口径 | 验证集 | 测试集 | 与设计文档 |
|---|---:|---:|---|
| 候选集总用户 | 5,197 | 5,200 | 一致 |
| warm | 5,142 | 5,138 | 一致 |
| cold | 55 | 62 | 一致 |
| S2 有语义画像 warm | 4,932 | 4,924 | 一致 |
| S3 目标正样本有语义 warm | 3,475 | 3,471 | 一致 |
| S4 有画像且目标有语义（可评估） | 3,414 | 3,392 | 一致 |
| S1 中无画像 | 210 | 214 | 一致 |
| S1 中有画像但目标无语义 | 1,518 | 1,532 | 一致 |
| S5 S4 中 m<20 | 591 | 662 | 一致 |
| S4 中 m≥20 | 2,823 | 2,730 | 一致 |
| S4 的 m：min/median/mean/max | 11 / 23 / 23.292 / 40 | 10 / 23 / 23.107 / 39 | 一致 |
| S2 的 m：min/median/mean/max | 9 / 23 / 22.899 / 40 | 9 / 23 / 22.818 / 39 | 一致 |

- 测试 3,392 + 1,532 + 214 + 62 = 5,200；验证 3,414 + 1,518 + 210 + 55 = 5,197。
- 画像规模分组（1 / 2–5 / 6–20 / 21–50 / 51+）：验证 S2 432/1,993/1,782/488/237，S4 229/1,382/1,270/359/174；测试 S2 439/1,967/1,796/502/220，S4 213/1,368/1,288/365/158。全部与文档一致。

---

## 4. E1 固定 100 候选审查

### 4.1 候选结构

- 固定候选 pkl 实际为 `{user_index: (pos_array(1,), neg_array(99,))}`，int64；验证 5,197 用户、测试 5,200 用户；每用户 100 个互不重复；全部候选在阶段四 149,734 图书集合内。
- 负样本排除用户训练集全部评分交互与当前目标正样本；阶段五候选集未被修改。
- 每用户语义候选数 `m` 实测与覆盖表一致；S4 的 m 最小 10/11、最大 39/40，无 m<10。

### 4.2 E1-A 逻辑审查

**正确的部分：**

- E1-A 只在固定 100 候选中的语义候选子集（m 本）内排序，未把无语义候选赋 0 分，未删除候选后声称覆盖完整候选空间。
- 可评估条件“有语义画像且目标正样本在语义子集中”与 `target_has_semantic_vector` 一致；无画像、目标无语义用户保留状态与计数。
- 语义排序规则 `clip(-1,1)` 后按分数降序、`bx_book_id` 升序；与 P2 的 `bx_book_id` 数值升序口径一致。
- S1–S5 人数、排除构成、m 分布均与实测一致。

**必须注意的机械性质（当前文档未充分显式披露）：**

1. **S5（m<20）的 Recall@20 / HitRate@20 / Precision@20 是构造必然值，不是模型能力。** 目标正样本在语义子集中且列表长度 m<20，因此目标必在 Top-20 内：`Recall@20 = HitRate@20 = 1.0`，`Precision@20 = 1/20 = 0.05`（测试 662/662、验证 591/591）。只有 `NDCG@10/20`、`MRR@10/20`、`Recall@10`、`HitRate@10`、`Precision@10` 等随名次变化的指标有区分度。
2. **E1-A 的 S4 整体 Recall@20 至少有 662/3,392 = 19.52%（测试）、591/3,414 = 17.31%（验证）来自上述必然命中。** 直接拿 S4 整体 Recall@20 与基线比较会被这部分“保底命中”稀释；`S4 中 m≥20`（测试 2,730、验证 2,823）才是非退化的主要比较子集。
3. **在 E1-A 同一语义候选子集上重评基线时，m<20 用户对基线同样保证 Top-20 命中**（因为基线也在同一 m 本候选上排序，目标仍在列表内）。因此 E1-A S4 整体的 Recall@20/HR@20/Precision@20 差异主要来自 m≥20 用户；S5 应单独看 NDCG/名次，不应把 R@20 差异当作语义排序优势。
4. **冷图书占比需披露：** S4 语义候选槽位中，验证 12,017/79,519（15.11%）、测试 11,669/78,380（14.89%）属于阶段五训练图外图书；目标正样本为冷图书的 S4 用户验证 187、测试 173。Popularity 与 LightGCN 对这些候选给 0 分，语义模型有向量；这是内容模型的合法优势，但比较时必须披露候选冷热构成，不能把全部差异归因于排序能力。

**结论：** E1-A 的计算逻辑正确；但**主比较口径应明确为 S4∩{m≥20}**，S5 单独报告并标注机械必然值；S4 整体表保留但必须附上述说明与保底比例。当前清单第 3.4 节只写了“S5 单独给出”，不足以防止误读，需修订。

### 4.3 E1-B 逻辑审查

- E1-B 对 S2 构造“语义块 + 未评分尾部”：语义块 m 本按 clip 后余弦降序、`bx_book_id` 升序；尾部 100−m 本不赋分、按 `bx_book_id` 升序。协议标签 `semantic_plus_unscored_tail` / `is_pure_semantic=false` 正确。
- 目标无语义用户的目标位于尾部；其命中只可能来自尾部位置，不能解释为语义能力。
- **机械边界：**
  - 目标有语义且 m<20（测试 662、验证 591）：目标在语义块内且 m<20，**Top-20 必命中**；
  - 目标有语义且 m≥20（测试 2,730、验证 2,823）：目标在语义块内，但名次可能 >20，才有区分度；
  - 目标无语义且 m≥20（测试 1,131、验证 1,120）：尾部从第 m+1≥21 位开始，**Top-20 必不命中**；
  - 目标无语义且 m<20（测试 401、验证 398）：尾部从 m+1 位开始，可能进入 Top-20，但属于尾部协议。
- 因此 E1-B 的 S2 整体 Recall@20 上限仅为测试 3,793/4,924 = **77.03%**、验证 3,812/4,932 = **77.29%**；其中 22.97%/22.71% 用户（目标无语义且 m≥20）在协议下必不命中。S2 整体数字不能作为“纯语义模型”指标，也不能与 E2 或 E1-A 的 S4 指标混比。
- **结论：** E1-B 的协议标签正确，但**必须把 S4（目标有语义）作为语义能力主表，并把 S4∩{m≥20} 作为非退化比较；目标无语义用户单列为“尾部协议诊断”**，不得进入纯语义结论。当前清单只写“细分报告目标有/无语义、m<20/≥20”，需升级为强制分层与禁止性说明。

---

## 5. E2 全语义目录审查

### 5.1 可用性

- P2 Top-20 为 35,306 用户 × 20 = 706,120 行；每用户 20 条、rank 连续、无重复；分数无 NaN/Inf、无 <-1；925 条 >1（714 用户、189 用户 ≥2 条、单用户最多 3 条）。
- 全部 706,120 行的 `bx_book_id ↔ embedding_index` 一致；`in_stage4_book_universe` 标记正确（677,008 行在阶段四集合内，29,112 行在 2,509 本集合外）。
- 可评估用户 3,392/3,414 均有 P2 Top-20；目标正样本在 36,044 语义目录内；P2 已排除训练全评分交互的语义图书（224,183 条）；P2 未使用验证/测试标签。
- 每用户可用语义候选数 min 31,895 / median 36,042 / max 36,043，全部 ≥20；无短列表。

### 5.2 clip 与“重排已保存 Top-20”的关键问题

P2 已验收 Top-20 是**模型实际输出的推荐列表**。当前 `p3_evaluation_plan.md` §3.2/§5.1 与 `p3_implementation_checklist.md` §3.5/§8 默认在评估时对分数 `clip(-1,1)` 后，若出现并列 1.0，则按 `bx_book_id` 升序对已保存的 20 条**内部重排**。这一做法需要纠正：

- 实测 clip 后并列涉及 204 名用户（最多 4 条并列 1.0）；其中因原始 float32 分数顺序与 `bx_book_id` 顺序冲突而**实际改变顺序**的只有 **3 名用户**（`user_index` 7057、39522、42738），共 6 个名次位置。
- 这 3 名用户**均不在验证/测试候选集中**；验证/测试评估用户中分别有 12/10 名用户存在 >1 分数（18/16 行），但 clip 后重排顺序变化为 **0 名**。因此，**E2 的 3,392/3,414 指标在“保留 P2 原顺序”与“clip 后 bx 重排”两种方案下完全相同**。
- 但概念上，clip 是评估分数处理，不应改写已验收的 P2 推荐顺序；对非评估用户改写顺序也没有评估意义。若未来 P2 重新生成或阈值变化，内部重排可能改变成员集合（例如某用户有 20 条并列 1.0 时，尾部同分书可能进入），风险更大。本轮实测无用户 20 条全为 1.0，故当前成员集合不变，但这只是数据巧合。
- **建议：E2 主口径固定为“保留 P2 已保存顺序”**；`clip` 仅用于分数范围校验与敏感性统计；输出 `clip_tie_reorder_applied=false`，并单独记录 `clip_tie_reorder_global_users=3`、`eval_users_affected=0`、`rank_positions_changed=6`。如确需展示 tie-break 敏感性，只在内存中计算，不写回 P2 CSV、不作为主结果。
- 这样也避免 E1/E3（实时打分、clip 后 tie-break）与 E2（已保存 P2 顺序）之间出现“是否重排”的不一致；由于评估用户受影响为 0，主指标仍可比。

### 5.3 E2 指标与描述性统计

- E2 主指标只对 `evaluable` 3,392/3,414 计算；排除原因计数与审计表一致；全量 35,306 有画像用户的 Top-20 只能作为描述性统计，不能混入评估指标。
- Catalog Coverage 分母 36,044、Diversity 基于 P1 向量、Novelty 使用固定平滑分母 363,293；定义本身可执行。
- **Novelty 数学说明：** 分母 363,293 = 213,559 + 149,734，对阶段四 149,734 本归一化；E2 另有 2,509 本阶段四外图书（`c_b=0`，`p_b=1/363,293`），因此 36,044 目录上的 `p_b` 总和为 1.0069，并非严格概率分布。作为“固定平滑热度权重”的 Novelty 指标可以接受，但文档应改称“平滑热度权重”或注明“总质量不为 1”，避免被质疑公式错误。
- **清单歧义：** `p3_e2_per_user_validation.csv/_test.csv` 未说明是只含 3,392/3,414 可评估用户，还是含 5,197/5,200 全部候选用户；全量 35,306 描述性统计也没有独立输出文件名。建议明确：`p3_e2_per_user_*` 只含可评估用户；另增 `p3_e2_descriptive_all_profiles.json`（或独立 CSV）保存 35,306 用户描述性统计，并在 metadata 中标注口径。

---

## 6. E3 回退策略审查

### 6.1 规则完整性

- Popularity 热度实测来自 `train_positive.csv`：95,591 本有正样本计数，合计 213,559，最大 494；阶段四 149,734 本中 54,143 本计数为 0；未读取验证/测试。同分 `book_index` 升序与阶段五 `Popularity` 实现一致。
- 规则覆盖三类：`m≥20` 语义块在前、剩余 Popularity；`0<m<20` 语义块 m 条 + Popularity 补齐 `20−m`；`m=0`（无画像）整列 Popularity；cold 单独统计。补齐块使用“非语义候选”，不会重复语义块图书。
- 无画像用户 E3 与 Popularity 基线逐用户一致，可作为实现自检；cold 用户同样走 Popularity，单独统计。
- E3 标签 `is_pure_semantic=false`、`fallback_rule` 正确。

### 6.2 必须显式披露的六类分层

E3 的 `m≥20`/`m<20` 与目标是否有语义交叉后，存在**构造必然结果**。实测人数如下：

| E3 分层（warm） | 验证集 | 测试集 | 构造性质 |
|---|---:|---:|---|
| 有画像、目标有语义、m<20 | 591 | 662 | 语义块全部进入 Top-20，Recall@20/HR@20/Precision@20 必然为 1/1/0.05 |
| 有画像、目标有语义、m≥20 | 2,823 | 2,730 | 语义排序真实可评估（目标可能排 >20） |
| 有画像、目标无语义、m<20 | 398 | 401 | Popularity 补齐块可能命中，属回退效果 |
| 有画像、目标无语义、m≥20 | 1,120 | 1,131 | Top-20 全为语义候选，目标必不在 Top-20，排序指标必为 0 |
| 无画像 warm | 210 | 214 | 纯 Popularity 回退 |
| cold | 55 | 62 | 纯 Popularity 回退，单独统计 |

- 因此 E3-warm 整体 Recall@20 的理论上限仅为验证 4,022/5,142 = **78.22%**、测试 4,007/5,138 = **77.99%**；其中 21.78%/22.01% 用户（目标无语义且 m≥20）在“语义优先”规则下必不命中。这个上限不是缺陷，但必须与整体指标一起报告，否则会把 22% 的结构性零命中误读为模型排序失败，或把短列表保底命中误读为语义能力。
- E3-warm 整体表可以保留，但**必须强制附带上述六类分层**；E3-profile 子集也必须按目标语义/m 分层；`E3-语义生效子集` 应以 `S4∩{m≥20}`（2,730/2,823）为主，而不是把 662/591 的保底命中算作语义效果。
- 无画像 214/210 与 cold 62/55 应单独报告；E3 fallback-only 的 Top-20 由 Popularity 产生，**可能包含有 P1 向量的图书**，因此 Diversity 必须按实际 `n_u` 分布计算并报告 `not_computable_users`（仅 `n_u<2` 不可计算），不能预设 n_u=0 或全部可计算。

### 6.3 E3b / E2 探索性对照的未定义边界

- 可选 E3b（36,044 全目录完整策略）和 E2 可选探索性基线（Popularity/LightGCN 在 36,044 目录重评）会涉及 2,509 本阶段四集合外图书：
  - 它们没有 `book_index`，现有 `Popularity.score_fn` 和 `np.lexsort((book_index, -score))` 无法直接处理；
  - LightGCN 可给 0 分，但同分规则无法用 `book_index` 表达；
  - E3b 的“Popularity 补齐/整列 Popularity”同样缺少 `book_index`。
- **结论：** 主 P3（固定 100 的 E1/E3、E2 主指标）不受影响；但若执行 E3b/E2 探索性对照，必须在配置中显式定义 2,509 本的 `score=0` 与统一 tie-break（建议 `bx_book_id` 数值升序），并单独标注 `protocol=full_catalog_exploratory`，不得与固定 100 结果混表。若不想引入这个额外协议，应将 E3b 和 E2 探索性对照**移出 P3 主范围**，等后续单独实验。

---

## 7. 阶段五 Popularity / LightGCN 只读复现可行性

### 7.1 实际入口与接口

- 入口：`stage5_lightgcn/stage5_lightgcn.py`；评估器 `evaluation/evaluator.py::evaluate`；指标 `evaluation/metrics.py::rank_user/aggregate`；图 `graph_builder.py::build_graph/normalized_adjacency`；模型 `models/lightgcn.py::LightGCN`；热度 `models/popularity.py::Popularity`。
- `rank_user`：`np.lexsort((cands, -scores))`，分数降序、`book_index` 升序；二元相关性；Recall/HitRate/NDCG/MRR 与 P3 定义一致；不含 Precision/Coverage/Diversity/Novelty。
- `torch_score_fn`：用户不在图内返回全 0；图书不在图内（`i_loc` 缺失）返回 0 分；与阶段五冷实体回退一致。
- checkpoint：`lightgcn_final.pt` 仅含 `E0`，形状 (142,611, 64)，`torch.load(..., weights_only=True)` 可直接加载；配置 `emb64_L2_lr1e-3_reg1e-3`（dim=64、L=2）与 `metrics_summary.json` 一致。
- 图重建：`train_positive.csv` 213,559 条边，用户 47,020、图书 95,591；`u_loc/i_loc` 与 checkpoint 形状匹配。

### 7.2 只读复现结果

本轮用现有阶段五代码在内存中重建图、加载 checkpoint、调用 `evaluate`，与 `metrics_summary.json` 对比（未写任何文件）：

| 模型 | 划分 | Recall@10 | Recall@20 | NDCG@10 | NDCG@20 | HitRate@10/20 | MRR@10/20 | 最大绝对差 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Popularity | validation | 0.525671 | 0.601517 | 0.363515 | 0.382681 | 与 Recall 相同 | 0.312820 / 0.318078 | **0.0** |
| Popularity | test | 0.524912 | 0.608797 | 0.358614 | 0.379876 | 与 Recall 相同 | 0.306293 / 0.312160 | **0.0** |
| LightGCN | validation | 0.516725 | 0.590237 | 0.390981 | 0.409589 | 与 Recall 相同 | 0.351427 / 0.356544 | **0.0** |
| LightGCN | test | 0.517127 | 0.594200 | 0.385772 | 0.405316 | 与 Recall 相同 | 0.344294 / 0.349689 | **0.0** |

- 复现环境：Python 3.11.3、torch 2.11.0+cu126、numpy 2.2.6、scipy 1.15.3（与阶段五记录的 Python 3.13.14 / torch 2.16.0+cpu 不同）；全部 8 项指标（含 MRR@10/20）最大差 **0.0**。
- 构图 + 传播约 1.3 秒，单 split 评估约 0.5 秒；未出现 CUDA/稀疏矩阵错误。torch 2.11 输出一条 sparse invariant 警告，不影响结果。
- **结论：可以直接复现，无需修改阶段五代码；建议通过只读适配层调用，复现容差 ≤1e-5 可保留（实际 0.0），并在报告中记录实际差值。**
- 复现时发现 `resource` 模块在 Windows Python 不可用；P3 记录峰值 RSS 应使用 `psutil.Process().memory_info().rss` 采样，不要使用 `resource.getrusage`。

### 7.3 复现资源实测

- 复现开始时系统可用内存 0.798 GB；构图后 0.611 GB；传播后 0.381 GB；进程 RSS 峰值约 **0.868 GB**。
- 本轮审查开始时系统可用内存仅 **0.500 GB**（总内存 15.75 GB，swap 48 GB 已用 9.7 GB）；基线复现仍成功，但余量很薄。
- 结论：P3-2 技术上可执行，但必须在**独立进程、无其他重任务、可用内存充足**时运行；当前清单的低内存阈值（<0.25 GB 不启动、<0.15 GB 中止）过于宽松，需上调（见修订建议）。

---

## 8. 指标定义审查

### 8.1 与阶段五一致的部分

| 指标 | 阶段五 `rank_user` | P3 定义 | 结论 |
|---|---|---|---|
| Recall@K | `h/P` 宏平均 | 同 | 一致（单正样本 P=1） |
| HitRate@K | 前 K 命中任一正样本 | 同 | 一致 |
| NDCG@K | 二元相关性，`1/log2(i+2)`，IDCG 前 min(P,K) | 1-based `1/log2(i+1)`，等价 | 一致 |
| MRR@K | 首个命中名次倒数 | 同 | 一致 |

### 8.2 新增指标

- **Precision@K**：`hits/K` 宏平均；短列表缺失位置按未命中，分母固定 K；与单正样本恒等式 `Precision = HitRate/K` 一致。公式本身正确。
- **Catalog Coverage@K**：Top-K 并集不同图书数 / 固定目录大小；E1-A/E1-B/E3 分母 149,734，E2 分母 36,044；分母口径已在文档固定。可行，但 E1-A 的 149,734 分母会低估“语义子集内覆盖”，文档已建议同时给“被评估候选并集大小”参考值，需在输出中落实。
- **Intra-list Diversity@K**：`1 − 平均两两余弦`，仅对有 P1 向量的图书计算；`n_u<2` 不可计算；值域 [0,2]。公式正确；E1-A 也应按 `n_u` 分布报告（不仅 E1-B/E3），因为 m<20 时列表长度不同。
- **Novelty@K**：`-log2((c_b+1)/363,293)` 平均；`c_b` 来自训练正样本；固定分母。公式可执行；需注意 E2 中 2,509 本阶段四外图书使 `p_b` 总和为 1.0069，不是严格概率，应改称“平滑热度权重”。

### 8.3 指标元数据的两处不一致（必须修订）

1. **Precision 的 numerator/denominator 语义冲突：**
   - `p3_metric_definitions.md` §2.3 定义：分子（汇总）= `sum hits`，分母（汇总）= `N×K`，`value = numerator/denominator`。
   - 同文件 §5 却写“排序指标：`numerator` 为逐用户指标量之和；`denominator` 为宏平均分母（… Precision 为 `users*k`）”。若 `numerator` 是逐用户 Precision 之和（`sum hits/K`），再除以 `N×K`，结果会小 K 倍。
   - **建议统一为：** `numerator = sum hits`（总命中数），`denominator = N×K`，`value = numerator/denominator`，`denominator_kind = "users_x_k"`；若还需要 `sum_user_precision`，单独字段保存，不混用 `numerator`。
2. **Recall 的多正样本宏平均与分子/分母：**
   - §2.1 公式是宏平均 `(1/N) sum(hits/P_u)`，但“分子（汇总）= sum hits；分母（汇总）= sum |P_u|”只在 P=1 时等价。若 P 不等，`sum hits / sum P` 不是宏平均。
   - **建议：** 明确本数据集所有用户 `P=1`；若保留多正样本通用形式，`numerator = sum(hits/P_u)`、`denominator = N`，或注明“P=1 时二者等价，分子/分母按宏平均口径保存”。避免实现者按 `sum hits/sum P` 处理多正样本。

### 8.4 文档格式问题

`p3_metric_definitions.md` 中多处公式表格被未转义的 `|` 破坏：第 12–14、17–18、21–22、52–59、83–84、94–101、112–113、136–143、147–148、163–170、184–190 行出现空表/残片；公式中 `$|U|=N$`、`$|P_u|=1$`、`|C_u|`、`|\pi_u|`、`|\mathcal{C}|` 等竖线在 Markdown 表格中未转义。文档仍可读，但作为实现依据容易误读，必须在 P3-1 前修复（转义 `\|` 或改用公式块/代码块，删除空表）。

---

## 9. 资源与环境检查

| 项目 | 实测 |
|---|---|
| Python | 3.11.3 |
| PyTorch | 2.11.0+cu126 |
| CUDA | 可用；CUDA 12.6 |
| GPU | NVIDIA GeForce RTX 4050 Laptop GPU；空闲约 4.96 GB / 总 6.0 GB |
| NumPy / Pandas / SciPy | 2.2.6 / 2.2.2 / 1.15.3 |
| psutil | 可用 |
| 宿主机内存 | 总 15.75 GB；审查时可用约 0.500 GB；swap 48 GB 已用 9.7 GB |
| P1/P2 向量 | 55.4 MB / 54.2 MB（mmap 可读） |
| P2 Top-20 CSV | 34.0 MB |
| 固定候选 pkl | 4.5 MB / 4.5 MB |
| LightGCN checkpoint | 36.5 MB |
| 阶段五基线复现实测 | 进程 RSS 峰值约 0.868 GB；系统可用最低约 0.381 GB |

**资源结论：**

- E1/E2/E3/分组/校验均为轻量 CPU 任务，预计进程 RSS < 0.5 GB；E2 Diversity 按 512 用户分批时单批向量约 15.7 MB，可行。
- 唯一高风险是 LightGCN 基线重评：进程 RSS 约 0.87 GB；当前可用内存 0.50 GB 时虽然可完成，但会把系统可用内存压到约 0.38 GB，存在 swap/被系统回收风险。
- `np.load(mmap_mode="r")` 可避免一次性复制，但花式索引/切片仍会产生临时数组；必须按批、及时 `del`，不要一次性加载 35,306×20×384 或全量相似度矩阵。
- 建议分级阈值：
  - 轻量步骤：可用内存 < 0.35 GB 不启动，运行中 < 0.20 GB 中止；
  - LightGCN 基线：可用内存 < 0.80 GB 不启动，运行中 < 0.35 GB 中止；同时监控进程 RSS，超过 1.0 GB 记录并停止；
  - 运行前关闭其他大型程序由用户自行决定；不得结束未知进程。
- 建议基线进程只读 `train_positive.csv` 与候选 pkl，不读验证/测试交互；构图后 `del` 大对象并 `gc.collect()`；`torch.set_num_threads(1)`；使用 `torch.inference_mode()`/`no_grad()`；`weights_only=True` 加载 checkpoint。这样可降低峰值内存。

---

## 10. 审查通过项与问题汇总

### 10.1 通过项

1. P1/P2 全部 31+23 个清单文件哈希未变；关键输入 26 个哈希与审计一致。
2. P1/P2 向量、映射、Top-20 的行数、维度、ID 对应、目标语义标记、m 计数全部一致。
3. 训练正样本 213,559 与 `interactions_train.csv` rating≥8 完全相等；验证/测试与训练无交集。
4. 固定 100 候选 pkl 结构正确（1 正 + 99 负、无重复、全部阶段四图书），未被修改。
5. 用户子集 S1–S5、排除原因、m 分布、五组画像人数全部与设计文档一致。
6. 阶段五 Popularity/LightGCN 可精确复现（8 项指标最大差 0.0），checkpoint 可直接加载，图重建可行。
7. 指标公式中 Recall/HitRate/NDCG/MRR 与阶段五一致；Precision/Coverage/Diversity/Novelty 定义可执行。
8. E1-A 未伪造 0 分；E1-B/E3 协议标签与回退规则明确；E2 候选口径独立。
9. 当前环境依赖齐全，GPU 可用；P3 无需 GPU 也可执行。

### 10.2 发现的问题（按严重程度）

| 编号 | 严重度 | 问题 | 影响 |
|---|---|---|---|
| M1 | 必须修改 | E2 默认对 P2 Top-20 做 clip 后内部重排，改写已验收推荐顺序 | 违反“不擅自改写 P2 顺序”；虽评估用户受影响为 0，但协议/审计含义错误 |
| M2 | 必须修改 | Precision 的 numerator/denominator 在 §2.3 与 §5 冲突；Recall 多正样本宏平均元数据不严谨 | 可能导致实现错误或校验失败 |
| M3 | 必须修改 | E1-A/E1-B/E3 短列表与目标无语义的机械必然结果未强制分层；主比较口径未收敛到 m≥20 | 可能把保底命中/结构性零命中误读为模型能力，影响结论 |
| M4 | 必须修改 | 基线只输出 JSON 汇总，缺少逐用户基线指标文件，无法做 E3 配对差值/E1 同子集比较 | 无法完成计划中的配对比较与独立复算 |
| M5 | 必须修改 | 低内存阈值过松；基线实测 RSS 0.868 GB、可用最低 0.381 GB | 可能触发 swap/系统不稳定；当前 0.50 GB 余量不足 |
| M6 | 条件必须修改 | E3b/E2 探索性对照未定义 2,509 本阶段四外图书的 score/tie-break | 可选模块无法正确实现；若执行会口径混乱 |
| M7 | 必须修改（文档） | `p3_metric_definitions.md` 多处表格被竖线破坏 | 规格文档可读性差，易误读公式 |
| S1 | 建议修改 | E1-A 输出只写“Top-20 或全部 m 条”，未固定行数；E1-B 文件名为 full100 但写“Top-20 与完整排序统计” | 审计/复算不便 |
| S2 | 建议修改 | E2 per-user CSV 未说明是否只含可评估用户；全量 35,306 描述统计无独立输出 | 口径易混 |
| S3 | 建议修改 | E1-A S1/S2/S3 指标在 S4 上完全相同，未显式说明 | 易被误读为三套独立证据 |
| S4 | 建议修改 | E1-A Diversity 也应按 n_u 分布报告（m<20 时列表长度不同） | 多样性均值受列表长度影响 |
| S5 | 建议修改 | Novelty 的 p_b 在 E2 上总质量 1.0069，称“概率”不严谨 | 数学表述问题 |
| S6 | 建议修改 | 文档称“E2 为 35,306 口径对应每用户候选集”表述错误（35,306 是用户数） | 术语混淆 |
| S7 | 建议修改 | 基线复现检查只写 Recall/HR/NDCG/MRR，未列 MRR@10/20 与 per-user 校验 | 校验覆盖不足 |
| S8 | 建议修改 | 未说明 Windows 无 `resource` 模块，峰值 RSS 需用 psutil | 实现兼容性 |
| O1 | 可选优化 | 配对差值加 bootstrap 置信区间/敏感性分析 | 增强结论稳健性 |
| O2 | 可选优化 | 基线进程只读 train、释放大对象、限制线程 | 降低内存峰值 |
| O3 | 可选优化 | 同分规则双规则敏感性（语义 bx vs 基线 book_index） | 披露并列影响 |

---

## 11. 未解决问题与人工确认点

1. **E2 主口径**：确认保留 P2 已保存顺序、不重排；clip 只做分数校验与敏感性统计（推荐）；若坚持 tie-break 重排，需明确它是敏感性分析而非主结果。
2. **E1-A/E1-B/E3 主比较子集**：确认 E1-A 主比较用 `S4∩{m≥20}`，S5 单独看 NDCG/名次；E1-B 主语义表用 S4，目标无语义仅作尾部协议诊断；E3 强制六类分层。
3. **E3 回退规则**：确认 `m<20` 用 Popularity 补齐；无画像整列 Popularity；接受 E3-warm 整体 R@20 上限 77.99%/78.22% 的结构性约束。
4. **指标元数据**：确认 Precision `numerator=sum hits / denominator=N×K`；Recall 多正样本按宏平均 `sum(hits/P)/N` 或明确 P=1；修复指标文档表格。
5. **基线输出**：确认新增逐用户基线 CSV（至少覆盖 full100 warm、E1-A 语义子集 S4、E1-B full100 S2、E3 full100 warm），用于配对差值。
6. **运行内存**：确认分级阈值；当前可用内存 0.50 GB，建议先释放至 ≥0.8 GB 再跑 LightGCN 基线；基线必须单独进程。
7. **可选模块**：确认 E3b 与 E2 探索性对照是否纳入 P3；若纳入，先定义 2,509 本阶段四外图书的统一 `score=0` + `bx_book_id` 升序 tie-break 与独立协议标签；否则移出 P3 主范围。
8. **输出范围**：确认 P3 产物写入 `stage_semantic/p3/`；P3 设计文档保留根目录；不更新 P1/P2 manifest；E2 全量 35,306 描述性统计单独文件。
9. **验证/测试范围**：确认两个 split 都报告（测试为主、验证参考），不依据测试结果调规则。
10. **P3-0 启动**：完成上述文档修订与人工确认后，可进入 P3-0；本轮不自动进入。

---

## 12. 审查结论

- **P3 整体设计合理**：数据划分、ID 映射、候选集、排除规则、指标框架与阶段五口径总体一致；阶段五基线可精确复现。
- **未发现 ID 映射错误、训练/测试泄漏或固定候选集被修改**；P1/P2 文件哈希全部未变。
- **发现 7 项必须修订问题**，主要集中在：E2 clip 后是否重排 P2、Precision/Recall 指标元数据、短列表/目标无语义的机械分层、基线逐用户输出、低内存阈值、可选全目录协议边界、指标文档格式。
- **这些问题不影响 P1/P2 正确性，也不否定 P3 方案本身**；但必须在编码/运行前修订，否则会导致口径误读、配对比较缺失或内存风险。
- **建议：先修订文档与配置，再启动 P3-0；P3-1/P3-2 分别满足本报告第 11 节条件后执行。**
