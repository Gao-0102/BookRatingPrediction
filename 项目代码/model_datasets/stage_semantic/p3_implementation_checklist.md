# P3 评估实施清单（代码实现与运行检查）（修订版 v2）

> 状态：**实现计划（2026-12-28 修订版 v2），尚未编写/运行 P3 评估代码，尚未创建 `stage_semantic/p3/` 目录与 `p3_config.json`**。已纳入 M1–M7、S1–S8 修订与 `p3_evaluation_plan.md`（v2）的冻结规则。
> 关联文档：`p3_evaluation_plan.md`、`p3_metric_definitions.md`、`p3_data_protocol_audit.md`、`p3_document_revision_report.md`。
> 执行原则：按 P3-0 → P3-7 顺序逐阶段实施，**每个阶段完成后停止，等待人工验收，不得自动连续执行后续阶段**；后续阶段只能使用前面已验收的产物；任何阶段不得覆盖历史阶段产物。

---

## 1. 实施目标与范围

- 实现三个评估实验：E1（固定 100 候选语义评估，含 E1-A 主口径与 E1-B 补充口径）、E2（全语义目录 36,044 评估）、E3（Popularity 回退完整策略）。
- 实现阶段五 Popularity / LightGCN 的**只读重评**模块，用于同用户/同候选的公平对照（不重训、不改阶段五文件），并输出逐用户基线结果。
- 实现画像规模分组、Diversity / Novelty 等补充指标、独立校验、元数据与 SHA256 清单、最终 P3 报告。
- **本轮 P3 主流程不执行** E3b（36,044 全目录完整策略）与 E2 全目录探索性基线对照（M6）：2,509 本阶段四外语义图书无统一 `book_index`，无法与现有基线公平比较；标注为未执行、后续可选研究，未来如实施须单独定义 `protocol=full_catalog_exploratory`。
- 不修改：P1/P2 文件、阶段一至阶段六、系统代码、数据库、API、前端、Docker、Kafka、HDFS、cinelab；不安装/升级依赖；不重新下载模型；不重新编码向量；不重训模型。

---

## 2. 目录与文件规划

所有运行产物写入新目录 `项目代码/model_datasets/stage_semantic/p3/`，与 P1/P2 物理隔离；不更新 `results/file_manifest.json` 与 `results/p2_manifest.json`（保留为 P1/P2 历史清单），单独生成 `p3/results/p3_manifest.json`。

```
stage_semantic/p3/
├── configs/
│   └── p3_config.json                          # 全部规则/阈值/路径/指标参数/预期快照（预注册，P3-0 创建）
├── scripts/
│   ├── p3_common.py                            # 加载、映射、clip、排序、指标、用户子集、分层、内存保护、哈希
│   ├── p3_metric_selftest.py                   # 指标单元测试 + 阶段五 rank_user 对照 + 机械边界自检
│   ├── p3_baseline_reeval.py                   # Popularity / LightGCN 只读重评 + 逐用户基线
│   ├── p3_e1_fixed100.py                       # E1-A / E1-B
│   ├── p3_e2_fullcatalog.py                    # E2（保留 P2 顺序）
│   ├── p3_e3_fallback.py                       # E3（固定 100；不含 E3b）
│   ├── p3_group_metrics.py                     # 画像规模分组、无画像/cold 汇总、Diversity n_u 分布
│   ├── p3_validate.py                          # 独立校验（不依赖主流程中间变量与同一套指标实现）
│   └── p3_finalize.py                          # metadata + manifest + 报告
├── predictions/
│   ├── e1a_semantic_subset_rankings_validation.csv   # 每可评估用户全部 m 条
│   ├── e1a_semantic_subset_rankings_test.csv
│   ├── e1b_full100_tail_rankings_validation.csv      # 每 S2 用户全部 100 条
│   ├── e1b_full100_tail_rankings_test.csv
│   ├── e3_strategy_top20_validation.csv              # Top-20
│   └── e3_strategy_top20_test.csv
├── results/
│   ├── p3_input_hash_check.json
│   ├── p3_e1_results.json
│   ├── p3_e1_per_user_validation.csv / _test.csv
│   ├── p3_e2_results.json
│   ├── p3_e2_per_user_validation.csv / _test.csv
│   ├── p3_e2_descriptive_all_profiles.json           # 35,306 有画像用户描述统计
│   ├── p3_e3_results.json
│   ├── p3_e3_per_user_validation.csv / _test.csv
│   ├── p3_baseline_reeval.json
│   ├── p3_baseline_per_user_validation.csv           # 逐用户基线（4 个 protocol）
│   ├── p3_baseline_per_user_test.csv
│   ├── p3_group_results.json
│   ├── p3_validation_report.json
│   ├── p3_metadata.json
│   └── p3_manifest.json
├── reports/
│   └── p3_evaluation_report.md
└── logs/
```

规则：所有脚本对已存在输出文件默认拒绝写入（`OUTPUT_EXISTS` 退出），先写 `.tmp` 再原子重命名；禁止覆盖 P1/P2 文件。

---

## 3. 模块职责与接口

### 3.1 `p3_common.py`

- **加载器**：
  - `load_p1_book_mapping()` → `bx_to_emb`, `emb_to_bx`, 校验 36,044 行、连续、唯一。
  - `load_stage4_maps()` → `idx_to_bx`, `user_idx_to_bx_user`, `stage4_bx_set`。
  - `load_user_semantic_mapping()` → 68,160 用户状态、`profile_index`、`num_semantic_positive_books`。
  - `load_candidates(split)` → 原样加载 pkl，校验用户数（快照 5,197/5,200）、每用户 `len(pos)=1`、`len(neg)=99`、无重复、候选均在阶段四 book 集合。
  - `load_vectors()` → `np.load(..., mmap_mode="r")`，不一次性复制全量到内存。
- **评分与排序**：
  - `semantic_scores(user_vec, book_vecs)` → `clip(dot, -1, 1)`（float32/float64 明确选择并记录）。
  - `order_semantic(cands_bx, scores)` → `np.lexsort((bx_book_id_numeric, -score))`。
  - `order_baseline(cands_book_index, scores)` → `np.lexsort((book_index, -score))`。
  - `order_unscored_tail(...)` → 语义块 + 尾部 `bx_book_id` 升序。
  - `order_e3(...)` → 语义块 + Popularity 补齐块（`book_index` 升序同分）。
  - `e2_use_saved_order(...)` → 直接读取 P2 已保存顺序；clip 仅用于校验与敏感性字段，**不提供重排接口**（M1）。
- **用户子集与分层**（运行时从数据重新计算，快照数字只作核对）：
  - `classify_user(u, split)` 按固定优先级返回状态；
  - `subset_masks()` 输出 S1–S5、`S4_m_ge_20` 掩码；
  - `e1b_layers()` 输出目标语义 × `m<20/m≥20` 四类；
  - `e3_layers()` 输出六类；
  - `verify_expected_snapshot(actual, expected)`：与配置 `expected_snapshot` 比对；不一致返回失败并**停止相关评估**，不得强行通过。
- **指标函数**（全部返回 `value/numerator/denominator/denominator_kind/users` 等，恒满足 `value == numerator/denominator`）：
  - `recall_at_k`：numerator=sum(hits/P)，denominator=N，kind=`users`
  - `hitrate_at_k`：numerator=命中用户数，denominator=N，kind=`users`
  - `precision_at_k`：numerator=总命中数，denominator=N×K，kind=`users_x_k`（可选 `sum_user_precision` 单独字段）
  - `ndcg_at_k`：numerator=sum(NDCG_u)，denominator=N，kind=`users`
  - `mrr_at_k`：numerator=sum(RR_u)，denominator=N，kind=`users`
  - `catalog_coverage`：numerator=并集不同图书数，denominator=目录大小，kind=`catalog_size`
  - `intra_list_diversity`：numerator=sum(Diversity_u)，denominator=可计算用户数，kind=`computable_users`，并输出 `n_u` 的 min/median/mean/max 与 `not_computable_users`
  - `novelty`：numerator=sum(Novelty_u)，denominator=N，kind=`users`，权重 `w_b=(c_b+1)/363293`（平滑热度权重）
- **内存保护（M5/S8）**：
  - `ram_available_gb()` → `psutil.virtual_memory().available / 1024**3`；
  - `rss_gb()` → `psutil.Process().memory_info().rss / 1024**3`（**不使用 `resource` 模块**）；
  - `MemoryGuard(profile)`：轻量任务启动前 ≥0.35 GB、运行中 <0.20 GB 中止；LightGCN 基线启动前 ≥0.80 GB、运行中 <0.35 GB 中止、RSS >1.0 GB 记录并停止；后台线程每 0.5–1 秒采样并写入日志。
- **工具**：`sha256_file`, `assert_unchanged(manifest)`（P1/P2 manifest 哈希核对）, `gpu_state()`。

### 3.2 `p3_metric_selftest.py`

必须实现的测试（全部通过后才允许运行正式评估）：

1. 完美排序：`NDCG@10=1`、`Recall@10=1`、`HR@10=1`、`Precision@10=0.1`（K=10 单正样本）。
2. 最差排序：`NDCG=0`、`Recall=0`、`HR=0`、`MRR=0`。
3. 多正样本（P=2）：`Recall` 宏平均正确（`numerator=sum(hits/P)`、`denominator=N`），`NDCG` 与阶段五公式一致（`0 < NDCG < 1`）；确认 `sum(hits)/sum(P)` 与宏平均的差异被正确处理。
4. 短列表：`m=12`、命中第 1 名 → `Precision@20=0.05`，`NDCG@20=1.0`；未命中 → 0；确认 Precision `numerator=1, denominator=20, denominator_kind=users_x_k`。
5. 同分：同分候选按声明规则稳定排序（语义 `bx_book_id` 升序；基线 `book_index` 升序），重复运行结果一致；E2 保存顺序不被修改。
6. clip：`1.0000007 → 1.0`、`-1.0000002 → -1.0`；clip 前后非并列排序不变；E2 路径确认 `clip_tie_reorder_applied=false` 且输入顺序原样输出。
7. 与阶段五 `evaluation.metrics.rank_user` 随机合成用例对照（1000 组，8 项指标 Recall/HR/NDCG/MRR @10/20 差值 ≤1e-12）。
8. 单正样本恒等式自检：`HitRate@K == Recall@K`、`Precision@K == HitRate@K/K`；且所有指标 `value == numerator/denominator`。
9. 补充指标手算样例：小集合上手工验证 Coverage、Diversity（含 `n_u<2` 不可计算用户、`n_u` 分布字段）、Novelty（含 `c_b=0` 平滑项、权重命名）。
10. 输入哈希自检：P1 manifest 31 文件、P2 manifest 23 文件、候选 pkl 哈希与审计一致。
11. 机械边界自检：`m<20` 且目标在列表内 → R@20=1、HR@20=1、Precision@20=0.05；`m>=20` 且目标不在 Top-20 → 排序指标 0。
12. 内存工具自检：`ram_available_gb()`、`rss_gb()` 返回正数，确认不依赖 `resource` 模块。

### 3.3 `p3_baseline_reeval.py`（P3-2）

- 输入：`train_positive.csv`、`stage4_ncf/mappings/*`、`eval_candidates_*.pkl`、`checkpoints/lightgcn_final.pt`、`reports/metrics_summary.json`。
- 独立进程运行，启动前检查可用内存 ≥0.80 GB，运行中 <0.35 GB 中止，RSS >1.0 GB 记录并停止。
- 实现：
  - Popularity：`Counter(train_positive book_index)`；`score_fn(u,cands)` 返回计数（0 热度为 0）；同分 `book_index` 升序。
  - LightGCN：复用阶段五 `graph_builder` / `models/lightgcn.py`（只读 import，不修改源文件）重建图与邻接，`torch.load(..., weights_only=True)` 加载 `lightgcn_final.pt`，`torch.inference_mode()` / `torch.no_grad()`、`torch.set_num_threads(1)`，`propagate()` 得到嵌入；对候选打分（图外图书常数 0）；构图后释放不再需要的大对象并 `gc.collect()`。
  - **先验证（S7）**：全体 warm + 完整 100 候选上复现阶段五保存的 8 项指标（Recall/HR/NDCG/MRR @10/20），逐项输出 `saved / recomputed / abs_diff`，最大绝对差 ≤1e-5（实测预期 0.0，记录 `actual_max_abs_diff`）；同时核对每用户候选数 100 与逐用户结果；超差则停止并输出差异明细，不进入后续对比。
  - 再在以下用户集合/候选协议上重评并输出逐用户与汇总（M4）：
    - `full100_warm`：全体 warm 用户 + 完整 100 候选（复现阶段五指标）；
    - `e1a_semantic_subset_s4`：S4 用户 + 每用户语义候选子集（`m` 本）；主比较另取其中 `S4_m_ge_20`；
    - `e1b_full100_s2`：S2 用户 + 完整 100 候选；
    - `e3_full100_warm`：全体 warm 用户 + 完整 100 候选（供 E3 配对差值）。
- 输出：
  - `results/p3_baseline_reeval.json`：`reproduce_check`（8 项指标 saved/recomputed/abs_diff/max_abs_diff/pass、per_user_check、candidate_count_check）、各 protocol 的汇总指标（含 `numerator/denominator/denominator_kind/users/positives`）、用户集合与候选协议说明、内存与耗时记录。
  - `results/p3_baseline_per_user_{validation,test}.csv`：字段至少包含
    `split, user_index, protocol, user_subset, candidate_count, Recall@10, Recall@20, NDCG@10, NDCG@20, Precision@10, Precision@20, HitRate@10, HitRate@20, MRR@10, MRR@20, target_rank, target_is_cold_item`；
    至少覆盖 `full100_warm`、`e1a_semantic_subset_s4`、`e1b_full100_s2`、`e3_full100_warm` 四个 protocol（`target_rank` 未命中记空或明确 sentinel；`target_is_cold_item` 按阶段五图内/图外标记）。
- 注意：该模块内存需求最高；不得读取验证/测试交互（除评估用候选 pkl 中的目标正样本）；运行中记录峰值 RSS 与可用内存最低值。

### 3.4 `p3_e1_fixed100.py`（P3-3）

- 读取固定候选 pkl、P1/P2 向量与映射、用户状态、配置中的分层规则与预期快照。
- E1-A：
  - 对每个 split（validation、test）与每个 warm 用户：筛出 100 候选中在 P1 映射中的候选（`m` 个），记录 `m`、`m<20`；若有画像且目标在语义子集 → 计算余弦、clip、排序；输出逐用户：`user_index, bx_user_id, status, m, target_bx_book_id, target_rank_or_null, hit@10, hit@20, ndcg@10/20, recall@10/20, precision@10/20, hr@10/20, mrr@10/20`；无画像/目标无语义用户输出状态行（指标空）。
  - 汇总 S1–S5、`S4_m_ge_20`，每个子集输出总用户、可评估、排除构成、每指标 value/numerator/denominator/denominator_kind/users/positives。
  - **主表**：`S4_m_ge_20`；**补充表**：S4 整体（附保底比例）；**单独表**：S5（m<20，仅名次类指标 + 机械值标注）；S1/S2/S3 仅作覆盖与排除说明，结果 JSON 标注 `metrics_same_evaluable_set=true`。
  - 强制校验：S5 恒等式（R@20=1.0、HR@20=1.0、Precision@20=0.05）、S4 R@20 下界、各子集人数与快照一致；不一致报告并停止。
  - 写出 `e1a_semantic_subset_rankings_{split}.csv`（**全部 m 条**，含 rank/score/book id，S1）与 `p3_e1_results.json` 的 `E1A` 节。
- E1-B：
  - 对 S2 用户构造 100 候选排序（语义块 + 未评分尾部），**输出全部 100 条**（S1）；细分为四类（目标有/无语义 × m<20/≥20）。
  - 主语义表：目标有语义 S4（非退化取第 2 类）；目标无语义用户仅 `tail_protocol_only` 诊断；第 4 类（目标无语义、m≥20）Top-20 结构性零命中必须标注与校验。
  - 强制校验：四类人数与快照一致；第 4 类排序指标全 0；第 1 类 R@20/HR@20/Precision@20 恒等式；S2 整体 R@20 上界。
  - 输出 `e1b_full100_tail_rankings_{split}.csv` 与 `E1B` 节；字段强制 `protocol: semantic_plus_unscored_tail`、`is_pure_semantic: false`，含 `tail_rank`、`in_unscored_tail`。
- 检查：候选数 100、无重复、排序确定性、clip 应用、无训练交互出现在推荐中（固定候选已排除，仍复核）。

### 3.5 `p3_e2_fullcatalog.py`（P3-4）

- 输入：`semantic_recommendations_top20.csv`、P1/P2 映射、`semantic_eval_candidate_coverage.csv`、`user_semantic_mapping.csv`、`train_positive.csv`、`interactions_train.csv`、`eval_candidates_{split}.pkl`（仅用于确定 split 用户集合与目标正样本）。
- 步骤：
  1. 确定各 split 的候选用户（快照 5,197/5,200）、目标正样本（来自 pkl `pos[0]`），按优先级分类（快照 3,392/3,414 可评估）；与快照核对，不一致报告并停止。
  2. 对可评估用户：验证目标在 36,044 语义目录且不在用户训练语义交互排除集；读取 P2 Top-20（20 行，无重复、无训练交互、`bx_book_id` 映射一致）；**直接使用 P2 已保存顺序**（`use_saved_p2_order=true`）；对 `cosine_similarity` 做内存 `clip(-1,1)` 仅用于校验（`clip_applied=true`、`clip_tie_reorder_applied=false`），统计并列与敏感性写入 `clip_tie_sensitivity`（运行时计算，快照仅作核对），**不重排、不生成替代文件**；定位目标名次（1..20 或未命中）。
  3. 计算排序指标（K=10/20）及分子/分母/denominator_kind；补充指标：
     - Coverage@20：可评估用户 Top-20 并集 / 36,044；另输出全量 35,306 有画像用户描述值（写入 `p3_e2_descriptive_all_profiles.json`，不混入评估指标）。
     - Diversity@20：每用户 20 条 P1 向量两两余弦（clip 到 [-1,1]），分批 512 用户；输出均值、`n_u` 分布（min/median/mean/max）与 `not_computable_users`（此处应为 0）。
     - Novelty@20：按 `p3_metric_definitions.md` 平滑热度权重公式（分母 363,293），`c_b` 来自 `train_positive.csv`。
  4. 输出 `p3_e2_results.json`（含排除计数表、clip/顺序元数据）与 `p3_e2_per_user_{split}.csv`（**只含可评估用户**，带 `status` 字段，S2）；另输出 `p3_e2_descriptive_all_profiles.json`（35,306 有画像用户描述统计）。
- 注意：不重新生成 P2 推荐；只读 P2 CSV；不把 E2 与阶段五固定候选指标混表；不执行全目录探索性基线对照（M6）。

### 3.6 `p3_e3_fallback.py`（P3-5）

- 输入：固定候选 pkl、P1/P2 向量与映射、`user_semantic_mapping.csv`、`train_positive.csv`。
- Popularity 热度：`c_b` 由 `train_positive.csv` 的 `book_index` 计数（仅 rating≥8，213,559 条）；禁止读取验证/测试。
- 对每个 split 每名候选用户构造 Top-20 与完整排序：
  - `has_semantic_profile & m>=20`：语义块（clip 余弦降序、`bx_book_id` 升序）→ 前 20 全语义；
  - `has_semantic_profile & m<20`：语义块 `m` 条 + Popularity 补齐 `20−m` 条（`book_index` 升序同分）；
  - `no_semantic_profile`（warm）：全部按 Popularity（`book_index` 升序同分）；
  - cold：Popularity，单独统计。
- 输出：
  - `e3_strategy_top20_{split}.csv`：`user_index, bx_user_id, rank, book_index, bx_book_id, source(semantic|popularity_fill|popularity_fallback), semantic_score, popularity_count, status, m, layer`（Top-20 即可，S1）。
  - `p3_e3_results.json`：分口径（E3-warm 全部 5,138/5,142；E3-profile 4,924/4,932；E3-fallback-only 214/210；cold 62/55；**六类分层强制输出**，语义能力主子集为第 2 类）指标与构成计数；与 Popularity、LightGCN 的逐用户配对差值（同用户同候选，使用 P3-2 已验收的逐用户基线 CSV）；自检“无画像用户 E3 与 Popularity 排序逐用户一致”。
  - 强制校验：六类人数与快照一致；第 4 类排序指标全 0；第 1 类 R@20/HR@20/Precision@20 恒等式；E3-warm R@20 上界；不一致报告并停止。
- **不实现/不执行 E3b**（M6）：`p3_config.json` 中 `E3b_enabled=false`；报告中列入“未执行/后续可选研究”。
- 强制标签：`is_pure_semantic: false`、`fallback_rule: "semantic_priority_plus_popularity_fill"`。

### 3.7 `p3_group_metrics.py`（P3-6）

- 按 5 组（1、2–5、6–20、21–50、51+）汇总 E1-A（`S4_m_ge_20` 主表 + S4 补充）、E1-B（S2/S4 适用）、E2（S4）、E3（S2/S4/六类适用）的指标与用户数、覆盖率；同时输出无画像 warm（快照 214/210）与 cold（62/55）的单独统计。
- 核对分组人数与 `p3_data_protocol_audit.md` 第 8.1 节及配置 `expected_snapshot` 一致（快照测试 S2 439/1967/1796/502/220，S4 213/1368/1288/365/158；验证 S2 432/1993/1782/488/237，S4 229/1382/1270/359/174）；不一致报告并停止。
- 汇总补充指标：Coverage、Diversity（输出 `n_u` 的 min/median/mean/max 与 `not_computable_users`；E1-A 按 `m<20`/`m≥20` 分组；E3 fallback-only/cold 按实际 `n_u`）、Novelty（平滑热度权重）。
- 输出 `results/p3_group_results.json`；不执行任何探索性全目录对照。

### 3.8 `p3_validate.py`（P3-7）

独立于主流程，只读取已生成结果、逐用户 CSV 与原始输入，逐项校验（详见第 7 节），输出 `results/p3_validation_report.json`；任一失败则整体不通过并打印失败项。

- **独立核对原则**：不能完全复用实验代码内部的同一套计算逻辑。`p3_validate.py` 应使用独立实现路径（例如基于逐用户 CSV / 原始候选 pkl 的纯 Python 字典与循环重算、手工公式核对），不得直接 import `p3_common.py` 的指标函数作为唯一依据；与阶段五共享指标可另用阶段五 `rank_user` 做第二路对照。两路结果不一致时报告失败。
- 校验项必须覆盖：输入/输出哈希、用户集合与六类/四类分层、候选与排序、E2 顺序与 clip 元数据、指标元数据复算（`value == numerator/denominator`、`denominator_kind`）、机械边界、逐用户基线与配对差值、Diversity `n_u` 分布、Novelty 权重、确定性、只读保护、报告数字与 JSON 一致性。

### 3.9 `p3_finalize.py`（P3-7）

- 汇总 `p3_metadata.json`：环境（Python/torch/CUDA/GPU/内存）、输入哈希、配置快照、各脚本耗时与资源（峰值 RSS、可用内存最低值）、输出文件列表、口径说明（评估子集 vs 全量有画像用户描述统计）。
- 生成 `p3_manifest.json`：P3 目录内全部新增文件的 size 与 SHA256。
- 生成 `reports/p3_evaluation_report.md`：按 E1/E2/E3/分组/对照/校验/限制结构输出；所有数字必须从结果 JSON 读取，禁止手写编造；测试集为主报告，验证集为参考报告；E1-A 主表为 `S4_m_ge_20`，E1-B 主语义表为目标有语义 S4，E3 必须附六类分层；明确标注 E3b/E2 探索性对照未执行。

---

## 4. `p3_config.json` 配置设计（预注册；P3-0 创建，本轮不创建）

配置版本与协议版本预注册全部规则；**本轮只修订配置设计文档，不创建实际文件**。建议结构：

```json
{
  "config_version": "p3.1",
  "protocol_version": "p3-protocol-1.0",
  "metric_definitions_version": "p3_metric_definitions_v2",
  "created_by_stage": "P3-0",
  "outputs_root": "stage_semantic/p3",
  "splits": {"primary": "test", "reference": "validation", "all": ["validation", "test"]},
  "user_sets": {
    "status_priority": ["cold_no_train_positive", "no_semantic_profile", "target_positive_not_semantic", "evaluable"],
    "definitions": {
      "S1_all_warm": "candidate_users and is_warm == 1",
      "S2_profile": "S1 and has_semantic_profile == 1",
      "S3_target_semantic": "S1 and target_has_semantic_vector == 1",
      "S4_profile_and_target_semantic": "S2 and S3",
      "S5_short_list": "S4 and m < 20",
      "S4_m_ge_20": "S4 and m >= 20"
    }
  },
  "candidate_sources": {
    "E1_E3": {
      "validation": {"path": "stage5_lightgcn/data/eval_candidates_validation.pkl", "sha256": "10924cae9124e6cdbe671247dd8de7776d53928ced84b2eee58f990f128e3018"},
      "test": {"path": "stage5_lightgcn/data/eval_candidates_test.pkl", "sha256": "7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c"},
      "policy": "use_as_is_no_resample_no_add_no_remove_no_reorder"
    },
    "E2": {
      "catalog": "P1 semantic books (36,044)",
      "exclusion": "user train interactions (all ratings) with semantic vectors (P2 rule, 224,183 rows snapshot)",
      "ranking_source": "stage_semantic/predictions/semantic_recommendations_top20.csv",
      "policy": "use_saved_p2_order"
    }
  },
  "semantic_candidate_rule": "candidate book_index -> bx_book_id via stage4 book_id_map -> exists in P1 book_embedding_mapping.csv",
  "target_semantic_rule": "target book_index -> bx_book_id -> exists in P1 book_embedding_mapping.csv; cross-check target_has_semantic_vector",
  "m_definition": "count of candidates in fixed 100 whose bx_book_id exists in P1 book_embedding_mapping.csv",
  "expected_snapshot": {
    "purpose": "runtime_verification_only_not_fixed_results",
    "snapshot_date": "2026-12-28",
    "splits": {
      "test": {
        "users_total": 5200,
        "status_counts": {"cold_no_train_positive": 62, "no_semantic_profile": 214, "target_positive_not_semantic": 1532, "evaluable": 3392},
        "subsets": {"S1_all_warm": 5138, "S2_profile": 4924, "S3_target_semantic": 3471, "S4_profile_and_target_semantic": 3392, "S5_short_list": 662, "S4_m_ge_20": 2730},
        "e1b_layers": {"target_semantic_m_lt_20": 662, "target_semantic_m_ge_20": 2730, "target_nonsemantic_m_lt_20": 401, "target_nonsemantic_m_ge_20": 1131},
        "e3_layers": {"layer_1": 662, "layer_2": 2730, "layer_3": 401, "layer_4": 1131, "layer_5": 214, "layer_6": 62},
        "s4_m_stats": {"min": 10, "median": 23, "mean": 23.107, "max": 39},
        "profile_groups_S2": [439, 1967, 1796, 502, 220],
        "profile_groups_S4": [213, 1368, 1288, 365, 158]
      },
      "validation": {
        "users_total": 5197,
        "status_counts": {"cold_no_train_positive": 55, "no_semantic_profile": 210, "target_positive_not_semantic": 1518, "evaluable": 3414},
        "subsets": {"S1_all_warm": 5142, "S2_profile": 4932, "S3_target_semantic": 3475, "S4_profile_and_target_semantic": 3414, "S5_short_list": 591, "S4_m_ge_20": 2823},
        "e1b_layers": {"target_semantic_m_lt_20": 591, "target_semantic_m_ge_20": 2823, "target_nonsemantic_m_lt_20": 398, "target_nonsemantic_m_ge_20": 1120},
        "e3_layers": {"layer_1": 591, "layer_2": 2823, "layer_3": 398, "layer_4": 1120, "layer_5": 210, "layer_6": 55},
        "s4_m_stats": {"min": 11, "median": 23, "mean": 23.292, "max": 40},
        "profile_groups_S2": [432, 1993, 1782, 488, 237],
        "profile_groups_S4": [229, 1382, 1270, 359, 174]
      }
    },
    "mechanical_bounds": {
      "e1a_s5_recall20": 1.0,
      "e1a_s5_hitrate20": 1.0,
      "e1a_s5_precision20": 0.05,
      "e1b_s2_recall20_upper": {"test": 0.770309, "validation": 0.772912},
      "e3_warm_recall20_upper": {"test": 0.779875, "validation": 0.782186}
    },
    "clip_sensitivity_reference": {
      "p2_rows_gt_1": 925, "p2_users_gt_1": 714, "p2_users_ge2_gt_1": 189,
      "clip_tie_users": 204, "global_users_reordered": 3, "rank_positions_changed": 6, "eval_users_changed": 0
    }
  },
  "layering": {
    "E1A": {"primary": "S4_m_ge_20", "supplement": "S4_profile_and_target_semantic", "separate": "S5_short_list"},
    "E1B": {"semantic_main": "target_semantic", "non_semantic_use": "tail_protocol_only", "classes": ["target_semantic_m_lt_20", "target_semantic_m_ge_20", "target_nonsemantic_m_lt_20", "target_nonsemantic_m_ge_20"]},
    "E3": {"semantic_capability_primary": "layer_2", "classes": ["layer_1", "layer_2", "layer_3", "layer_4", "layer_5", "layer_6"], "layer_definitions": {
      "layer_1": "has_profile and target_semantic and m < 20",
      "layer_2": "has_profile and target_semantic and m >= 20",
      "layer_3": "has_profile and target_nonsemantic and m < 20",
      "layer_4": "has_profile and target_nonsemantic and m >= 20",
      "layer_5": "no_semantic_profile warm",
      "layer_6": "cold_no_train_positive"
    }}
  },
  "e2_order": {
    "use_saved_p2_order": true,
    "clip_applied": true,
    "clip_tie_reorder_applied": false,
    "clip_tie_sensitivity_in_memory_only": true,
    "write_back_to_p2": false,
    "alternative_reordered_file": false
  },
  "clip_and_tie": {
    "E1_E3": {"clip_applied": true, "tie_break_rule": "bx_book_id_numeric_asc"},
    "E2": {"clip_applied": true, "clip_tie_reorder_applied": false, "use_saved_p2_order": true},
    "baseline": {"tie_break_rule": "book_index_asc"}
  },
  "metrics": {
    "k_values": [10, 20],
    "precision": {"numerator": "total_hits", "denominator": "users_x_k", "denominator_kind": "users_x_k"},
    "recall": {"numerator": "sum(hits/P)", "denominator": "users", "denominator_kind": "users"},
    "coverage_denominator": {"E1_E3": 149734, "E2": 36044},
    "novelty_weight": {"formula": "(c_b + 1) / 363293", "name": "smoothed_popularity_weight", "strict_probability": false},
    "diversity": {"output_n_u_stats": true, "not_computable_if": "n_u < 2"}
  },
  "resource_limits": {
    "light": {"start_min_available_gb": 0.35, "abort_below_available_gb": 0.20},
    "lightgcn_baseline": {"start_min_available_gb": 0.80, "abort_below_available_gb": 0.35, "rss_stop_gb": 1.0, "separate_process": true},
    "rss_sampling": "psutil.Process().memory_info().rss"
  },
  "optional_modules": {
    "E3b_enabled": false,
    "E2_exploratory_baseline_enabled": false,
    "full_catalog_exploratory_enabled": false,
    "future_protocol_if_enabled": "full_catalog_exploratory"
  },
  "protocols": {
    "full100_warm": {"experiment": "baseline", "users": "S1_all_warm", "candidates": "fixed100", "is_pure_semantic": false, "fallback_used": false},
    "e1a_semantic_subset_s4": {"experiment": "E1-A", "users": "S4_profile_and_target_semantic", "candidates": "semantic_subset_m", "is_pure_semantic": true, "fallback_used": false},
    "e1a_semantic_subset_s4_m_ge_20": {"experiment": "E1-A", "users": "S4_m_ge_20", "candidates": "semantic_subset_m", "is_pure_semantic": true, "fallback_used": false, "role": "primary_comparison"},
    "e1b_full100_s2": {"experiment": "E1-B", "users": "S2_profile", "candidates": "fixed100_semantic_plus_unscored_tail", "is_pure_semantic": false, "fallback_used": false},
    "e1b_tail_protocol_only": {"experiment": "E1-B", "users": "S2_profile_target_nonsemantic", "candidates": "fixed100_semantic_plus_unscored_tail", "is_pure_semantic": false, "role": "diagnostic"},
    "e2_full_semantic_catalog_s4": {"experiment": "E2", "users": "S4_profile_and_target_semantic", "candidates": "semantic_catalog_36044_saved_p2_top20", "is_pure_semantic": true, "fallback_used": false},
    "e3_full100_warm": {"experiment": "E3", "users": "S1_all_warm", "candidates": "fixed100", "is_pure_semantic": false, "fallback_used": true, "fallback_rule": "semantic_priority_plus_popularity_fill"},
    "e3_layer_1": {"experiment": "E3", "users": "layer_1", "candidates": "fixed100", "fallback_used": true},
    "e3_layer_2": {"experiment": "E3", "users": "layer_2", "candidates": "fixed100", "fallback_used": true, "role": "semantic_capability_primary"},
    "e3_layer_3": {"experiment": "E3", "users": "layer_3", "candidates": "fixed100", "fallback_used": true},
    "e3_layer_4": {"experiment": "E3", "users": "layer_4", "candidates": "fixed100", "fallback_used": true},
    "e3_layer_5": {"experiment": "E3", "users": "layer_5", "candidates": "fixed100", "fallback_used": true},
    "e3_layer_6": {"experiment": "E3", "users": "layer_6", "candidates": "fixed100", "fallback_used": true},
    "baseline_e1a_semantic_subset_s4": {"experiment": "baseline", "users": "S4_profile_and_target_semantic", "candidates": "semantic_subset_m", "role": "paired_with_E1A"},
    "baseline_e1b_full100_s2": {"experiment": "baseline", "users": "S2_profile", "candidates": "fixed100", "role": "paired_with_E1B"},
    "baseline_e3_full100_warm": {"experiment": "baseline", "users": "S1_all_warm", "candidates": "fixed100", "role": "paired_with_E3"}
  },
  "inputs": [
    {"path": "stage_semantic/embeddings/book_embeddings.npy", "sha256": "bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62", "role": "p1_book_embeddings"},
    {"path": "stage_semantic/mappings/book_embedding_mapping.csv", "sha256": "fbd65eb427b30c439956195fe2ca917d253fae5d5883365045ab561ccb47ee3c", "role": "p1_book_mapping"},
    {"path": "stage_semantic/embeddings/user_semantic_embeddings.npy", "sha256": "48e9d3b74262fa1104397826c4952613fc19df11e2f9654eb13d0abfab0e0d2a", "role": "p2_user_embeddings"},
    {"path": "stage_semantic/mappings/user_semantic_mapping.csv", "sha256": "068eabea89a28a62ebd2f6a80d500ac01ec1251f0fb51f047b3a8e945aefbb3a", "role": "p2_user_mapping"},
    {"path": "stage_semantic/predictions/semantic_recommendations_top20.csv", "sha256": "fd023a5dfab1f4d6f5e6b9521573b32eed70d06eb4f703ce73904d12d25b01bc", "role": "p2_top20"},
    {"path": "stage_semantic/results/semantic_eval_candidate_coverage.csv", "sha256": "73c5fb5884d197d2989c36b3b40a2f2d9207a4243a188eff4b9833ff28903761", "role": "semantic_candidate_coverage"},
    {"path": "stage4_ncf/mappings/book_id_map.json", "sha256": "47fa254a3eb51a371d53c1faf09c619235ec6891a183af767cf7044f7e7bfc07", "role": "stage4_book_map"},
    {"path": "stage4_ncf/mappings/user_id_map.json", "sha256": "188d6620c4578d7800c1489fe747a0b869d3cd84a07fc614a2a855c69524abc8", "role": "stage4_user_map"},
    {"path": "stage4_ncf/data/interactions_train.csv", "sha256": "9060572bdd3a425d0f87069b7050b03ad492687e50692da8ef1bc422f12bd00d", "role": "stage4_train_interactions"},
    {"path": "stage5_lightgcn/data/train_positive.csv", "sha256": "eb9f8c1f5efe779a1a1b3b35064d98e56f6f0510d841f087c575e4d827a27176", "role": "stage5_train_positive"},
    {"path": "stage5_lightgcn/data/eval_candidates_validation.pkl", "sha256": "10924cae9124e6cdbe671247dd8de7776d53928ced84b2eee58f990f128e3018", "role": "eval_candidates_validation"},
    {"path": "stage5_lightgcn/data/eval_candidates_test.pkl", "sha256": "7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c", "role": "eval_candidates_test"},
    {"path": "stage5_lightgcn/checkpoints/lightgcn_final.pt", "sha256": "787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea", "role": "lightgcn_checkpoint"},
    {"path": "stage5_lightgcn/reports/metrics_summary.json", "sha256": "4efcad8b15dca952a10b4ded2d45307c4dee2fae8f3d6ea265a7b22936b9cb66", "role": "stage5_metrics_summary"}
  ],
  "input_hash_check": {
    "verify_p1_manifest": "stage_semantic/results/file_manifest.json",
    "verify_p2_manifest": "stage_semantic/results/p2_manifest.json",
    "recheck_before_and_after_run": true
  }
}
```

说明：

- `expected_snapshot` 仅用于运行时核对；**所有人数与边界必须在运行时重新计算**，不一致即报告并停止相关评估，不得写死为运行结果。
- 配置中 `protocols` 明确每个协议的用户集合、候选规则、是否纯语义、是否回退；每个用户的状态/分层、每本候选的语义属性、目标语义属性均由配置中的确定性规则计算，避免运行时临时解释。
- `inputs` 的哈希以 `p3_data_protocol_audit.md` 为准，P3-0 写入前需重新计算核对；本设计中的哈希为审计快照值。

---

## 5. 分步实施顺序与验收门槛（P3-0 → P3-7）

**统一执行流程（所有文档一致）：**

| 阶段 | 任务 | 验收门槛 | 完成后动作 |
|---|---|---|---|
| P3-0 | 创建 P3 独立目录、配置、输入哈希校验 | 目录/配置/哈希检查文件生成；P1/P2 manifest、候选 pkl、阶段四/五输入哈希与审计一致；无既有 P3 输出冲突；配置含全部 12 类内容与 `expected_snapshot` | 停止，等待人工验收 |
| P3-1 | 公共指标函数与指标自检 | 自检 12 项全部通过（含 8 项指标与阶段五 `rank_user` 合成用例差值 ≤1e-12、Precision/Recall 元数据、机械边界、psutil 内存工具） | 停止，等待人工验收 |
| P3-2 | 阶段五基线只读复现及逐用户基线生成 | 8 项指标与阶段五保存值最大差 ≤1e-5（预期 0.0，记录 `actual_max_abs_diff`）；每用户候选数 100；逐用户 CSV（4 个 protocol）与汇总 JSON 可复算；可用内存 ≥0.80 GB 独立进程 | 停止，等待人工验收 |
| P3-3 | E1-A / E1-B | 用户状态/子集/分层人数与快照一致；S1–S5、`S4_m_ge_20`、四类分层齐全；S5 机械值校验通过；E1-B 第 4 类全 0 校验通过；E1-A 输出全部 m 条、E1-B 输出全部 100 条；无 NaN/重复/训练交互 | 停止，等待人工验收 |
| P3-4 | E2 | 可评估 3,392/3,414 与快照一致；排除原因计数一致；`use_saved_p2_order=true`、`clip_tie_reorder_applied=false`；未生成重排文件；per-user CSV 仅含可评估用户；`p3_e2_descriptive_all_profiles.json` 含 35,306 用户描述统计；Top-20 无重复/无训练交互 | 停止，等待人工验收 |
| P3-5 | E3 | 六类分层人数与快照一致；第 4 类全 0、第 1 类恒等式、E3-warm 上限校验通过；无画像用户 E3 与 Popularity 逐用户一致；三类来源计数可加总；与逐用户基线配对差值完整 | 停止，等待人工验收 |
| P3-6 | 分组统计与 Diversity、Novelty 等补充指标 | 分组人数与快照一致；Coverage/Diversity/Novelty 齐全；Diversity 输出 `n_u` min/median/mean/max 与 `not_computable_users`；E1-A 按 `m<20`/`m≥20` 分组；E3 fallback-only/cold 按实际 `n_u`；未执行探索性全目录对照 | 停止，等待人工验收 |
| P3-7 | 独立校验、汇总和最终报告 | `p3_validate.py` 全部校验通过（独立实现路径）；P1/P2/候选哈希未变；manifest 完整；metadata 含环境/资源/口径；报告数字与 JSON 一致；测试集主报告、验证集参考报告 | 停止，等待人工验收 |

补充规则：

- 每个阶段完成后保存日志与中间校验结果；**不自动连续执行后续阶段**；后续阶段只能使用前面已验收的产物。
- 若某阶段失败，修复后从该阶段重跑，不覆盖 P1/P2 文件与已验收的早期 P3 产物（重跑需人工确认后覆盖本阶段产物）。
- P3-2 启动前必须满足可用内存 ≥0.80 GB；不足时先报告等待人工释放内存，不得强行启动。
- P3-7 独立校验不能完全复用实验代码内部的同一套计算逻辑，应采用独立核对方式（见 3.8）。

---

## 6. 输出 Schema 规范

### 6.1 结果 JSON 顶层结构（每个实验）

```json
{
  "experiment": "E1-A",
  "protocol": "fixed100_semantic_subset",
  "is_pure_semantic": true,
  "fallback_used": false,
  "clip_applied": true,
  "use_saved_p2_order": false,
  "clip_tie_reorder_applied": false,
  "tie_break_rule": "bx_book_id_numeric_asc",
  "metrics_same_evaluable_set": true,
  "splits": {
    "test": {
      "users_total": 0,
      "user_status_counts": {
        "cold_no_train_positive": 0,
        "no_semantic_profile": 0,
        "target_positive_not_semantic": 0,
        "evaluable": 0
      },
      "subsets": {
        "S1_all_warm": {"users_total": 0, "users_evaluable": 0, "exclusions": {"no_semantic_profile": 0, "target_positive_not_semantic": 0}, "metrics": {}},
        "S2_profile": {},
        "S3_target_semantic": {},
        "S4_profile_and_target_semantic": {},
        "S5_short_list": {},
        "S4_m_ge_20": {}
      },
      "layers": {}
    },
    "validation": {}
  },
  "candidate_protocol": {
    "source": "stage5_lightgcn/data/eval_candidates_test.pkl",
    "sha256": "7fa60511b4fa48ac5446c136b2ffacc5a6cbd975a1b6bf7428962d8a96d7136c",
    "unchanged": true
  },
  "supplementary": {
    "CatalogCoverage@20": {"value": null, "numerator": null, "denominator": 149734, "denominator_kind": "catalog_size"},
    "IntraListDiversity@20": {"value": null, "numerator": null, "denominator": null, "denominator_kind": "computable_users", "total_users": null, "not_computable_users": null, "n_u_min": null, "n_u_median": null, "n_u_mean": null, "n_u_max": null},
    "Novelty@20": {"value": null, "numerator": null, "denominator": null, "denominator_kind": "users", "users": null, "items_total": null}
  }
}
```

（数值均为 `null` 占位，本轮不运行。每个指标对象必须包含 `value/numerator/denominator/denominator_kind/users`，按适用性包含 `positives/k/total_hits/items_total` 等；E2 另含 `clip_tie_sensitivity`；E1-B 含 `layers` 四类与 `tail_protocol_only` 标记；E3 含六类 `layers` 与 `fallback_rule`。）

### 6.2 逐用户 CSV 最小字段

- E1-A：`split, user_index, bx_user_id, status, has_semantic_profile, target_bx_book_id, target_has_semantic, m_semantic_candidates, is_short_list, layer, target_rank, Recall@10, Recall@20, NDCG@10, NDCG@20, Precision@10, Precision@20, HitRate@10, HitRate@20, MRR@10, MRR@20`；排序文件 `e1a_semantic_subset_rankings_*` 输出全部 `m` 条（`split, user_index, bx_user_id, rank, book_index, bx_book_id, embedding_index, cosine_raw, cosine_clipped, is_target, in_semantic_subset`）。
- E1-B：`split, user_index, bx_user_id, status, target_has_semantic, m_semantic_candidates, layer, target_rank, target_tail_rank, in_unscored_tail, protocol=semantic_plus_unscored_tail, metrics...`；排序文件输出全部 100 条（含 `rank, tail_rank, in_unscored_tail, source=semantic|unscored_tail`）。
- E2：`split, user_index, bx_user_id, status, target_bx_book_id, target_rank, use_saved_p2_order, clip_tie_reorder_applied, Recall@10/20, NDCG@10/20, Precision@10/20, HitRate@10/20, MRR@10/20, user_diversity@20, n_u, user_novelty@20`；**只含可评估用户**（快照 3,392/3,414）。
- E3：`split, user_index, bx_user_id, status, m_semantic_candidates, layer, fallback_type, target_rank, metrics...`；Top-20 文件 `e3_strategy_top20_*`：`split, user_index, bx_user_id, rank, book_index, bx_book_id, source(semantic|popularity_fill|popularity_fallback), semantic_score, popularity_count, status, m, layer`。
- 基线：`p3_baseline_per_user_{validation,test}.csv` 字段见 3.3。

### 6.3 校验报告结构

```json
{
  "status": "passed|failed",
  "checks_total": 0,
  "checks_passed": 0,
  "checks_failed": 0,
  "checks": [{"name": "...", "passed": true, "expected": null, "actual": null, "detail": {}}],
  "input_hashes": {},
  "output_hashes": {}
}
```

---

## 7. 独立校验清单（`p3_validate.py` 必须覆盖）

### 7.1 完整性与只读保护

1. P1 manifest 31 个文件 SHA256 未变；P2 manifest 23 个文件 SHA256 未变。
2. 阶段五候选 pkl 哈希与审计一致（validation `10924cae…`；test `7fa60511…`）。
3. 阶段四/五输入文件哈希与 P2 补充审计/`p3_config.json` 一致（`train_positive`、`interactions_train`、`book_id_map`、`user_id_map`、`validation.csv`、`test.csv`、checkpoint、`metrics_summary.json`）。
4. P3 所有输出位于 `stage_semantic/p3/`，未写入 P1/P2 路径；P3 manifest 哈希与文件一致；未创建 `p3_config.json` 以外的非计划文件。

### 7.2 用户集合、分层与计数

5. 每 split 用户状态计数与运行时重算结果及快照一致（测试 62/214/1,532/3,392；验证 55/210/1,518/3,414；合计 5,200/5,197）。
6. S1–S5、`S4_m_ge_20` 定义与人数正确（测试 5,138/4,924/3,471/3,392/662/2,730；验证 5,142/4,932/3,475/3,414/591/2,823）。
7. E1-B 四类分层人数正确（测试 662/2,730/401/1,131；验证 591/2,823/398/1,120）。
8. E3 六类分层人数正确（测试 662/2,730/401/1,131/214/62；验证 591/2,823/398/1,120/210/55），六类之和等于候选用户总数。
9. 分组人数正确（3.7 节数字，运行时核对）。
10. 每用户唯一状态；无重复用户；无静默缺失；S1/S2/S3 指标与 S4 数值一致且 `metrics_same_evaluable_set=true`。

### 7.3 候选与排序

11. E1-A 每用户 `m` 与 `semantic_eval_candidate_coverage.csv` 的 `num_semantic_candidates` 逐用户一致；`m` 分布与快照一致（测试 S4 min 10 / median 23 / mean 23.107 / max 39；验证 min 11 / median 23 / mean 23.292 / max 40）。
12. E1-A/E1-B/E3 候选均来自固定 100 候选且无重复；E1-A 排序文件每用户行数 = `m`；E1-B 排序文件每用户行数 = 100，前 `m` 条为语义候选、后 `100−m` 条为 `bx_book_id` 升序尾部且未赋分。
13. E2 每用户 Top-20 来自 P2 CSV、顺序与 P2 保存顺序逐行一致、无重复、无训练语义交互、目标若命中名次与指标一致；候选总数验证（35,306 用户、706,120 行）；`p3_e2_per_user_*` 只含可评估用户；`p3_e2_descriptive_all_profiles.json` 覆盖 35,306 有画像用户且与评估子集分开。
14. 排序规则逐用户校验：E1/E3 语义块分数（clip 后）非递增，同分按 `bx_book_id` 升序；E3 无画像用户与 Popularity（`book_index` 升序同分）逐用户一致；E3 第 4 类 Top-20 全为语义候选。
15. clip 应用校验：E1/E3 所有语义分数 ∈[-1,1]；运行时统计裁剪条数与用户数（快照参考 925 条/714 用户/189 用户 ≥2 条）；E2 `clip_applied=true`、`clip_tie_reorder_applied=false`、`use_saved_p2_order=true`，`clip_tie_sensitivity` 为运行时计算值，且不存在重排推荐文件。

### 7.4 指标、边界与数值

16. 无 NaN/Inf；排序指标与 Coverage ∈[0,1]；Diversity 按公式 `1 − 平均两两余弦` 取值 ∈[0,2]；Novelty 为非负实数。
17. 单正样本恒等式：所有用户与 K 满足 `HitRate == Recall`、`Precision == HitRate/K`。
18. 每指标 `numerator/denominator/denominator_kind/users` 齐全，`value == numerator/denominator`，且可由逐用户 CSV 独立重算（容差 ≤1e-12）；Precision `denominator_kind=users_x_k`、Recall `denominator_kind=users`。
19. **机械边界校验**：E1-A S5 R@20=1.0、HR@20=1.0、Precision@20=0.05；E1-A S4 R@20 下界 ≥ 快照比例；E1-B 第 4 类排序指标全 0、第 1 类恒等式、S2 整体 R@20 ≤ 快照上限；E3 第 4 类全 0、第 1 类恒等式、E3-warm R@20 ≤ 快照上限。
20. **逐用户基线校验**：`p3_baseline_reeval.json` 8 项指标复现差 ≤1e-5、`actual_max_abs_diff` 已记录；每用户候选数 100；`p3_baseline_per_user_*` 覆盖 4 个 protocol（`full100_warm`、`e1a_semantic_subset_s4`、`e1b_full100_s2`、`e3_full100_warm`），字段齐全；CSV 重算的汇总与 JSON 一致；配对比较的用户集合/候选集合/过滤规则/指标定义一致。
21. 同配置复跑抽样/全量：结果完全一致（确定性）。
22. E1-A/E1-B/E2/E3 结果标签正确：`protocol`、`is_pure_semantic`、`fallback_used`、`clip_applied`、`use_saved_p2_order`、`clip_tie_reorder_applied`、`tie_break_rule` 与实验定义一致；E1-B 与 E3 不得标为 `is_pure_semantic=true`；E1-B 第 3/4 类标 `tail_protocol_only`。
23. 补充指标：Diversity 输出 `n_u` min/median/mean/max 与 `not_computable_users`；E2 Diversity 可计算用户数=可评估用户数（`n_u=20`）；Novelty 使用固定分母 363,293 且命名为平滑热度权重；Coverage 分母 E1/E3=149,734、E2=36,044。
24. E3 来源计数可加总：`semantic` + `popularity_fill` + `popularity_fallback` 行数 = 用户数×20（Top-20 口径）；无画像用户 214/210 全部为 `popularity_fallback`。
25. 所有报告数字与结果 JSON 一致（独立重算，不直接信任报告文本）；报告标注 E3b/E2 探索性对照未执行。
26. 资源日志：各脚本记录峰值 RSS（psutil）与可用内存最低值；基线独立进程且未越过中止阈值。

---

## 8. 资源与安全运行规范（M5/S8）

- **分级内存阈值**：
  - 轻量评估任务（E1/E2/E3/分组/校验/汇总）：启动前可用内存 ≥0.35 GB，运行中 <0.20 GB 立即中止；
  - LightGCN 基线任务：启动前可用内存 ≥0.80 GB，运行中 <0.35 GB 立即中止，进程 RSS >1.0 GB 记录并停止；
  - 可用内存不足启动阈值时先报告等待人工释放内存，不得强行启动。
- **RSS 采样**：使用 `psutil.Process().memory_info().rss` 定时采样；**不使用** Windows 不兼容的 `resource` 模块。
- **内存优化**：所有读取用 `mmap_mode="r"`；E2 多样性/新颖性按 512 用户分批；不一次性构建全量相似度矩阵或 706,120×384 数组；基线进程只读 `train_positive.csv` 与候选 pkl，构图/传播后 `del` 大对象并 `gc.collect()`。
- **进程**：基线重评（LightGCN 构图）独立进程运行，避免与 E1/E2/E3 同时占用内存；`torch.inference_mode()` / `torch.no_grad()`；`torch.set_num_threads(1)`；`weights_only=True`；不得自动结束未知进程，不得清理历史实验文件。
- **GPU**：仅用于可选的向量化计算（如 E2 多样性批量余弦）；E1/E3/基线重评可 CPU 完成；使用 `torch.inference_mode()`，不长期占用显存。
- **依赖**：不安装/升级任何包；使用现有 Python 3.11.3、torch 2.11.0+cu126、numpy、pandas、psutil；若阶段五代码 import 出现版本兼容问题，先报告，不擅自升级。
- **日志**：每个脚本输出 `logs/p3_*.log`，记录开始/结束时间、输入哈希、关键计数、内存/显存采样、输出哈希。
- **失败处理**：任何校验失败或内存/哈希异常立即停止并报告；不通过修改 P1/P2 或候选集“绕过”问题。

---

## 9. 启动前人工确认点

本轮修订已完成，剩余确认点：

- [ ] 确认三份修订文档（`p3_evaluation_plan.md`、`p3_implementation_checklist.md`、`p3_metric_definitions.md`）与 `p3_document_revision_report.md`。
- [ ] 确认可以进入 P3-0：创建 `stage_semantic/p3/` 目录、写入 `p3_config.json`、执行只读输入哈希校验；P3-0 完成后停止，不自动进入 P3-1。
- [ ] 确认 P3-2 启动前另行检查可用内存 ≥0.80 GB（不足则先释放内存，不得结束未知进程）。
- [ ] 确认 P3-0 配置中 `expected_snapshot` 仅用于运行时核对，不作为固定运行结果。

（以下规则已在本轮冻结，不再作为待确认选项：E2 保留 P2 原始顺序且不重排；E1-A 主比较 `S4∩{m≥20}`；E1-B 四类分层；E3 六类分层；Precision/Recall 元数据；逐用户基线；分级内存阈值；E3b 与 E2 探索性对照移出主流程；输出目录与验证/测试报告范围。）

---

## 10. P3 验收标准（未来执行完成后适用）

1. E1-A、E1-B、E2、E3 结果 JSON 与逐用户 CSV 完整，所有必需子集/分层/口径/指标均有 value、numerator、denominator、denominator_kind、users。
2. 所有用户排除原因计数与分层人数与运行时重算及快照一致，无静默删除；无画像与 cold 用户单独报告；S5 机械值、E1-B 第 4 类、E3 第 4 类的结构性结果已显式标注并校验。
3. 固定候选集未修改（哈希一致）；P1/P2 全部文件哈希未变；P3 产物清单完整；E2 未生成重排推荐文件。
4. 独立校验全部通过（含指标复算、恒等式、排序规则、E2 顺序、clip、机械边界、确定性、基线复现、逐用户基线与配对差值）。
5. 报告明确区分纯语义、未评分尾部、完整回退策略与基线结果，披露候选宇宙差异（2,509 本 / A−B / A−C / C−A）、同分规则差异、低覆盖限制与六类/四类分层；E3b 与 E2 探索性对照标注未执行。
6. 未使用测试集调参/选规则；未重训、未重新编码、未重新生成 P2 推荐；未触碰系统/Docker/数据库/cinelab。
7. 最终报告与全部产物可追溯（metadata + manifest + 校验报告），停在 P3 验收点等待人工确认后再决定是否进入后续阶段（如 BGE E2 实验或报告汇总）。
