# 阶段七外语义推荐实验 P3 评估方案（修订版 v2）

> 文档状态：**设计稿（2026-12-28 修订版 v2），尚未运行 P3 指标实验**。
> 编写依据：P1（MiniLM 图书语义向量）、P2（用户语义兴趣与 Top-20 语义推荐）、P2 补充审计（54/54 通过）、阶段四/阶段五已验收的数据划分、固定候选集与评估实现，以及 `p3_preimplementation_review.md`、`p3_implementation_corrections.md`、`p3_execution_readiness.md` 的审查结论。
> 本轮修订已一次性落实 M1–M7 与 S1–S8：E2 保留 P2 原始顺序、指标元数据统一、E1/E2/E3 分层与机械边界、逐用户基线输出、分级内存阈值、E3b/E2 全目录探索性实验移出主流程、指标文档修复、配置预注册设计。
> 本轮只修订 P3 相关 Markdown 文档，不修改任何 P1/P2 文件、阶段一至阶段六文件、系统业务代码、数据库、API、前端、Docker、Kafka、HDFS 或 cinelab；不创建实际 `p3_config.json`、不创建 P3 实验目录、不运行 P3。
>
> **数字口径说明**：本文中所有用户人数、$m$ 分布、分组人数、clip 敏感性与边界上限数字，均为 **2026-12-28 审计快照**。它们只写入 `p3_config.json` 的 `expected_snapshot` 用于运行时核对，**不得写成未来运行的固定结果常量**；P3 各脚本必须在运行时从数据重新计算，若实际人数或边界与快照不符，应报告并停止相关评估，不得强行通过。

---

## 0. 核心原则与硬约束

1. **不泄漏**：用户画像只用 `stage5_lightgcn/data/train_positive.csv`；推荐打分不得使用验证/测试交互；验证/测试标签只用于计算评估指标。
2. **不改候选集**：阶段五 `eval_candidates_validation.pkl` / `eval_candidates_test.pkl` 原样复用，不重抽负样本、不删除候选、不改变候选顺序与结构。
3. **不改 P1/P2 产物**：P1 图书向量、P2 用户向量、P2 Top-20 CSV、P2 清单与报告只读；P3 所有新产物写入 `stage_semantic/p3/`（设计文档位于 `stage_semantic/` 根目录）。
4. **不混口径**：固定 100 候选指标、全语义目录（36,044）指标、混合回退策略指标必须分表报告，不得相互冒充或直接排名。
5. **不伪造分数**：无语义向量的候选不得赋予相似度 0；缺失语义的候选/用户按明确规则标记为不可评估或进入单独声明的回退尾部。
6. **不冒充纯语义**：E3 完整策略（语义 + Popularity 回退）的结果与 E1/E2 纯语义结果分开报告；E1-B 标注为“语义 + 未评分尾部”，不是纯语义。
7. **不泄漏测试用于决策**：所有用户子集、回退规则、同分规则、clip 规则、指标公式在本方案中预先固定；P3 不依据测试集结果调整任何规则。
8. **E2 不改写 P2 推荐顺序（M1）**：E2 直接使用 P2 已保存的 Top-20 顺序（`use_saved_p2_order=true`）；余弦分数 `clip(-1,1)` 仅用于数值范围校验与敏感性统计（`clip_applied=true`、`clip_tie_reorder_applied=false`），不允许因 clip 重排，不允许生成替代 P2 原始顺序的重排推荐文件，不写回 P2 CSV。
9. **不把构造必然值当模型能力（M3）**：E1-A 主比较集合为 `S4∩{m≥20}`，S4 整体仅补充，S5 单独报告；E1-B 四类分层、目标无语义仅作 `tail_protocol_only` 诊断；E3 强制六类分层，语义能力主子集为第 2 类。
10. **数值处理**：E1/E3 实时打分时，评估计算前对余弦相似度执行 `clip(-1,1)`（仅内存处理）；E2 只做校验/敏感性。任何情况下不覆盖 P2 原始推荐文件。

---

## 1. 既有基础与关键事实（审计快照，仅作运行时核对）

### 1.1 P1 / P2 已验收结果

| 项目 | 结果 |
|---|---:|
| P1 语义图书数 | 36,044（全部有有效简介图书，270,997 全库中的 13.3005%） |
| P1 向量 | 36,044 × 384，float32，L2 归一化 |
| 有语义画像用户 | 35,306 / 47,020 warm 用户（75.0872%）；占 68,160 全用户 51.7987% |
| warm 无画像用户 | 11,714；cold（无训练正样本）用户 21,140 |
| P2 Top-20 推荐 | 35,306 用户 × 20 = 706,120 行，成功率 100%，无短列表 |
| P2 排序规则 | 余弦相似度降序，同分按 `bx_book_id` 数值升序（等价 P1 `embedding_index` 升序） |
| P2 排除规则 | 排除用户训练集全部评分交互（任何评分）中具有语义向量的 224,183 条交互 |
| P2 补充审计 | 54/54 通过；925 条（0.1310%）余弦分数略大于 1（最大 1.0000007153，超出 7.15e-07 ≈ 6 ULP），属 float32 舍入 |

### 1.2 阶段五已验收基线（测试集，全部 warm 用户 5,138，固定 100 候选）

| 模型 | Recall@10 | Recall@20 | NDCG@10 | NDCG@20 | HitRate@10 | HitRate@20 |
|---|---:|---:|---:|---:|---:|---:|
| Popularity | 0.524912 | 0.608797 | 0.358614 | 0.379876 | 0.524912 | 0.608797 |
| LightGCN | 0.517127 | 0.594200 | 0.385772 | 0.405316 | 0.517127 | 0.594200 |

验证集参考：Popularity R@20 0.601517 / NDCG@20 0.382681；LightGCN R@20 0.590237 / NDCG@20 0.409589。以上数值仅作为既有结果引用，P3 不修改、不重训；P3 将对 Popularity 与 LightGCN 的 8 项历史指标（Recall/HR/NDCG/MRR @10/20）做只读复现与核对。

### 1.3 关键边界事实（来自 P2 补充审计快照）

- 语义目录 A = 36,044；阶段四有评分图书集合 B = 149,734；阶段五固定候选并集 C = 149,589（C ⊆ B，C−B = 0）。
- A∩B = 33,535；A−B = **2,509**（其中 2,139 本进入过 P2 Top-20，共 29,112 行，占 4.1228%）；A−C = 2,537（= 2,509 + 28 本在 B 内但从未进入固定 100 候选）。
- 固定候选并集中无语义向量的图书 116,082 本（C−A）。
- 阶段五固定 100 候选的语义槽位覆盖率约 22.8%：验证 118,906/519,700；测试 118,653/520,000。
- 阶段四外 2,509 本语义图书没有统一 `book_index`；本轮 P3 主流程不执行涉及它们的 E3b 与 E2 全目录探索性对照（见 5.4、6.4）。

---

## 2. 数据与文件清单

完整清单与 SHA256 见 `p3_data_protocol_audit.md`。P3 读取的只读输入：

| 类别 | 文件 | 关键说明 |
|---|---|---|
| P1 图书向量 | `stage_semantic/embeddings/book_embeddings.npy` | 36,044×384 float32，SHA256 `bfc9fb11…0d62` |
| P1 图书映射 | `stage_semantic/mappings/book_embedding_mapping.csv` | `embedding_index` ↔ `bx_book_id` |
| P2 用户向量 | `stage_semantic/embeddings/user_semantic_embeddings.npy` | 35,306×384 float32 |
| P2 用户映射 | `stage_semantic/mappings/user_semantic_mapping.csv` | 68,160 行，含状态与 `num_semantic_positive_books` |
| P2 Top-20 | `stage_semantic/predictions/semantic_recommendations_top20.csv` | 706,120 行，含 `bx_book_id`、`embedding_index`、`cosine_similarity` |
| 阶段四映射 | `stage4_ncf/mappings/{book_id_map,user_id_map}.json` | 149,734 图书 / 68,160 用户 |
| 训练数据 | `stage5_lightgcn/data/train_positive.csv` | 213,559 条，rating ≥ 8 |
| 训练全交互 | `stage4_ncf/data/interactions_train.csv` | 365,398 条，全部评分 |
| 固定候选 | `stage5_lightgcn/data/eval_candidates_{validation,test}.pkl` | 1 正 + 99 负，每用户 100 个 |
| 阶段五基线 | `stage5_lightgcn/checkpoints/lightgcn_final.pt`、`reports/metrics_summary.json`、`predictions/test_top20_popularity.csv` | 仅用于 P3 公平重评对照，不重训 |
| 语义覆盖率 | `stage_semantic/results/semantic_eval_candidate_coverage.csv` | 每用户语义候选数、画像状态、目标语义标记 |

P3 产物写入新目录 `stage_semantic/p3/`，不覆盖 P1/P2；P3-0 创建 `configs/p3_config.json` 并做输入哈希校验（配置设计要求见第 11.1 节与 `p3_implementation_checklist.md` 第 4 节）。

---

## 3. 统一评估基础设施

### 3.1 ID 空间与对齐

- 评估用户：`user_index`（0..68,159）与 `bx_user_id` 通过 `stage4_ncf/mappings/user_id_map.json` 一一对应。
- 候选图书：固定 100 候选中为 `book_index`（0..149,733），经 `book_id_map.json` → `bx_book_id` → P1 `book_embedding_mapping.csv` → `embedding_index`；**不得**把 `book_index` 直接当 `bx_book_id` 或 `embedding_index`。
- 用户语义向量：`user_semantic_mapping.csv` 的 `semantic_profile_index` 指向 `user_semantic_embeddings.npy` 行号。
- 平台用户 ID 与 Book-Crossing ID 不混用；P3 只使用 Book-Crossing `bx_user_id` / `user_index`。

### 3.2 排序规则（M1 修订）

- **语义分数（E1/E3 实时打分）**：余弦相似度 = 用户向量与图书向量的点积（两者均已 L2 归一化）；评估时先 `clip(-1, 1)`。
- **语义同分规则**：`bx_book_id` 数值升序（等价 `embedding_index` 升序），与 P2 已验收输出一致。
- **E2 推荐顺序（M1）**：直接使用 P2 已保存的 Top-20 顺序，**不重排**；`cosine_similarity` 的 `clip(-1,1)` 只用于数值范围校验与敏感性统计，不写回 P2 CSV、不生成重排推荐文件。元数据必须记录 `clip_applied=true`、`clip_tie_reorder_applied=false`、`use_saved_p2_order=true`；如做 tie-break 敏感性，只在内存中计算并写入 `clip_tie_sensitivity` 字段，不作为主结果。
- **阶段五基线同分规则**：`book_index` 升序（`np.lexsort((cands, -scores))`，与阶段五已保存结果一致）。由于 `book_index` 顺序不等于 `bx_book_id` 数值顺序，P3 对语义模型与基线分别沿用各自声明的同分规则，并在同分敏感处（如全 0 分尾部、E1/E3 clip 后并列）额外做敏感性检查与计数披露。
- **快照参考（不得写死为运行常量）**：2026-12-28 审计中，P2 Top-20 有 925 条分数 >1（714 名用户，189 名用户有 ≥2 条）；clip 后并列涉及 204 名用户；按 `bx_book_id` 升序重排会改变 3 名全局用户（`user_index` 7057、39522、42738）共 6 个名次位置，这 3 人均不在验证/测试候选集中，评估用户受影响 0 名。P3 运行时必须重新统计上述数值并记录，不能引用为固定常量。

### 3.3 用户集合与排除原因（统一优先级）

所有实验统一按以下**固定优先级**记录每名用户的唯一状态，保证各原因人数之和等于总用户数：

1. `cold_no_train_positive`：不在 warm 用户集合（训练集无任何正向交互）。
2. `no_semantic_profile`：warm 但 `num_semantic_positive_books = 0`（无法构建用户语义向量）。
3. `target_positive_not_semantic`：有语义画像，但目标正样本无 P1 语义向量（语义模型无法命中）。
4. `evaluable`：有语义画像且目标正样本有语义向量。

短列表（`m = 语义候选数 < 20`）不是排除原因，而是 `evaluable` 内的分层标签；另外记录 `m` 分布。

**分层标签（运行时计算）**：

- E1-A：`S4_m_ge_20`（主比较）、`S4`（补充）、`S5_m_lt_20`（单独报告）。
- E1-B：目标是否有语义 × `m<20 / m≥20` 四类（见 4.3）。
- E3：六类（见 6.3）。

### 3.4 指标实现（M2 修订）

- 所有实验共用同一套指标函数（实现计划见 `p3_implementation_checklist.md`），定义见 `p3_metric_definitions.md`。
- 与阶段五一致的部分：Recall@K、HitRate@K、NDCG@K、MRR@K 的公式、二元相关性、宏平均与候选口径。
- 阶段五未实现的部分：Precision@K、Catalog Coverage、Intra-list Diversity、Novelty；P3 新增定义，只能与 P3 同口径重评结果比较，不能与阶段五已保存数字直接比较。
- **每个指标输出必须同时包含**：`value`、`numerator`、`denominator`、`denominator_kind`、`users`、`positives`（适用时），且恒满足 `value == numerator / denominator`。
  - Precision@K：`numerator` = 所有用户命中数之和；`denominator` = $N\times K$；`denominator_kind = "users_x_k"`。
  - Recall@K（宏平均）：`numerator` = 所有用户的 $\mathrm{hits}_u/\lvert P_u\rvert$ 之和；`denominator` = $N$；`denominator_kind = "users"`；不得把 $\sum \mathrm{hits}/\sum P$ 当作通用宏平均 Recall。
- Diversity 输出 `n_u` 的 min、median、mean、max 与 `not_computable_users`；Novelty 的 $w_b=(c_b+1)/363293$ 称为“平滑热度权重”，不得称为严格概率分布。

---

## 4. 实验 E1：固定 100 候选集语义评估

### 4.1 目标与候选协议

- 候选集：直接加载阶段五原始 `eval_candidates_{validation,test}.pkl`，每用户 1 正 + 99 负，**不重抽、不增删、不改顺序**。
- 只使用 P1 图书语义向量与 P2 用户语义向量打分。
- 因固定 100 候选中仅约 22.8% 有语义向量，且部分用户无画像/目标正样本无语义向量，E1 必须分层报告，不能把子集指标与阶段五全体 warm 指标直接比较。

### 4.2 E1-A（主口径）：固定 100 候选内的语义候选子集排序

对每名用户，从 100 个候选中筛出有 P1 语义向量的候选，构成**语义候选子集**（大小记为 `m`），仅在该子集内按 clip 后余弦分数降序、`bx_book_id` 升序排序。

- **不伪造分数**：无语义向量的 100−m 个候选不进入语义候选子集，不赋予 0 分。
- **可评估条件**：用户有语义画像（能计算分数）且目标正样本在语义候选子集中（否则无法命中，指标无定义，按原因排除）。
- 对可评估用户：`m` 为该用户 100 候选中语义候选数；`m < 20` 记为短列表用户，单独报告。
- 排序列表长度 `m`；K=10/20。若 `m < K`，不补造条目：Recall/HR/NDCG 按实际列表计算，Precision@K 分母仍为 K（缺失位置视为未命中），并在报告中列出短列表用户数。

**E1-A 用户子集定义（人数为 2026-12-28 快照预期值，运行时重新计算并核对）：**

| 子集 | 定义 | 测试集人数 | 验证集人数 | 可评估人数（测试/验证） | 排除构成（测试） |
|---|---|---:|---:|---:|---|
| S1 全体 warm 用户 | 固定候选集中 `is_warm=1` | 5,138 | 5,142 | 3,392 / 3,414 | 无画像 214；有画像但目标无语义 1,532 |
| S2 有语义画像用户 | warm 且 `has_semantic_profile=1` | 4,924 | 4,932 | 3,392 / 3,414 | 目标无语义 1,532 / 1,518 |
| S3 目标正样本有语义向量用户 | warm 且 `target_has_semantic_vector=1` | 3,471 | 3,475 | 3,392 / 3,414 | 无画像 79 / 61 |
| S4 有画像且目标有语义 | S2 ∩ S3 | 3,392 | 3,414 | 3,392 / 3,414 | 无 |
| S5 语义候选不足 20 本 | S4 中 `m<20` | 662 | 591 | 662 / 591 | 无（S4 内分层） |
| **主比较集合 `S4_m_ge_20`** | **S4 中 `m>=20`** | **2,730** | **2,823** | **2,730 / 2,823** | 无（S4 内分层） |

补充计数（快照）：测试集 S5 在 S2 中为 1,063/4,924（21.5881%），在 S1 中为 1,111/5,138（21.6232%）；验证集对应 989/4,932 与 1,045/5,142。可评估集合 `m` 分布（测试）：min 10、median 23、mean 23.107、max 39；验证：min 11、median 23、mean 23.292、max 40。cold 用户（测试 62 / 验证 55）不进入 warm 主指标，单独列示为 `cold_no_train_positive`。

**E1-A 主比较口径与机械边界（M3 强制）：**

1. **主比较集合为 `S4∩{m≥20}`**（测试 2,730 / 验证 2,823）；S4 整体结果只作为补充，S5 单独报告。
2. **S5（`m<20`）的 Recall@20 / HitRate@20 / Precision@20 是构造必然值**：目标在长度 `m<20` 的列表内，必在 Top-20，因此 R@20 = HR@20 = 1.0、Precision@20 = 0.05（测试 662/662、验证 591/591）。**不得**把这些机械必然命中解释为模型排序能力；S5 只报告 NDCG@10/20、MRR@10/20、Recall@10、HitRate@10、Precision@10 等随名次变化的指标与名次分布。
3. **S4 整体 R@20 的保底下界**：测试至少 662/3,392 = 19.52%、验证 591/3,414 = 17.31% 来自上述必然命中；在同一语义子集上重评基线时，`m<20` 用户对基线同样保证 Top-20 命中，因此 S4 整体 R@20/HR@20/Precision@20 差异会被保底命中稀释，非退化比较必须以 `S4_m_ge_20` 为准。
4. **S1/S2/S3 的指标只在可评估集合 S4 上计算，数值与 S4 完全相同**（S3 在 S4 上完全一致；S1/S2 在排除非可评估用户后剩余集合即 S4），差异仅在总用户数与排除原因计数。结果 JSON 必须记录 `metrics_same_evaluable_set=true` 或等价说明；报告只把 S4 作为指标主表，S1/S2/S3 仅用于覆盖与排除原因说明，不得呈现为多套独立证据。
5. 运行时校验：S5 恒等式（R@20=1.0、HR@20=1.0、Precision@20=0.05）、S4 R@20 下界（≥ 快照比例）、各子集人数与快照一致；任一不符即报告并停止 E1-A 相关评估。

**E1-A 报告要求：**

- 对 S1–S5 每个子集，逐一给出：总用户数、可评估用户数、按原因排除人数、每个指标值及其分子/分母/用户数。
- 主表：`S4_m_ge_20` 指标 + 同子集基线对照；补充表：S4 整体（附保底比例说明）；单独表：S5 短列表指标与 `m>=20` 对照，同时报告短列表用户的平均 `m` 与列表长度分布。
- S1–S3 标注“可评估子集口径”，不得与阶段五全体 warm 指标直接比较。
- 另按画像规模五组（1、2–5、6–20、21–50、51+）报告 S4 与 `S4_m_ge_20` 指标（见第 7 节）。
- 冷图书构成披露：S4 语义候选槽位中属于阶段五训练图外图书的比例与目标正样本为冷图书的用户数（快照：验证 12,017/79,519、测试 11,669/78,380；目标冷图书验证 187、测试 173），运行时重新统计并在报告中披露。

### 4.3 E1-B（补充口径）：固定 100 全候选 + 未评分尾部（M3 四类分层）

为提供与阶段五 100 候选同长度的参考，设计补充口径：

- 用户范围：S2（有语义画像 warm 用户；快照测试 4,924 / 验证 4,932）。无画像用户（快照 214 / 210）不参与，记为排除。
- 排序构造：有语义的 `m` 个候选按 clip 后余弦分数降序、`bx_book_id` 升序排在前；剩余 `100−m` 个无语义候选**不赋相似度分数**，作为“未评分尾部”排在所有语义候选之后，尾部内部按 `bx_book_id` 升序（明确声明的确定性协议）。
- 该口径为“语义排序 + 未评分尾部”的混合协议，**不是纯语义模型结果**，报告标题与字段必须标注 `protocol: semantic_plus_unscored_tail`、`is_pure_semantic: false`。
- **输出**：全部 100 条候选排序（S1），字段含 `rank`、`tail_rank`、`in_unscored_tail`。

**E1-B 强制四类分层（目标是否有语义 × `m<20 / m≥20`）：**

| 类别 | 定义 | 测试集人数（快照） | 验证集人数（快照） | 性质与用途 |
|---|---|---:|---:|---|
| 第 1 类 | 目标有语义、`m<20` | 662 | 591 | 目标在语义块内且 `m<20`，Top-20 必命中（构造必然）；单独报告名次类指标 |
| 第 2 类 | 目标有语义、`m≥20` | 2,730 | 2,823 | **语义推荐主表 / 非退化比较**（目标在语义块内，名次可能 >20） |
| 第 3 类 | 目标无语义、`m<20` | 401 | 398 | 目标位于尾部且尾部从 `m+1` 位开始，可能进入 Top-20，属尾部协议 |
| 第 4 类 | 目标无语义、`m≥20` | 1,131 | 1,120 | 目标从语义候选尾部（第 `m+1≥21` 位）开始，**Top-20 结构性无法命中**；必须解释该边界，不得误判为普通推荐效果 |

- **目标有语义的 S4（第 1+2 类，快照 3,392 / 3,414）**：E1-B 语义推荐主表；其中第 2 类为非退化比较。
- **目标无语义用户（第 3+4 类，快照 1,532 / 1,518）**：只作 `tail_protocol_only` 诊断，不得进入纯语义结论；第 4 类 Top-20 排序指标结构性为 0，必须显式标注。
- **S2 整体 R@20 上限**：快照测试 3,793/4,924 = 77.03%、验证 3,812/4,932 = 77.29%（因第 4 类必不中）；S2 整体数字不能作为“纯语义模型”指标，也不能与 E2 或 E1-A 的 S4 指标混比。
- 运行时校验：四类人数重新计算并与快照核对；第 4 类排序指标全 0；第 1 类 R@20/HR@20/Precision@20 恒等式；S2 整体 R@20 上界；任一不符即报告并停止。
- 用途：仅作为与阶段五 100 候选同长的参考与 E3 混合策略的中间对照；主结论以 E1-A 的 `S4_m_ge_20` 为准。

### 4.4 E1 的公平基线对照（同用户、同候选）

为避免子集指标与阶段五全体指标错配，P3 将对 Popularity 与 LightGCN 做**只读重评**（不重训、不改模型）：

- 读取 `lightgcn_final.pt` 与 `train_positive.csv` 重建/加载阶段五图传播结果，在**完全相同的用户集合**与**完全相同的候选集合**上计算指标：
  - 对照 A（对应 E1-A）：同一批 S4 用户（快照 3,392 / 3,414），候选为每用户固定 100 中相同的语义候选子集（`m` 个），分别用 Popularity 分数与 LightGCN 分数排序，同分按 `book_index` 升序；主比较进一步取 `S4∩{m≥20}`。
  - 对照 B（对应 E1-B）：同一批 S2 用户（快照 4,924 / 4,932），候选为完整固定 100，基线原生分数排序。
- 重评前先验证：在全体 warm 用户与完整 100 候选上，重评得到的 8 项指标（Recall/HR/NDCG/MRR @10/20）与阶段五 `metrics_summary.json` 一致（容差 ≤1e-5；若因版本差异超出容差，先报告并停止，不得直接用于对比）；同时核对每用户候选数 100 与逐用户结果。
- 只有“同用户集合 + 同候选集合 + 同排除规则 + 同指标定义”的对照结果才允许并排比较与计算差值；逐用户基线明细必须落盘（见 11 节 `p3_baseline_per_user_{validation,test}.csv`）。

---

## 5. 实验 E2：全语义目录评估

### 5.1 候选与打分协议（M1 修订）

- 候选宇宙：全部 36,044 本 P1 有简介图书（A）。
- 每用户候选列表：A 中排除该用户训练集全部评分交互（任何评分）中具有语义向量的图书（与 P2 完全一致，语义交互排除集 224,183 条）；可用候选数快照 min 31,895 / median 36,042 / max 36,043，所有 35,306 名有画像用户可用候选 ≥20（运行时重新计算）。
- 用户向量：P2 已验收的 35,306×384 用户语义兴趣向量（仅训练正样本均值 + L2 归一化）。
- 推荐列表来源：P2 已保存 `semantic_recommendations_top20.csv`（Top-20）；**不重新生成 P2 推荐、不重排**。指标只需 K=10、20，可由已保存 Top-20 与目标正样本比对得到；若目标不在 Top-20 则 K≤20 均未命中。
- **E2 顺序与 clip（M1）**：直接使用 P2 已保存顺序（`use_saved_p2_order=true`）；对 `cosine_similarity` 在内存中 `clip(-1,1)` 仅用于数值范围校验与敏感性统计（`clip_applied=true`、`clip_tie_reorder_applied=false`），**不得**因 clip 并列重排，**不得**生成替代 P2 原始顺序的重排推荐文件，不写回 P2 CSV。`clip_tie_sensitivity` 字段记录运行时重新计算的并列/重排敏感性（审计快照：全局 3 名用户/6 个名次变化、评估用户 0 名受影响；仅作参考，不是运行常量）。

### 5.2 用户集合与排除（快照，运行时核对）

| 状态 | 测试集 | 验证集 |
|---|---:|---:|
| 候选集总用户 | 5,200 | 5,197 |
| `cold_no_train_positive` | 62 | 55 |
| `no_semantic_profile`（warm 无画像） | 214 | 210 |
| `target_positive_not_semantic`（有画像但目标不在 36,044） | 1,532 | 1,518 |
| `evaluable`（有画像且目标在语义目录） | **3,392** | **3,414** |

- 说明：`evaluable` 即 S4；无画像用户中目标有语义的 79/61 与目标无语义的 135/149 均归入 `no_semantic_profile`，不重复计数。
- 仅对 `evaluable` 用户计算排序指标；所有排除用户保留计数与原因，不静默删除。
- **输出范围（S2）**：`p3_e2_per_user_{validation,test}.csv` 只包含 `evaluable` 用户（快照 3,392 / 3,414），并带 `status` 字段；另存 `results/p3_e2_descriptive_all_profiles.json` 保存 35,306 名有画像用户的 Top-20 描述统计（覆盖率/多样性/新颖性），与评估子集分开列示、不得混用；`p3_metadata.json` 标注两个口径。

### 5.3 指标

- 主要：Recall@10/20、NDCG@10/20、Precision@10/20、HitRate@10/20；补充 MRR@10/20（与阶段五连续性）。
- 补充：Catalog Coverage@20（分母 36,044）、Intra-list Diversity@20（基于 P1 向量，输出 $n_u$ 分布）、Novelty@20（训练正样本平滑热度权重）；定义见 `p3_metric_definitions.md`。
- 因为 P=1（每用户 1 个目标正样本），Recall@K 与 HitRate@K 数值相等、NDCG@K 命中时为 `1/log2(rank+1)`、Precision@K = HitRate@K / K；仍按任务书全部报告，并在文档中说明其数学关系，避免误读为多个独立证据。

### 5.4 可比性（M6：探索性对照移出 P3 主流程）

- E2 的候选宇宙是 36,044 本，不是阶段五的 149,734 本，也不是固定 100 候选；**E2 指标不得与阶段五已发布的 Popularity / LightGCN 指标直接比较**。
- **本轮 P3 主流程不执行**“同 36,044 目录重评 Popularity / LightGCN”的探索性对照：2,509 本阶段四外语义图书没有统一 `book_index`，无法直接与现有 Popularity / LightGCN 基线公平比较。该对照标注为**未执行、后续可选研究**；未来如实施，必须单独定义 `protocol=full_catalog_exploratory`，显式规定 2,509 本的 `score=0` 与统一 tie-break（`bx_book_id` 数值升序），不得与固定 100 指标混表，不得混用 `book_index` 与 `bx_book_id`。
- 2,509 本阶段四集合外语义图书（P2 Top-20 中占 4.1228% 行、2,139 本）在 E2 中属于合法候选；在阶段五固定 100 候选中不存在（A∩C 仅 33,507 本），报告中披露该差异。

---

## 6. 实验 E3：Popularity 回退完整策略

### 6.1 目标

评估“有语义用语义、无语义/语义不足用 Popularity”的完整可部署策略，并严格区分：
- **纯语义结果**：E1-A、E1-B（标注混合）、E2；
- **完整回退策略结果**：E3（混合策略，不得冒充纯语义）。

### 6.2 策略规则（固定 100 候选主口径）

候选集与阶段五完全相同（1 正 + 99 负，快照 5,200 测试 / 5,197 验证候选用户；主指标为 warm 用户 5,138 / 5,142，cold 用户单独列示）。

Popularity 热度定义：`c_b` = 图书 `b` 在 `train_positive.csv`（rating ≥ 8，213,559 条）中出现的次数；热度分数 = `c_b`（0 热度图书为 0 分）；同分按 `book_index` 升序。**只依赖训练数据**，不使用验证/测试标签。

对每名 warm 用户构造完整 100 候选的排序（输出 Top-20）：

1. **有语义画像且 `m >= 20`**（快照测试 3,861 / 验证 3,943）：
   - 语义候选按 clip 后余弦分数降序、`bx_book_id` 升序排在前（前 20 全部为语义候选）；
   - 剩余候选按 Popularity 分数降序、`book_index` 升序排在后面（不影响 Top-20，但构成完整排序）。
2. **有语义画像且 `m < 20`**（快照测试 1,063 / 验证 989）：
   - 语义候选（`m` 个）按 clip 后余弦分数降序、`bx_book_id` 升序排在前；
   - 剩余 `20−m` 个 Top-20 名额用 Popularity 回退补齐：在非语义候选中按 Popularity 分数降序、`book_index` 升序选取；后续位置继续按 Popularity 排序。
   - 回退规则明确为“语义优先 + 热门补齐”，不改变候选集、不伪造语义分数。
3. **无语义画像的 warm 用户**（快照测试 214 / 验证 210）：
   - 全部 100 候选按 Popularity 分数降序、`book_index` 升序排序（等价于阶段五 Popularity 在该用户上的排序）。
4. **cold 用户**（快照测试 62 / 验证 55）：
   - 同样使用 Popularity 回退，但**单独统计**，不混入 warm 主指标（与阶段五口径一致）。

### 6.3 E3 报告口径：强制六类分层（M3）

E3 必须保留以下六类用户分层（人数为 2026-12-28 快照，运行时重新计算并核对）：

| 编号 | 分层 | 验证集（快照） | 测试集（快照） | 构造性质与用途 |
|---|---|---:|---:|---|
| 1 | 有画像、目标有语义、`m<20` | 591 | 662 | 语义块全部进入 Top-20，Recall@20/HR@20/Precision@20 必然为 1/1/0.05；单独报告名次类指标 |
| 2 | **有画像、目标有语义、`m≥20`** | **2,823** | **2,730** | **语义推荐能力主子集**（目标可能排 >20） |
| 3 | 有画像、目标无语义、`m<20` | 398 | 401 | Popularity 补齐块可能命中，属回退效果 |
| 4 | 有画像、目标无语义、`m≥20` | 1,120 | 1,131 | Top-20 全为语义候选，目标必不在 Top-20，排序指标必为 0（结构性零命中） |
| 5 | 无画像 warm | 210 | 214 | 纯 Popularity 回退 |
| 6 | cold | 55 | 62 | 纯 Popularity 回退，单独统计 |

- 六类人数之和等于候选用户总数（测试 5,200 / 验证 5,197）。
- **E3 语义推荐能力主子集为第 2 类**；`E3-语义生效子集` 以第 2 类为主，不得把第 1 类的保底命中算作语义效果。
- **E3-warm 整体 R@20 理论上限**：快照测试 4,007/5,138 = 77.99%、验证 4,022/5,142 = 78.22%（第 4 类结构性必不中）；E3-warm 整体表可保留，但必须与六类分层一起报告，否则会把保底命中/结构性零命中误读为语义排序能力。
- 运行时校验：六类人数重新计算并与快照核对；第 4 类排序指标全 0；第 1 类 R@20/HR@20/Precision@20 恒等式；E3-warm R@20 上界；任一不符即报告并停止。

E3 分口径报告表：

| 口径 | 用户集合 | 候选 | 说明 |
|---|---|---|---|
| E3-warm 完整策略 | 全部 warm 5,138 / 5,142 | 固定 100 | 可直接与阶段五 Popularity/LightGCN 全体 warm 指标对比（同数据/同用户/同候选/同排除；同分规则差异披露）；必须附六类分层 |
| E3-profile 子集 | 有画像 4,924 / 4,932 | 固定 100 | 与 E1-B 对照；包含语义 + 尾部 Popularity；按目标语义/m 分层 |
| E3-fallback-only | 无画像 214 / 210（另 cold 62 / 55） | 固定 100 | 纯 Popularity 回退，单独报告 |
| E3-语义生效子集（第 2 类） | 有画像且目标有语义、`m≥20` 2,730 / 2,823 | 固定 100 | 语义推荐能力主表；分离回退与保底影响 |
| E3 六类分层 | 第 1–6 类 | 固定 100 | 强制输出；人数与快照核对 |
| E3 纯语义对照 | E1-A `S4_m_ge_20`（2,730/2,823） | 语义子集 | 已由 E1 报告，E3 不重复冒充 |

另做**配对差值**：在同一 warm 用户集合上，E3 与 Popularity、E3 与 LightGCN（逐用户基线）的逐指标差值；在无画像用户上 E3 与 Popularity 排序应逐用户完全相同（0 差值，作为实现自检）。cold 用户参考阶段五冷用户 Popularity 回退结果（快照测试 62 人 R@20 0.693548 / NDCG@20 0.459128），单独列示。Diversity 对 E3 fallback-only / cold 按实际 $n_u$ 分布计算（仅 $n_u<2$ 不可计算），不得预设 $n_u=0$。

### 6.4 E3b 全目录完整策略（M6：移出 P3 主流程）

原“E3b：在 36,044 语义目录上执行完整回退策略”因涉及 2,509 本无 `book_index` 的阶段四外语义图书，无法与现有 Popularity / LightGCN 基线公平比较，**本轮 P3 主流程不执行**：

- 从 P3 主流程与 `p3_config.json` 主实验中移除，`optional_modules.E3b_enabled=false`。
- 标注为**未执行、后续可选研究**；不得混用 `book_index` 与 `bx_book_id`。
- 未来如实施，必须单独定义 `protocol=full_catalog_exploratory`，显式规定 2,509 本的 `score=0` 与统一 tie-break（`bx_book_id` 数值升序），并与主结果分表。

---

## 7. 画像规模分组与无画像 / cold 用户

### 7.1 分组

按 `user_semantic_mapping.csv` 的 `num_semantic_positive_books` 分为：1、2–5、6–20、21–50、51+。

全量有画像用户分布（快照 35,306）：21,579 / 9,867 / 2,812 / 728 / 320（61.12% / 27.95% / 7.96% / 2.06% / 0.91%）。

验证/测试集有画像用户分组人数（快照）：

| 分组 | 验证 S2（4,932） | 验证 S4（3,414） | 测试 S2（4,924） | 测试 S4（3,392） |
|---|---:|---:|---:|---:|
| 1 本 | 432 | 229 | 439 | 213 |
| 2–5 本 | 1,993 | 1,382 | 1,967 | 1,368 |
| 6–20 本 | 1,782 | 1,270 | 1,796 | 1,288 |
| 21–50 本 | 488 | 359 | 502 | 365 |
| 51+ 本 | 237 | 174 | 220 | 158 |

### 7.2 分组报告要求

- 每组报告：用户数、占有画像用户比例、画像覆盖率（该组中 `evaluable`/S4 或目标语义比例视实验而定）、E1-A（主表 `S4_m_ge_20` 与 S4 补充）、E2 的排序指标（含分子/分母/用户数/denominator_kind）、E1-B/E3 的分组指标（适用时）。
- 无画像 warm 用户（全量 11,714；快照测试 214 / 验证 210）单独报告其画像缺失原因与 E3 回退指标；cold 用户（全量 21,140；快照测试 62 / 验证 55）单独报告，不混入 warm 主表。
- 单书画像用户占比最高（61.12%），分组结果必须避免被其主导而掩盖 21 本以上用户的表现；同时给出“全体可评估”和“分组”两套表。
- 分组人数运行时重新计算并与快照核对。

---

## 8. 与 Popularity / LightGCN 的可比性说明

### 8.1 公平比较前置条件核查

| 条件 | 阶段五基线 | 语义模型 | 是否满足 |
|---|---|---|---|
| 数据划分一致 | 阶段四 per-user holdout | 同一划分，P2 只用 train_positive | 是 |
| 用户集合一致 | 全体 warm（测试 5,138 / 验证 5,142） | E1/E2 仅在可评估子集（3,392/3,414）；E3 覆盖全部 warm | E3 是；E1/E2 需同子集重评基线后比较 |
| 候选集一致 | 固定 100 候选 | E1-A 语义子集（`m` 本）；E1-B 固定 100 + 未评分尾部；E2 36,044；E3 固定 100 | 仅 E1-B/E3 与固定 100 同长；E1-A 需基线在相同语义子集重评；E2 独立 |
| 排除规则一致 | 排除训练集全部评分交互 + 目标正样本（采样时） | 画像只用 train_positive；Top-20/E2 排除训练全部评分语义交互 | 是（口径已审计） |
| 指标定义一致 | Recall/HR/NDCG/MRR | 同公式；Precision/Coverage/Diversity/Novelty 为 P3 新增 | 共享指标一致；新增指标需同口径重评基线 |
| 同分规则 | `book_index` 升序 | E1/E3 实时打分：`bx_book_id` 数值升序；E2：保留 P2 已保存顺序 | 规则不同，需披露并做敏感性检查 |
| 冷实体处理 | 图外图书常数 0 分；冷用户单独 Popularity 回退 | 无语义候选不评分；无画像用户不生成向量 | 不同，必须分口径报告 |

### 8.2 比较矩阵

| 对比 | 允许的比较方式 | 禁止的方式 |
|---|---|---|
| E3-warm vs Popularity/LightGCN | 同用户 5,138/5,142、同固定 100 候选、同指标定义；标注 E3 为混合策略、同分规则差异；必须附六类分层 | 把 E3 当作纯语义结果；直接拿 E1/E2 数字与阶段五表比较 |
| E1-A vs 基线 | 在 S4 用户（3,392/3,414）+ 相同语义候选子集上重评 Popularity/LightGCN 后比较；主比较取 `S4∩{m≥20}`；S4 整体仅补充 | 用阶段五全体 warm 指标对比 S4 子集指标；把 S5 保底命中当模型能力 |
| E1-B vs 基线 | 在 S2 用户（4,924/4,932）+ 完整固定 100 候选上重评基线后比较；标注 E1-B 为“语义 + 未评分尾部”；主语义表取目标有语义 S4（非退化取第 2 类） | 把 E1-B 称为纯语义；把尾部命中当作语义能力；把第 4 类结构性零命中当普通效果 |
| E2 vs 基线 | 主报告独立呈现；本轮不执行同目录探索性基线对照 | 把 E2 全目录指标与阶段五固定 100 指标并排排名；执行未定义协议的探索性对照 |
| MCCLK | 仅引用阶段六已有结果作背景参考，不重训、不融合、不新增实验 | 与 P3 结果强行排名或融合 |

### 8.3 披露要求

所有结果表必须注明：候选宇宙、用户集合及排除人数、分层类别、是否含回退、同分规则、clip 是否应用（E2 另注明是否重排，固定为否）、指标来源（阶段五保存值 vs P3 重评）。差值只在同口径配对比较中给出，并同时报告绝对指标与差值。

---

## 9. 数值与正确性检查

正式运行前与运行中必须验证（所有人数与敏感性数字运行时重新计算）：

1. **clip**：E1/E3 评估计算前 `clip(-1, 1)`；E2 仅对内存分数做范围校验/敏感性，不重排、不写回 P2 CSV。运行时统计裁剪条数、涉及用户数、并列情况，并与快照核对（快照 925 条 >1、714 用户、189 用户 ≥2 条、clip 并列 204 用户、重排敏感性 3 名全局用户/6 个名次位置/0 名评估用户）；不一致则报告。
2. **NaN/Inf**：用户向量、图书向量、分数、指标均无 NaN/Inf；出现即停止。
3. **重复候选**：固定 100 候选每用户 100 个互不重复；E2 每用户 Top-20 互不重复；P2 Top-20 每用户 20 本互不重复。
4. **训练已交互图书**：E1/E3 固定候选本身已排除训练全部评分交互（采样协议）；E2 排序列表须逐条验证不在用户训练交互（语义）中；P2 Top-20 已审计 0 违规，P3 复核。
5. **目标正样本存在性**：固定 100 候选中每用户 1 个目标正样本且在候选中；E2 验证 `evaluable` 用户目标在 36,044 且未被训练交互排除；目标不在候选集的用户按原因排除并计数。
6. **同分规则**：固定规则（语义 `bx_book_id` 升序；E2 保留 P2 顺序；基线 `book_index` 升序）；对 clip 后并列与尾部排序做确定性复跑校验；报告同分对指标影响的敏感性分析（不替换主结果）。
7. **候选数量**：E1-A 每用户 `m` 记录并核对分布（快照测试 S4 min 10 / median 23 / mean 23.107 / max 39；验证 min 11 / median 23 / mean 23.292 / max 40）；E1-B/E3 固定 100；E2 每用户可用候选数快照 min 31,895 / median 36,042 / max 36,043。
8. **机械边界校验（M3 强制）**：
   - E1-A S5：R@20=1.0、HR@20=1.0、Precision@20=0.05；S4 R@20 下界 ≥ 快照比例；主比较 `S4_m_ge_20` 人数与快照一致。
   - E1-B：四类人数与快照一致；第 4 类排序指标全 0；第 1 类 R@20/HR@20/Precision@20 恒等式；S2 整体 R@20 上界 ≤ 快照上限。
   - E3：六类人数与快照一致；第 4 类排序指标全 0；第 1 类恒等式；E3-warm R@20 上界 ≤ 快照上限。
   - 任一不符即报告并停止相关评估，不得强行通过。
9. **确定性**：同一配置重复运行两次，所有指标与逐用户结果完全一致（容差 0 或 ≤1e-12）。
10. **只读保护**：运行前后校验 P1 manifest（31 文件）、P2 manifest（23 文件）、阶段五候选文件、阶段四/五输入哈希均未变化；任何变化立即停止。
11. **口径标签**：每个结果 JSON/CSV 带 `experiment`、`protocol`、`split`、`user_subset`、`layer`、`fallback_used`、`clip_applied`、`use_saved_p2_order`、`clip_tie_reorder_applied`、`tie_break_rule` 字段，防止混用。
12. **指标元数据一致性**：每个指标 `value == numerator / denominator`；`denominator_kind` 与定义一致（Recall/HR/NDCG/MRR 为 `users`，Precision 为 `users_x_k`，Coverage 为 `catalog_size`，Diversity 为 `computable_users`，Novelty 为 `users`）。
13. **逐用户基线**：8 项指标复现差 ≤1e-5（预期 0.0）、每用户候选数 100、逐用户 CSV 与汇总 JSON 可互相复算。

---

## 10. 计算资源预估与运行方式（M5 修订）

当前环境（与 P2 相同）：Python 3.11.3，torch 2.11.0+cu126，RTX 4050 Laptop 6GB，宿主机可用内存约 0.6–1.1GB（波动大，曾低至 0.12GB）。因此所有 P3 脚本必须单进程、流式/分块、低内存。

| 任务 | 规模 | 预估耗时 | 预估峰值内存 | 说明 |
|---|---|---:|---:|---|
| E1-A/E1-B | 测试/验证共约 10,397 候选用户 × 100 候选；语义子集 ≤40 本/用户 | < 1 分钟 | < 0.4GB | 只读 pkl（4.5MB）、向量 mmap（约 110MB）；numpy 向量化/分批 |
| E2 排序指标 | 3,392+3,414 用户 × Top-20 | < 30 秒 | < 0.3GB | 流式读 34MB CSV + 候选映射；无需重新打分全目录 |
| E2 补充指标（Coverage/Diversity/Novelty） | 最多 35,306 用户 × 20 本；多样性每用户 190 对向量 | 1–3 分钟（CPU/GPU 均可，建议分批 512 用户） | < 0.5GB | 不一次性构建全量 20×384 大矩阵 |
| E3 | 5,138+5,142 warm + cold；100 候选/用户 | < 1 分钟 | < 0.4GB | Popularity 计数来自 train_positive；可与 E1 共用加载 |
| 基线重评（Popularity + LightGCN） | 全体 warm 5,138/5,142 验证 + 子集重评 | 2–5 分钟 | 0.6–1.2GB（实测 RSS 峰值约 0.868GB，需单独进程） | LightGCN 需加载 checkpoint 36MB 并构图（47,020×95,591，213,559 边）；CPU torch；先验证与阶段五指标一致 |
| 校验/汇总/清单 | 全部产物哈希与校验 | < 1 分钟 | < 0.3GB | 独立进程 |

**分级内存保护阈值（M5，写入 `p3_config.json`）：**

| 任务类别 | 启动前可用内存 | 运行中可用内存下限 | 进程 RSS 监控 |
|---|---:|---:|---|
| 轻量评估任务（E1/E2/E3/分组/校验/汇总） | ≥ 0.35 GB | < 0.20 GB 立即中止 | 记录峰值 |
| LightGCN 基线任务（独立进程） | ≥ 0.80 GB | < 0.35 GB 立即中止 | RSS > 1.0 GB 记录并停止 |

- RSS 使用 `psutil.Process().memory_info().rss` 采样，**不使用** Windows 不兼容的 `resource` 方案。
- LightGCN 基线使用独立进程，优先采用：只读加载训练数据与候选数据；`torch.inference_mode()` 或 `torch.no_grad()`；`torch.set_num_threads(1)`；`weights_only=True`（兼容实际 checkpoint）；及时释放对象并执行 `gc.collect()`。
- 不得自动结束未知进程；不得清理历史实验文件。若当前可用内存不足启动阈值，先报告并等待人工释放内存，不得强行启动。
- 不并行运行多个重任务；每完成一个步骤释放对象并另起进程。
- 不安装/升级依赖；不重新下载模型；不重新编码图书向量；不重训模型。
- 所有随机性来源不存在（P3 仅评估、无采样）；排序确定性由显式规则保证。

---

## 11. 结果输出结构与配置设计（计划）

### 11.1 `p3_config.json` 配置设计（P3-0 创建，本轮仅设计不创建）

配置必须能让后续实验脚本明确知道每个用户、候选图书和目标图书属于哪个评估协议，避免运行时临时解释。`p3_config.json` 至少包含以下 12 类内容：

| # | 配置项 | 内容 |
|---|---|---|
| 1 | 版本 | `config_version`（如 `p3.1`）、`protocol_version`（如 `p3-protocol-1.0`）、`metric_definitions_version` |
| 2 | 用户集合定义 | `status_priority` 与 `S1_all_warm`、`S2_profile`、`S3_target_semantic`、`S4_profile_and_target_semantic`、`S5_short_list`、`S4_m_ge_20` 的确定性规则（按状态字段与 `m` 条件表达） |
| 3 | 候选集来源与过滤规则 | 固定候选 pkl 路径与 SHA256；语义候选判定（`book_index→bx_book_id→P1 映射`）；E2 候选宇宙 36,044 与训练语义交互排除规则；不重抽/不增删/不改顺序 |
| 4 | 目标语义判断依据 | `target book_index → bx_book_id → 是否在 P1 book_embedding_mapping.csv`；对应覆盖表字段 `target_has_semantic_vector` 核对 |
| 5 | `m` 计算方式 | 每用户固定 100 候选中 `bx_book_id` 存在于 P1 映射的候选数；与 `semantic_eval_candidate_coverage.csv` 的 `num_semantic_candidates` 核对 |
| 6 | 预期用户人数（仅核对） | `expected_snapshot`：各 split 状态人数、S1–S5、`S4_m_ge_20`、E1-B 四类、E3 六类、分组人数、`m` 分布、边界上限；明确标注 `purpose=runtime_verification_only`，运行时重新计算，不一致则报告并停止 |
| 7 | E1/E2/E3 分层规则 | E1-A：`S4_m_ge_20`（主）/S4（补充）/S5（单独）；E1-B 四类（`target_semantic × m_lt_20/m_ge_20`）；E3 六类（含 `no_semantic_profile` 与 `cold`）；每类对应 protocol 标识 |
| 8 | E2 顺序约束 | `use_saved_p2_order=true`、`clip_applied=true`、`clip_tie_reorder_applied=false`、`clip_tie_sensitivity_in_memory_only=true`、不写回 P2 |
| 9 | clip 与 tie reorder 设置 | E1/E3：`clip_applied=true`、`tie_break_rule=bx_book_id_numeric_asc`（实时打分）；E2：不重排；基线：`book_index_asc` |
| 10 | 资源保护阈值 | 轻量 0.35/0.20 GB；LightGCN 基线 0.80/0.35 GB、RSS 上限 1.0 GB；RSS 采样方式 `psutil_rss` |
| 11 | 可选模块开关 | `E3b_enabled=false`、`E2_exploratory_baseline_enabled=false`、`full_catalog_exploratory_enabled=false`；如未来启用必须单独定义 `protocol=full_catalog_exploratory` |
| 12 | 输入文件路径与哈希 | 全部只读输入的路径、角色、SHA256（P1/P2 向量/映射/Top-20/覆盖、阶段四映射/交互、阶段五训练/候选/checkpoint/指标）；运行前后哈希校验要求 |

配置中同时给出 `protocols` 表，逐一登记 `full100_warm`、`e1a_semantic_subset_s4`、`e1a_semantic_subset_s4_m_ge_20`、`e1b_full100_s2`、`e1b_tail_protocol_only`、`e2_full_semantic_catalog_s4`、`e3_full100_warm`、`e3_layer_1`…`e3_layer_6` 及各基线协议的用户选择规则、候选规则、目标规则、是否含回退、是否纯语义。具体 JSON 结构见 `p3_implementation_checklist.md` 第 4 节。

**注意**：本轮只修订配置设计文档，不创建实际 `p3_config.json`，也不创建 P3 实验目录；实际配置和目录由 P3-0 阶段创建。

### 11.2 输出目录（P3-0 创建）

```
stage_semantic/p3/
├── configs/p3_config.json
├── scripts/
│   ├── p3_common.py
│   ├── p3_metric_selftest.py
│   ├── p3_baseline_reeval.py
│   ├── p3_e1_fixed100.py
│   ├── p3_e2_fullcatalog.py
│   ├── p3_e3_fallback.py
│   ├── p3_group_metrics.py
│   ├── p3_validate.py
│   └── p3_finalize.py
├── predictions/
│   ├── e1a_semantic_subset_rankings_{validation,test}.csv     # 每可评估用户全部 m 条
│   ├── e1b_full100_tail_rankings_{validation,test}.csv        # 每 S2 用户全部 100 条
│   └── e3_strategy_top20_{validation,test}.csv                # Top-20
├── results/
│   ├── p3_input_hash_check.json
│   ├── p3_e1_results.json / p3_e1_per_user_{validation,test}.csv
│   ├── p3_e2_results.json / p3_e2_per_user_{validation,test}.csv
│   ├── p3_e2_descriptive_all_profiles.json
│   ├── p3_e3_results.json / p3_e3_per_user_{validation,test}.csv
│   ├── p3_baseline_reeval.json
│   ├── p3_baseline_per_user_validation.csv / p3_baseline_per_user_test.csv
│   ├── p3_group_results.json
│   ├── p3_validation_report.json
│   ├── p3_metadata.json
│   └── p3_manifest.json
├── reports/p3_evaluation_report.md
└── logs/
```

### 11.3 核心 JSON 结构

```json
{
  "experiment": "E1-A",
  "protocol": "fixed100_semantic_subset",
  "split": "test",
  "user_subset": "S4_profile_and_target_semantic",
  "layer": "S4_m_ge_20",
  "users_total": 0,
  "users_evaluable": 0,
  "exclusions": {"cold_no_train_positive": 0, "no_semantic_profile": 0, "target_positive_not_semantic": 0},
  "candidate_protocol": {"source": "eval_candidates_test.pkl", "candidates_per_user": "semantic_subset_m", "m_stats": {"min": null, "median": null, "mean": null, "max": null}},
  "clip_applied": true,
  "use_saved_p2_order": false,
  "clip_tie_reorder_applied": false,
  "tie_break": "bx_book_id_numeric_asc",
  "metrics_same_evaluable_set": false,
  "metrics": {
    "Recall@20": {"value": 0.0, "numerator": 0.0, "denominator": 0, "denominator_kind": "users", "users": 0, "positives": 0},
    "NDCG@20": {"value": 0.0, "numerator": 0.0, "denominator": 0, "denominator_kind": "users", "users": 0, "positives": 0},
    "Precision@20": {"value": 0.0, "numerator": 0, "denominator": 0, "denominator_kind": "users_x_k", "users": 0, "k": 20},
    "HitRate@20": {"value": 0.0, "numerator": 0, "denominator": 0, "denominator_kind": "users", "users": 0, "positives": 0},
    "MRR@20": {"value": 0.0, "numerator": 0.0, "denominator": 0, "denominator_kind": "users", "users": 0, "positives": 0}
  },
  "supplementary": {
    "CatalogCoverage@20": {"value": 0.0, "numerator": 0, "denominator": 149734, "denominator_kind": "catalog_size"},
    "IntraListDiversity@20": {"value": 0.0, "numerator": 0.0, "denominator": 0, "denominator_kind": "computable_users", "total_users": 0, "not_computable_users": 0, "n_u_min": null, "n_u_median": null, "n_u_mean": null, "n_u_max": null},
    "Novelty@20": {"value": 0.0, "numerator": 0.0, "denominator": 0, "denominator_kind": "users", "users": 0, "items_total": 0}
  }
}
```

（上述数值均为占位符，本轮不运行、不填数；E2 的 JSON 另含 `clip_tie_sensitivity`。）

---

## 12. 潜在风险与缓解

| 风险 | 影响 | 缓解措施 |
|---|---|---|
| 子集指标被误读为全体指标 | 不公平对比/错误结论 | 每表强制列出总用户、可评估、排除原因与分层；S1–S3 标注“可评估子集口径”；基线同子集重评 |
| 机械必然命中/结构性零命中被当模型能力 | 结论失真 | E1-A 主比较 `S4∩{m≥20}`；S5 单独；E1-B 四类、目标无语义仅诊断；E3 六类；强制边界校验 |
| 无语义候选被当作 0 分 | 扭曲排序/伪造能力 | E1-A 只在语义子集排序；E1-B 明确“未评分尾部”协议并单独标注；E3 回退显式声明 |
| clip 并列改变 E2 已保存顺序 | 改写已验收推荐 | E2 固定保留 P2 顺序，clip 仅校验/敏感性；不重排、不生成替代文件 |
| clip 后并列改变 E1/E3 实时排名 | 指标微变 | 评估前固定 clip+同分规则；运行时统计受影响用户与条数；做同分敏感性报告 |
| `book_index` 与 `bx_book_id` 同分顺序不同 | 基线/语义对比边界差异 | 各自沿用原生规则并披露；对并列严重场景（0 分尾部、clip 并列）做双规则敏感性检查 |
| 阶段五基线重评版本差异 | 重评与保存值不一致 | 先在全 warm + 100 候选复现 8 项指标（容差 ≤1e-5），失败则停止排查，不使用不一致结果 |
| 低内存导致进程被杀/系统不稳定 | 运行中断 | 分级阈值（轻量 0.35/0.20 GB、基线 0.80/0.35 GB、RSS 1.0 GB）；psutil 采样；基线独立进程与内存优化；不结束未知进程 |
| 2,509 本阶段四集合外图书 | 候选宇宙差异 | E2 单独报告；固定 100 不包含它们；E3b/E2 探索性对照移出主流程；P3 报告中披露交集/差集数字 |
| 测试集被用于规则选择 | 数据泄漏 | 规则在本方案中预注册；P3 不调参、不选模型、不根据测试结果改回退规则 |
| 单书画像用户占比高 | 结论被稀疏画像主导 | 分组报告 + 全体可评估报告并存 |
| 无画像 warm / cold 用户被静默忽略 | 结论不完整 | 保留计数与原因；E3 显式回退并单独报告；不伪造向量 |
| 快照数字被写死为运行结果 | 复现性/真实性受损 | 所有人数与边界运行时重算；`expected_snapshot` 仅用于核对，不一致即报告并停止 |

---

## 13. 已冻结规则与启动前剩余确认点

### 13.1 本轮已冻结的规则（不再讨论是否实施）

1. E1-A 为主口径，主比较集合 `S4∩{m≥20}`；S4 整体补充；S5 单独报告，机械值不作能力解释。
2. E1-B 为补充口径，四类分层；目标有语义 S4 为主语义表；目标无语义仅 `tail_protocol_only`；第 4 类结构性零命中必须解释。
3. E2 保留 P2 已保存 Top-20 顺序（`use_saved_p2_order=true`、`clip_applied=true`、`clip_tie_reorder_applied=false`），clip 仅校验/敏感性；per-user CSV 只含可评估用户；另存 35,306 有画像用户描述统计。
4. E3 回退规则：`m<20` 采用“语义优先 + Popularity 补齐”；无画像整列 Popularity；强制六类分层，语义能力主子集为第 2 类。
5. 指标元数据：Precision `numerator=sum hits / denominator=N×K / denominator_kind=users_x_k`；Recall 宏平均 `numerator=sum(hits/P) / denominator=N / denominator_kind=users`；Diversity 输出 `n_u` 分布；Novelty 称“平滑热度权重”（固定分母 363,293）。
6. 基线只读重评 Popularity / LightGCN（不重训、不改阶段五文件），复现 8 项指标（容差 ≤1e-5）并输出逐用户基线 CSV（4 个 protocol）。
7. 内存阈值：轻量 0.35/0.20 GB；LightGCN 基线 0.80/0.35 GB、RSS >1.0 GB 停止；psutil 采样；基线独立进程。
8. E3b 与 E2 全目录探索性对照移出 P3 主流程（标注未执行、后续可选研究，未来协议 `full_catalog_exploratory`）。
9. 输出目录 `stage_semantic/p3/`；设计文档保留 `stage_semantic/` 根目录；不更新 P1/P2 manifest。
10. 验证集与测试集均报告（测试为主报告，验证为参考报告），不依据验证/测试结果调整任何规则。
11. 执行顺序固定为 P3-0 → P3-7（见 `p3_implementation_checklist.md` 第 5 节），每阶段完成后停止等待人工验收，不自动连续执行。

### 13.2 启动前剩余人工确认点

1. 确认本轮三份修订文档（`p3_evaluation_plan.md`、`p3_implementation_checklist.md`、`p3_metric_definitions.md`）与 `p3_document_revision_report.md`。
2. 确认可以进入 P3-0（仅建目录、写 `p3_config.json`、只读输入哈希校验，不进入 P3-1）。
3. P3-2 启动前另行确认当时系统可用内存 ≥0.80 GB（不足则先释放内存或仅做只读校验，不强行启动基线）。
4. 确认无其他与本方案冲突的额外要求。

---

## 14. 本轮停止条件

本轮（P3 文档修订阶段）到此为止：仅修订 `p3_evaluation_plan.md`、`p3_implementation_checklist.md`、`p3_metric_definitions.md` 并新增 `p3_document_revision_report.md`；未创建 `p3/` 目录与 `p3_config.json`，未编写/运行 P3 评估代码，未运行任何 P3 指标计算，未重训、未重新编码/生成 P1/P2 向量或推荐，未修改阶段一至阶段六及系统代码。等待人工确认后，下一条任务直接进入 P3-0，不再安排新一轮全面审查。
