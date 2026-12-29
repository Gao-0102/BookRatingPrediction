# P3 数据与评估协议审计报告（实施前只读检查）

> 状态：设计阶段只读审计；未运行 P3 指标、未修改任何既有文件。
> 审计对象：P1/P2 语义实验产物、P2 补充审计、阶段四/五数据划分、阶段五固定候选集、阶段五评估代码与结果、Popularity/LightGCN 实现与检查点。
> 配套文档：`p3_evaluation_plan.md`、`p3_metric_definitions.md`、`p3_implementation_checklist.md`。

---

## 1. 审计范围与方法

- **只读检查**：读取文件、字段、结构、哈希、代码实现与已保存结果；未重新训练、未重新编码、未重新生成 P1/P2 向量或推荐。
- **验证手段**：文件 SHA256 清单核对；字段与行数检查；集合比对（训练正样本、验证/测试、排除集、候选边界）；代码静态检查（指标实现、候选采样、Popularity 热度来源）；引用 P2 补充审计 54/54 项结果。
- **审计结论摘要**：既有数据与协议满足 P3 设计前提；发现 6 类需在 P3 实现中显式处理的差异/限制（见第 10 节），均不影响既有 P1/P2 正确性。

---

## 2. 文件清单与 SHA256

### 2.1 P1 / P2 语义实验关键产物

| 文件（相对 `项目代码/model_datasets/`） | 大小（bytes） | SHA256 |
|---|---:|---|
| `stage_semantic/embeddings/book_embeddings.npy` | 55,363,712 | `bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62` |
| `stage_semantic/mappings/book_embedding_mapping.csv` | 3,286,348 | `fbd65eb427b30c439956195fe2ca917d253fae5d5883365045ab561ccb47ee3c` |
| `stage_semantic/embeddings/user_semantic_embeddings.npy` | 54,230,144 | `48e9d3b74262fa1104397826c4952613fc19df11e2f9654eb13d0abfab0e0d2a` |
| `stage_semantic/mappings/user_semantic_mapping.csv` | 3,015,684 | `068eabea89a28a62ebd2f6a80d500ac01ec1251f0fb51f047b3a8e945aefbb3a` |
| `stage_semantic/predictions/semantic_recommendations_top20.csv` | 33,973,556 | `fd023a5dfab1f4d6f5e6b9521573b32eed70d06eb4f703ce73904d12d25b01bc` |
| `stage_semantic/results/semantic_eval_candidate_coverage.csv` | 637,143 | `73c5fb5884d197d2989c36b3b40a2f2d9207a4243a188eff4b9833ff28903761` |
| `stage_semantic/results/semantic_candidate_coverage.json` | 6,726 | `5112d1ac300312c8998533a698721fac1359d91e8a6e54eb889bddce790e61ae` |
| `stage_semantic/results/p2_metadata.json` | 18,669 | `5834b7fc389ee1de09ad23dd56d4ed35b5b86537d26bc8d11efa09d0e42d298b` |
| `stage_semantic/results/p2_manifest.json` | 5,854 | `3eb189c58c283de48c72f7e636106787e925b0b8615282950bcee29aaa9b5433` |
| `stage_semantic/results/file_manifest.json`（P1） | 6,707 | `88f0c7345e41f040eaeffe4cbb2b4056f73012a4f13ac0139e33db1087fad8e7` |
| `stage_semantic/results/p2_supplementary_audit.json` | 34,235 | `f22d5be70b5ff12410b95d576c99eab24bdba5376c6d5ae5173f18658a45abf7` |
| `stage_semantic/results/p2_supplementary_audit.md` | 9,990 | `3d67edf72c427b2041e4182c060d438d8ae6f5712554d6d56e56c332cbabd2e4` |

### 2.2 阶段四 / 阶段五数据、候选集与基线

| 文件（相对 `项目代码/model_datasets/`） | 大小（bytes） | SHA256 |
|---|---:|---|
| `stage4_ncf/mappings/book_id_map.json` | 11,515,132 | `47fa254a3eb51a371d53c1faf09c619235ec6891a183af767cf7044f7e7bfc07` |
| `stage4_ncf/mappings/user_id_map.json` | 1,188,647 | `188d6620c4578d7800c1489fe747a0b869d3cd84a07fc614a2a855c69524abc8` |
| `stage4_ncf/data/interactions_train.csv` | 5,604,112 | `9060572bdd3a425d0f87069b7050b03ad492687e50692da8ef1bc422f12bd00d` |
| `stage4_ncf/data/validation.csv` | 265,539 | `13a0c1849cdfdb308f588b3629faa844a753dedf7abc608a6cf22c9650376a49` |
| `stage4_ncf/data/test.csv` | 265,415 | `1aefd2a4d01277a3f873daaf4706cc7b269000f3e578e6cde200db7aa6ac509e` |
| `stage5_lightgcn/data/train_positive.csv` | 3,303,695 | `eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176` |
| `stage5_lightgcn/data/validation_positive.csv` | 80,506 | `f5e5015c266a0282aba9cf3bebfa8372c21195448b97cd8ed9c3afd7bc8f982a` |
| `stage5_lightgcn/data/test_positive.csv` | 80,477 | `84b5d3bf408f2d2a55501693350d0bfad7fe26303bc352232fe6545bd53802af` |
| `stage5_lightgcn/data/eval_candidates_validation.pkl` | 4,512,112 | `10924cae9124e6cdbe671247dd8de7776d53928ced84b2eee58f990f128e3018` |
| `stage5_lightgcn/data/eval_candidates_test.pkl` | 4,514,762 | `7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c` |
| `stage5_lightgcn/checkpoints/lightgcn_final.pt` | 36,510,057 | `787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea` |
| `stage5_lightgcn/reports/metrics_summary.json` | 8,259 | `4efcad8b15dca952a10b4ded2d45307c4dee2fae8f3d6ea265a7b22936b9cb66` |
| `stage5_lightgcn/predictions/test_top20_popularity.csv` | 2,022,466 | `a7cce7952df4e7b12302857e96b0f720b43e0b69beb0e5b51aad122327284119` |
| `stage5_lightgcn/predictions/test_top20_lightgcn.csv` | 3,542,306 | `bafba95024bbd0743ec979efd8af39a7a6e130493b79b71a096e38735b06e8e0` |

### 2.3 关键文件结构核对

- `book_embedding_mapping.csv` 字段：`embedding_index, bx_book_id, title_chars, author_chars, cleaned_text_chars, has_title, has_author, description_sha256`；36,044 行，`embedding_index` 0..36,043 连续，`bx_book_id` 唯一且按数值升序。
- `user_semantic_mapping.csv` 字段：`user_index, bx_user_id, semantic_profile_index, status, num_train_positive, num_semantic_positive_books, semantic_positive_ratio`；68,160 行；仅 `has_semantic_profile`（35,306 行）有 `semantic_profile_index`（0..35,305）。
- `semantic_recommendations_top20.csv` 字段：`user_index, bx_user_id, rank, bx_book_id, embedding_index, cosine_similarity, in_stage4_book_universe`；706,120 行，35,306 用户 × 20。
- `eval_candidates_{split}.pkl`：dict，key 为 `user_index`，value 为 `(pos_array, neg_array)`；`pos` 长度 1，`neg` 长度 99，`int64`；每用户 100 个候选互不重复。
- 阶段五 `metrics.py`：`KS=(10,20)`；`rank_user` 使用 `np.lexsort((cands, -scores))`（分数降序、`book_index` 升序）；实现 Recall/HitRate/NDCG/MRR，**不含 Precision/Coverage/Diversity/Novelty**。
- 阶段五 `sampler.py`：负样本池 = 全部图书索引 −（该用户训练集全部评分交互 ∪ 当前评估集合目标正样本）；`n_neg=99`；seed validation 42 / test 4242；负样本不足时记录用户（审计结果为 0 人不足）。
- 阶段五 `popularity.py`：热度计数来自 `train_positive`（rating ≥ 8）；冷图书 `counts.get(b,0)=0`；同分按 `book_index` 升序。

---

## 3. ID 空间与映射核查

| 命名空间 | 范围/规模 | 映射文件 | 说明 |
|---|---:|---|---|
| `bx_user_id`（Book-Crossing） | 68,160 唯一用户 | `user_id_map.json` ↔ `user_index` 0..68,159 | 平台 `platform_user_id` 为另一命名空间，P3 不使用、不关联 |
| `bx_book_id`（Book-Crossing） | 149,734 有评分图书 | `book_id_map.json` ↔ `model_book_index` 0..149,733 | `book_index` 顺序 **不等于** `bx_book_id` 数值顺序（如 index 2 ↔ bx 10） |
| P1 语义图书 | 36,044 有简介图书 | `book_embedding_mapping.csv` ↔ `embedding_index` 0..36,043 | `embedding_index` 按 `bx_book_id` 数值升序；`bx_book_id` 不重复 |
| P2 用户画像 | 35,306 有画像用户 | `user_semantic_mapping.csv` 的 `semantic_profile_index` | 只对 `has_semantic_profile` 行赋值 |

核查结果：
- 阶段四映射为双射：`book_index` 无重复、`user_index` 无重复；P2 已校验 `user_mapping_bx_user_id_matches_stage4` 通过。
- P2 补充审计验证：训练正样本 213,559 行与 `interactions_train.csv` 中 rating ≥ 8 的集合**完全相等**（双向差集 0、无重复对、最小评分 8）；验证/测试各 9,338 行与训练交互交集均为 0。
- P2 构建画像抽样 300 人（极端规模 + 随机）重算最大绝对差 0.0；Top-20 全部 706,120 条逐条检查排除集违规 0 条。
- 未发现 `bx_book_id` 与 `model_book_index` 混用或模糊匹配。

---

## 4. 数据划分与交互口径

来源：`stage4_ncf/data/split_manifest.json`、`stage5_lightgcn/reports/data_audit.json`、`leakage_check.json`。

- 划分策略：用户内留出（per-user holdout），seed 42；合格用户 9,338（训练交互 ≥5 条且满足拆分条件）；不合格用户 58,822 的全部交互进入训练集、不计入评估集合。
- 交互总量：训练 365,398；验证 9,338；测试 9,338。
- 正交互定义：显式评分 ≥ 8（沿用阶段四隐式视图口径，阈值 8；0 分与 1–7 分不作为正交互）。

| 集合 | 交互数 | 正交互数 | 正向用户数 | 正向图书数 | 重复 (u,b) 对 |
|---|---:|---:|---:|---:|---:|
| train | 365,398 | 213,559 | 47,020 | 95,591 | 0 |
| validation | 9,338 | 5,197 | 5,197 | 4,494 | 0 |
| test | 9,338 | 5,200 | 5,200 | 4,505 | 0 |

- 划分泄漏检查：train∩validation = 0，train∩test = 0，validation∩test = 0（正向 (u,b) 对）。
- 训练图：用户节点 47,020，图书节点 95,591，正向边 213,559；全量用户 68,160（冷用户 21,140），全量图书 149,734（冷图书 54,143）。
- 排除集：`interactions_train.csv` 中所有评分交互 365,398 条；其中映射到 P1 语义向量的 224,183 条（含评分 1–7 的交互，证明排除的是全部训练交互而非仅正样本）。
- 验证/测试正向交互中冷用户/冷图书分布（阶段五 `data_audit.json`，warm/cold 以训练集正向交互定义）：validation 冷用户正向 55 条、冷图书目标 1,415 条；test 冷用户正向 62 条、冷图书目标 1,391 条。其中 WarmUser+ColdItem 象限分别为 1,397 / 1,380，ColdUser+ColdItem 为 18 / 11。

---

## 5. 阶段五固定候选集与评估协议

- 协议：每用户 1 个目标正样本 + 99 个负样本 = 100 个候选；负样本从全部 149,734 本图书中排除该用户训练集全部评分交互及当前目标正样本后采样；seed validation 42、test 4242；候选集固定保存为 pkl。
- 候选规模：validation 5,197 用户 × 100 = 519,700 槽位；test 5,200 用户 × 100 = 520,000 槽位；负样本不足用户 0；多正样本用户 0（每用户恰好 1 个目标正样本）。
- 候选文件哈希（P2 补充审计与当前一致）：validation `10924cae…3018`；test `7fa60511…136c`。
- warm/cold 用户（阶段五主指标口径）：validation warm 5,142 / cold 55；test warm 5,138 / cold 62；cold 用户不进入主指标，单独用 Popularity 回退统计（测试 62 人 R@20 0.693548 / NDCG@20 0.459128）。
- 阶段五 `evaluator.py` 对所有模型共用同一 `cand` 对象与 `rank_user`；冷图书保留在候选中，embedding 模型给常数 0 分（明确回退，不删除候选）。
- 候选一致性审计（`audit_extension/candidate_consistency_audit.json`）：四模型用户集合相同（5,138）；Top-20 均为候选子集、无重复、不含训练交互/排除目标；重算指标与保存值最大差 0.0。
- P2 仅统计了固定候选的语义覆盖（未计算排序指标、未改候选集）：验证语义槽位 118,906/519,700（22.8797%），测试 118,653/520,000（22.8179%）；目标正样本有语义向量 3,513/5,197 与 3,517/5,200；语义候选 <20 本用户 1,056/5,197 与 1,122/5,200（含 cold 用户）。

---

## 6. 阶段五基线结果（引用，不重训）

来自 `stage5_lightgcn/reports/metrics_summary.json`（运行环境：Python 3.13.14，torch 2.16.0+cpu，numpy 2.5.5，device=cpu；当前 P3 环境为 Python 3.11.3，torch 2.11.0+cu126，numpy 2.2.6 —— 重评时需先做一致性验证）。

### 6.1 测试集（全体 warm 5,138，固定 100 候选）

| 模型 | Recall@10 | Recall@20 | NDCG@10 | NDCG@20 | HitRate@10 | HitRate@20 | MRR@20 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Popularity | 0.524912 | 0.608797 | 0.358614 | 0.379876 | 0.524912 | 0.608797 | 0.312160 |
| LightGCN | 0.517127 | 0.594200 | 0.385772 | 0.405316 | 0.517127 | 0.594200 | 0.349689 |
| ItemKNN（参考） | 0.192877 | 0.295251 | 0.129800 | 0.155429 | 0.192877 | 0.295251 | 0.117638 |
| BPR-MF（参考） | 0.324056 | 0.413001 | 0.221677 | 0.243977 | 0.324056 | 0.413001 | 0.196029 |

### 6.2 验证集（全体 warm 5,142，固定 100 候选）

| 模型 | Recall@10 | Recall@20 | NDCG@10 | NDCG@20 | HitRate@10 | HitRate@20 | MRR@20 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Popularity | 0.525671 | 0.601517 | 0.363515 | 0.382681 | 0.525671 | 0.601517 | 0.318078 |
| LightGCN | 0.516725 | 0.590237 | 0.390981 | 0.409589 | 0.516725 | 0.590237 | 0.356544 |
| ItemKNN（参考） | 0.190587 | 0.290548 | 0.127132 | 0.152155 | 0.190587 | 0.290548 | 0.114882 |
| BPR-MF（参考） | 0.327694 | 0.420848 | 0.222824 | 0.246225 | 0.327694 | 0.420848 | 0.196605 |

- 阶段五未保存 Precision@10/20、Catalog Coverage、Intra-list Diversity、Novelty；P3 不得把新指标与“旧值”比较。
- 阶段五选模/早停只使用验证集 NDCG@20；测试集只做一次最终评估；P3 不涉及选模/调参，测试集只用于预先固定口径下的评估。

---

## 7. P1 / P2 语义产物与审计结论

### 7.1 P1 编码

- 模型：`sentence-transformers/all-MiniLM-L6-v2`，commit `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`；transformers 5.8.0 手写 masked mean pooling + L2；384 维 float32；batch 16；36,044/36,044 全部编码；截断 5,882 本（16.32%，max_seq_length=256）。
- 一致性：P1 报告 28/28 项通过；向量无 NaN/Inf/零向量，范数偏差 ≤1.2e-7。

### 7.2 P2 画像与 Top-20

- 画像：35,306 用户有有效语义画像（warm 覆盖 75.0872%，全用户 51.7987%）；warm 无画像 11,714；cold 21,140；画像图书数 min 1 / median 1 / mean 3.8142 / max 2,348。
- Top-20：35,306 用户 × 20 = 706,120 条；语义候选全集 36,044；排除训练全部评分语义交互 224,183 条；可用候选 min 31,895 / median 36,042 / max 36,043；成功率 100%，无短列表；GPU batch 128，计算 5.806 秒，峰值显存 0.232GB。
- 画像规模分组（全量 35,306）：1 本 21,579（61.12%）；2–5 本 9,867（27.95%）；6–20 本 2,812（7.96%）；21–50 本 728（2.06%）；51+ 本 320（0.91%）。推荐相似度均值随规模上升（0.5399 → 0.6632）。
- 数值：706,120 条中 925 条（0.1310%）cosine > 1，分布 714 名用户；其中 189 名用户有 ≥2 条 >1（最大 3 条）；最大 1.0000007153，超出 7.15e-07 ≈ 6 ULP；float64 重算最大 1.0000001417，未超向量范数舍入上限 1.0000002187；相邻名次无 >1e-6 逆序。属 float32/归一化舍入，P3 评估时 clip(-1,1)。
- 数据隔离：`train_positive.csv` 213,559 行与 `interactions_train.csv` rating≥8 集合完全相等；验证/测试未参与画像构建（静态检查 + 抽样重算）；Top-20 排除集 224,183 条，706,120 条推荐违规 0 条；P1 manifest 31 文件与 P2 manifest 23 文件哈希均未变。
- 候选边界：A=36,044；B=149,734；C_val=145,093；C_test=144,951；C=149,589；A∩B=33,535；A−B=2,509；A∩C=33,507；A−C=2,537（2,509 + 28）；C−A=116,082；C−B=0；B−C=145。2,509 本中 2,139 本进入过 Top-20（29,112 行，4.1228%）；Top-20 共覆盖 32,950 本不同图书（阶段四集合外 2,139 本）。

---

## 8. P3 评估用户子集精确人数（只读统计）

来源：`stage_semantic/results/semantic_eval_candidate_coverage.csv`（10,397 行 = 5,197 + 5,200）与 `user_semantic_mapping.csv` 关联。

| 指标/子集 | 验证集 | 测试集 |
|---|---:|---:|
| 候选集总用户 | 5,197 | 5,200 |
| warm 用户 | 5,142 | 5,138 |
| cold 用户（无训练正样本） | 55 | 62 |
| warm 有语义画像（S2） | 4,932 | 4,924 |
| warm 无语义画像 | 210 | 214 |
| warm 目标正样本有语义（S3） | 3,475 | 3,471 |
| 有画像且目标有语义（S4，可评估） | **3,414** | **3,392** |
| 有画像但目标无语义 | 1,518 | 1,532 |
| 无画像但目标有语义 | 61 | 79 |
| 无画像且目标无语义 | 149 | 135 |
| warm 语义候选 <20 本 | 1,045 | 1,111 |
| 有画像语义候选 <20 本 | 989 | 1,063 |
| S4 中语义候选 <20 本（短列表） | 591 | 662 |
| S4 中语义候选 ≥20 本 | 2,823 | 2,730 |
| S4 语义候选数 min / median / mean / max | 11 / 23 / 23.292 / 40 | 10 / 23 / 23.107 / 39 |
| 有画像语义候选数 min / median / mean / max | 9 / 23 / 22.899 / 40 | 9 / 23 / 22.818 / 39 |
| 全部候选用户中目标正样本有语义（含 cold） | 3,513 | 3,517 |

核对：测试集 3,392 + 1,532 + 214 + 62 = 5,200；验证集 3,414 + 1,518 + 210 + 55 = 5,197。E2 排除原因优先级为 `cold_no_train_positive` → `no_semantic_profile` → `target_positive_not_semantic`。

### 8.1 画像规模分组人数（验证 / 测试）

| 分组 | 验证 S2 有画像 | 验证 S4 可评估 | 测试 S2 有画像 | 测试 S4 可评估 |
|---|---:|---:|---:|---:|
| 1 本 | 432 | 229 | 439 | 213 |
| 2–5 本 | 1,993 | 1,382 | 1,967 | 1,368 |
| 6–20 本 | 1,782 | 1,270 | 1,796 | 1,288 |
| 21–50 本 | 488 | 359 | 502 | 365 |
| 51+ 本 | 237 | 174 | 220 | 158 |
| 合计 | 4,932 | 3,414 | 4,924 | 3,392 |

---

## 9. 与阶段五评估代码的逐项核对结论

1. **候选采样**：`sampler.build_candidates` 排除训练全交互 + 目标正样本，固定 seed；`eval_candidates_*.pkl` 与 `metrics_summary.json` 的候选统计一致；P2 未修改候选文件（哈希一致）。
2. **排序与指标**：`metrics.rank_user` 使用 `np.lexsort((cands, -scores))`；二元相关性；NDCG 的 IDCG 为前 `min(P,k)` 个理想位置；Recall/HR/NDCG/MRR 可直接沿用公式。**缺少 Precision**（阶段五 `rank_user` 只输出 Recall/HitRate/NDCG/MRR）。
3. **Popularity**：`Popularity(train_pos)` 仅统计 `train_positive`；`counts.get(b,0)` 对冷图书给 0 分；同分由 `lexsort` 的 `book_index` 升序决定。
4. **LightGCN 评分**：`torch_score_fn` 对图外图书（`i_loc` 缺失）给常数 0 分；最终 checkpoint 为 `lightgcn_final.pt`（35MB，测试集一次性评估使用）；重评时需以 `train_positive.csv` 重建图并加载 checkpoint，先复现阶段五指标再用于子集对照。
5. **冷用户**：阶段五主指标只评估 warm 用户，cold 用户单独用 Popularity 回退统计；P3 沿用该边界，E3 的 cold 用户单独报告。

---

## 10. 已识别差异、限制与 P3 处理要求

| 编号 | 发现 | 影响 | P3 处理要求 |
|---|---|---|---|
| F1 | 阶段五指标实现无 Precision/Coverage/Diversity/Novelty | 无法引用旧值比较 | 在 `p3_metric_definitions.md` 预定义；基线需同口径重评后比较 |
| F2 | 同分规则不同：阶段五 `book_index` 升序，P2 语义 `bx_book_id` 数值升序；两者顺序不等价 | 并列分数处排名可能不同 | 各自沿用原生规则并披露；对 0 分尾部、clip 并列做敏感性统计 |
| F3 | P2 中 925 条 cosine > 1（714 用户；189 用户有 ≥2 条 >1） | clip 后可能出现并列 1.0 | 评估内存中 `clip(-1,1)`；不覆盖 P2 文件；对已保存 Top-20 内部并列按规则重排并报告受影响人数 |
| F4 | 候选宇宙不一致：固定 100 候选 ⊆ 阶段四 149,734；语义目录 36,044 含 2,509 本阶段四集合外图书（Top-20 中 4.1228% 行、2,139 本）；A∩C=33,507，28 本语义图书从未进入固定候选 | 跨口径直接排名不公平 | E1/E3 固定 100 与 E2 全语义目录分表；2,509 本处理与交集/差集写入报告；不得改阶段五候选集 |
| F5 | 固定 100 中无语义候选占约 77.2%（116,082/149,589 并集），且 1,532 名有画像测试用户目标无语义 | 语义指标只能在可评估子集计算 | E1-A 语义子集排序；E1-B 未评分尾部单独标注；所有排除原因保留计数；不与全体 warm 指标直接比较 |
| F6 | 宿主机可用内存低（历史最低 0.12GB，当前约 0.6–1.1GB）；阶段五基线运行环境为 Python 3.13 + torch CPU，当前为 Python 3.11 + torch 2.11.0+cu126 | 大对象/并行易内存压力；重评可能有版本舍入差异 | 单进程、mmap、分批、采样内存、阈值中止；基线重评先复现阶段五指标（容差建议 ≤1e-5）再使用 |
| F7 | 11,714 名 warm 用户无语义画像、21,140 名 cold 用户（测试 214/62、验证 210/55） | 纯语义模型无法覆盖全部评估用户 | 保留计数；E3 显式 Popularity 回退并单独报告；不得伪造向量 |
| F8 | P2 全量 Top-20 覆盖 35,306 用户，但验证/测试候选集中可评估分别仅 3,414/3,392 | 易误把全量描述统计当评估结果 | 评估指标限定在候选集 `evaluable` 用户；全量 35,306 仅作描述统计并分开标注 |
| F9 | 单书画像用户占 61.12%，且各组推荐相似度差异明显（0.5399→0.6632） | 结论可能被稀疏画像主导 | 按 5 组分组报告，并给出全体可评估汇总 |
| F10 | 阶段五固定候选 pkl 与 P2 Top-20 均为已验收固定产物 | 任何重采样/修改都会破坏可比性 | 只读加载；运行前后哈希校验；P3 新产物写入 `stage_semantic/p3/` |

---

## 11. 审计结论

- 既有数据划分、ID 映射、固定候选集、训练正样本口径、排除集与 P1/P2 语义产物**通过 P3 实施前只读审计**；P2 补充审计 54/54 项通过，P1/P2 清单哈希未变，阶段五候选文件哈希未变。
- 所有 P3 设计所需的用户子集人数、候选边界、基线参考值均已从现有文件核实并可复现（测试 5,200 用户拆分：3,392 可评估 + 1,532 目标无语义 + 214 无画像 + 62 cold；验证 5,197：3,414 + 1,518 + 210 + 55）。
- 结论：**在落实第 10 节 F1–F10 的处理要求并完成 `p3_evaluation_plan.md` 第 13 节人工确认后，可进入 P3 代码实现与正式评估**。
- 本轮仅新增四份设计/审计文档，未运行 P3 指标实验，未修改任何 P1/P2 或阶段一至阶段六文件。
