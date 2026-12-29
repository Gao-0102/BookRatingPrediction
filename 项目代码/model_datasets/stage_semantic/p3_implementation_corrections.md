# P3 实施清单修订建议

> 配套报告：`p3_preimplementation_review.md`。  
> 用途：按严重程度列出需在 P3 编码/运行前修订的内容；本轮只提出建议，未修改任何既有文档、代码或数据。  
> 严重度：**必须修改（M）**＝不修订会导致口径错误、无法完成计划中的比较、或运行风险；**建议修改（S）**＝不阻断主流程但应补齐；**可选优化（O）**＝增强稳健性/可读性。



---

## 1. 必须修改（M）

### M1. E2 不应默认改写 P2 已保存 Top-20 的顺序

**原设计：** `p3_evaluation_plan.md` §3.2/§5.1 与 `p3_implementation_checklist.md` §3.5/§8 默认：对 P2 Top-20 的 `cosine_similarity` 在内存中 `clip(-1,1)` 后，若同一用户出现多条并列 1.0，按 `bx_book_id` 升序对已保存 20 条内部重排；`p3_evaluation_plan.md` 第 13 节第 5 条把“重排”作为默认选项。

**问题：**

- P2 Top-20 是已验收的模型输出；评估阶段改写其顺序，等于把“评估规则”混入“推荐结果”，不符合任务书“不能因为 clip 后出现并列就擅自改写 P2 推荐顺序”的要求。
- 实测：clip 后并列涉及 204 名用户；因原始 float32 顺序与 `bx_book_id` 顺序冲突而实际改变顺序的只有 3 名用户（`user_index` 7057、39522、42738），共 6 个名次位置；这 3 人**均不在验证/测试候选集中**。验证/测试评估用户中分别有 12/10 名用户存在 >1 分数，但 clip 后重排顺序变化为 0。故 E2 的 3,392/3,414 指标在两种方案下完全相同，但协议含义不同。
- 若未来数据变化，内部重排还可能改变 Top-20 成员集合（例如 20 条全部并列 1.0 时尾部同分书进入），风险更大；当前只是数据巧合没有发生。

**建议修改：**

- E2 主口径固定为**保留 P2 已保存顺序**；`clip` 仅用于分数范围校验和敏感性统计，不写回 P2 CSV。
- 输出字段：`clip_applied=true`、`clip_tie_reorder_applied=false`；另存 `clip_tie_sensitivity`：`global_users_changed=3`、`rank_positions_changed=6`、`eval_users_changed=0`、`eval_rank_positions_changed=0`。
- 若需要展示 tie-break 敏感性，只在内存中计算并写入敏感性字段，不作为主结果、不生成重排 CSV。
- 同步修改 `p3_evaluation_plan.md` §3.2/§5.1/第 13 节第 5 条与 `p3_implementation_checklist.md` §3.5/§8 的默认选项。

**影响模块：** `p3_e2_fullcatalog.py`、`p3_common.py`、`p3_validate.py`、`p3_metadata.json`、最终报告 E2 节。

---

### M2. Precision 的 numerator/denominator 定义冲突；Recall 多正样本宏平均元数据不严谨

**原设计：**

- `p3_metric_definitions.md` §2.3：Precision 分子（汇总）= `sum hits`，分母（汇总）= `N×K`。
- 同文件 §5：排序指标 `numerator` 为逐用户指标量之和；`denominator` 为宏平均分母；Precision 为 `users*k`。  
  |  |  |  |  
  | --- | --- | --- |
- §2.1：Recall 公式是 `(1/N) sum(hits/P_u)`，但“分子=sum hits；分母=sum |P_u|”只在 P=1 时等价。

**问题：**

- 若按 §5 把 `numerator` 理解为“逐用户 Precision 之和”（`sum hits/K`），再除以 `N×K`，结果会小 K 倍；实现者可能按错误口径写 JSON，导致独立校验失败。
- Recall 若出现多正样本（当前数据 P=1，但文档声称保留通用形式），`sum hits / sum P` 不是宏平均；`numerator/denominator` 与公式不一致。

**建议修改：**

- 统一 Precision 元数据为：`numerator = total_hits`（所有用户命中数之和）、`denominator = users × K`、`value = numerator / denominator`、`denominator_kind = "users_x_k"`；如需保存 `sum_user_precision`，单独字段，不占用 `numerator`。
- Recall：明确本数据集所有用户 `P=1`；若保留多正样本通用形式，宏平均元数据用 `numerator = sum(hits/P_u)`、`denominator = N`（或明确说明仅 P=1 时等价于 `sum hits/N`），不要写“sum hits / sum P”作为通用宏平均。
- 同步修改 `p3_metric_definitions.md` §2.1/§2.3/§5 与 `p3_implementation_checklist.md` §3.1/§5.1/§6.4 的字段说明。

**影响模块：** `p3_common.py` 指标函数、`p3_e1_fixed100.py`/`p3_e2_fullcatalog.py`/`p3_e3_fallback.py` 结果 JSON、`p3_validate.py` 复算、报告指标表。

---

### M3. 短列表与目标无语义的机械必然结果必须强制分层，主比较口径收敛到 m≥20

**原设计：** 设计文档已列出 S1–S5、E1-B 目标有/无语义、E3 有画像/无画像等，但：

- `p3_evaluation_plan.md` §4.2 仍把 S4 整体作为 E1-A 主集合；
- `p3_implementation_checklist.md` §3.4 只要求“S5 单独给出”；
- E1-B/E3 虽要求细分，但未把“构造必然值”写成强制校验与禁止性结论。

**问题（实测构造边界）：**

1. **E1-A S5（m<20）**：目标在语义子集内且列表长度 m<20，目标必在 Top-20 → `Recall@20=HitRate@20=1.0`、`Precision@20=0.05`，测试 662/662、验证 591/591。只有 `NDCG@10/20`、`MRR@10/20`、`Recall@10`、`HitRate@10`、`Precision@10` 等随名次变化的指标有区分度。
2. **E1-A S4 整体**：测试至少 662/3,392 = 19.52%、验证 591/3,414 = 17.31% 的 Recall@20 来自上述必然命中；且在同一语义子集上重评基线时，m<20 用户对基线也保证 Top-20 命中。故 S4 整体 R@20/HR@20/Precision@20 差异会被保底命中稀释；**非退化主比较子集应为 `S4∩{m≥20}`（测试 2,730、验证 2,823）**。
3. **E1-B S2**：目标有语义且 m<20（662/591）必中 Top-20；目标无语义且 m≥20（1,131/1,120）尾部从第 ≥21 位开始，必不中。S2 整体 Recall@20 上限仅 77.03%/77.29%，其中约 22.9% 用户结构性必不中；目标无语义用户只能作为“尾部协议诊断”。
4. **E3 warm**：有画像、目标有语义、m<20（662/591）必中 Top-20；有画像、目标无语义、m≥20（1,131/1,120）Top-20 全为语义候选，必不中。E3-warm 整体 Recall@20 上限仅测试 4,007/5,138 = 77.99%、验证 4,022/5,142 = 78.22%；必须与六类分层一起报告，否则会把保底命中/结构性零命中误读为语义排序能力。

**建议修改：**

- **E1-A：** 主比较表使用 `S4∩{m≥20}`；S4 整体保留但附保底比例说明；S5 单独报告，并强制校验 `S5 Recall@20 == 1.0`、`S5 HitRate@20 == 1.0`、`S5 Precision@20 == 0.05`。
- **E1-B：** 语义能力主表使用 S4（目标有语义），其中 `m≥20` 为非退化比较；目标无语义用户单列 `tail_protocol_only`，不进入纯语义结论；强制分层：目标有/无语义 × m<20/≥20。
- **E3：** 强制输出六类分层：
  1. 有画像、目标有语义、m<20（测试 662 / 验证 591）；
  2. 有画像、目标有语义、m≥20（2,730 / 2,823）；
  3. 有画像、目标无语义、m<20（401 / 398）；
  4. 有画像、目标无语义、m≥20（1,131 / 1,120）；
  5. 无画像 warm（214 / 210）；
  6. cold（62 / 55）。  
     E3-warm 整体表保留但必须附六类表；`E3-语义生效子集` 以第 2 类为主。
- **新增校验（写入 `p3_validate.py`）：**
  - E1-A S5 恒等式（R@20=1、HR@20=1、Precision@20=0.05）；
  - E1-A S4 R@20 下界（≥662/3,392、≥591/3,414）；
  - E1-B S2 R@20 上界（≤0.770309、≤0.772912），且目标无语义 m≥20 组排序指标全 0；
  - E3 六类人数与 E3-warm R@20 上界（≤0.779875、≤0.782186），且目标无语义 m≥20 组排序指标全 0。
- 同步修改 `p3_evaluation_plan.md` §4.2/§4.3/§6.3、`p3_implementation_checklist.md` §3.4/§3.6/§6.2、`p3_metric_definitions.md` 边界说明。

**影响模块：** `p3_e1_fixed100.py`、`p3_e3_fallback.py`、`p3_group_metrics.py`、`p3_validate.py`、结果 JSON/CSV 与最终报告。

---

### M4. 基线重评缺少逐用户输出，无法完成配对差值与同子集比较

**原设计：**

- `p3_implementation_checklist.md` §3.3 写“输出逐用户与汇总”，但 §2 输出目录只列 `results/p3_baseline_reeval.json`；
- §3.6 要求 E3 与 Popularity/LightGCN 做“同用户同候选配对差值”，但未定义逐用户基线文件。

**问题：**

- 仅靠 `metrics_summary.json` 的汇总值无法计算 E3/E1 与基线的逐用户配对差值、无法独立复算分子/分母、无法核对“无画像用户 E3 与 Popularity 逐用户一致”的自检。
- E1-A 的基线对照是 S4 + 语义候选子集（m 本），E1-B 是 S2 + 完整 100；这些子集结果也不能只保存在一个总 JSON 中，需要可复算的逐用户明细。

**建议修改：**

- 新增 `results/p3_baseline_per_user_{validation,test}.csv`，至少包含：  
  `split,user_index,protocol,user_subset,candidate_count,Recall@10,Recall@20,NDCG@10,NDCG@20,Precision@10,Precision@20,HitRate@10,HitRate@20,MRR@10,MRR@20,target_rank,target_is_cold_item`。
- `protocol` 至少覆盖：
  - `full100_warm`（复现阶段五全体 warm 指标）；
  - `e1a_semantic_subset_s4`（S4 + 语义子集 m 本）；
  - `e1b_full100_s2`（S2 + 完整 100）；
  - `e3_full100_warm`（全体 warm + 完整 100，供 E3 配对）。
- `p3_baseline_reeval.json` 保存汇总、复现检查、各 protocol 的 numerator/denominator/users；逐用户明细放 CSV。
- 基线复现检查同时核对 8 项指标（含 MRR@10/20），不只 Recall/HR/NDCG/MRR@20；并核对每用户候选数 100。

**影响模块：** `p3_baseline_reeval.py`、`p3_e1_fixed100.py`、`p3_e3_fallback.py`、`p3_validate.py`、`p3_metadata.json`/manifest。

---

### M5. 低内存阈值过松；基线实测峰值 RSS 0.868 GB

**原设计：** `p3_evaluation_plan.md` §10 与 `p3_implementation_checklist.md` §7：可用内存 `<0.25 GB` 不启动大步骤，运行中 `<0.15 GB` 中止；基线重评单独进程。

**问题：**

- 本轮只读复现实测：系统可用内存从 0.798 GB 降到最低 0.381 GB，进程 RSS 峰值约 **0.868 GB**；当前审查时系统可用仅 **0.500 GB**（swap 48 GB 已用 9.7 GB）。
- 0.25/0.15 GB 的阈值过低：在 0.50 GB 启动基线可能把系统压到 swap 甚至触发系统级内存压力；0.15 GB 时可能已来不及安全中止。
- `p3_common.py` 若使用 `resource` 记录 RSS 会在 Windows 报 `ModuleNotFoundError`（本轮已遇到）；应使用 psutil。

**建议修改：**

- 分级阈值：
  - 轻量步骤（E1/E2/E3/分组/校验）：可用内存 `<0.35 GB` 不启动，运行中 `<0.20 GB` 中止；
  - LightGCN 基线：可用内存 `<0.80 GB` 不启动，运行中 `<0.35 GB` 中止；同时监控进程 RSS，超过 1.0 GB 记录并停止。
- 基线进程只读 `train_positive.csv` 与候选 pkl，不读验证/测试交互；构图/传播后 `del` 大对象并 `gc.collect()`；`torch.set_num_threads(1)`；`torch.inference_mode()`/`no_grad()`；checkpoint `weights_only=True`。
- 记录峰值 RSS 用 `psutil.Process().memory_info().rss` 采样，不使用 `resource`。
- 运行前由用户关闭其他大型程序；不得结束未知进程。当前 0.50 GB 可用内存下，建议先释放至 ≥0.8 GB 再跑基线。

**影响模块：** `p3_baseline_reeval.py`、`p3_common.py`、所有脚本的启动/监控逻辑、`p3_metadata.json`。

---

### M6. E3b / E2 探索性对照未定义 2,509 本阶段四外图书的 score/tie-break

**原设计：**

- `p3_evaluation_plan.md` §5.4 可选“同 36,044 目录重评 Popularity/LightGCN”；
- §6.4 可选 E3b“同一规则应用于 36,044 目录”；
- `p3_implementation_checklist.md` §3.6 写“可选 E3b（36,044 全目录）：按同一规则实现”。

**问题：**

- 2,509 本阶段四外语义图书没有 `book_index`；现有 `Popularity.score_fn` 与 `np.lexsort((book_index, -score))` 不能直接处理；
- E3b 的 Popularity 补齐/整列 Popularity 也缺少 `book_index`；
- 若混用 `book_index` 与 `bx_book_id` 排序，会形成未声明的混合 tie-break，破坏可复现性。

**建议修改：**

- 方案 A（推荐）：将 E3b 与 E2 探索性基线**移出 P3 主范围**，在主报告“未做/后续工作”中说明；P3 只做固定 100 的 E1/E3 与 E2 主指标。
- 方案 B（若人工确认要执行）：单独定义 `protocol=full_catalog_exploratory`：
  - 2,509 本阶段四外图书 `c_b=0`、Popularity 分数 0、LightGCN 分数 0；
  - 全目录统一 tie-break 为 `bx_book_id` 数值升序（或明确的两段规则：阶段四内 `book_index` 升序、阶段四外 `bx_book_id` 升序，并单独披露）；
  - 结果只作探索性，不与固定 100 指标混表、不参与主结论。
- 无论 A/B，都不得把探索性对照结果写入主 E1/E2/E3 表。

**影响模块：** `p3_baseline_reeval.py`（可选分支）、`p3_e3_fallback.py`（可选 E3b）、配置与报告范围。

---

### M7. `p3_metric_definitions.md` 表格/公式格式损坏

**原设计：** 指标定义文档使用 Markdown 表格与 LaTeX 公式混排。

**问题：**

|   |   |   |   |   |   |   |   |   |   |   |   |
| - | - | - | - | - | - | - | - | - | - | - | - |

- 多处未转义竖线 `|` 把表格截断：第 12–14、17–18、21–22、52–59、83–84、94–101、112–113、136–143、147–148、163–170、184–190 行出现空表/残片；`$|U|=N$`、`$|P_u|=1$`、`|C_u|`、`|\pi_u|`、`|\mathcal{C}|` 等直接出现在表格单元格中。
- 公式本身仍可辨认，但作为实现依据容易误读；且不利于人工验收。

**建议修改：**

|   |   |
| - | - |

- 表格内数学竖线转义为 `\|`，或把含竖线的公式改为独立公式块/代码块；  
  |  |  |  |  |  |  |  |  |  |  
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
- 删除公式块中的空表残留（如 `|  |  |  |` 及 `| --- | --- | --- |`）；
- 重新渲染检查所有表格列数一致。

**影响模块：** `p3_metric_definitions.md`（文档）；不涉及代码逻辑，但应在 P3-1 编码前完成。

---

## 2. 建议修改（S）

### S1. 固定 E1-A / E1-B 输出行数

- **原设计：** E1-A “写出可评估用户排序 Top-20 或全部 m 条”；E1-B 文件名为 `e1b_full100_tail_rankings`，文字写“输出 Top-20 与完整排序统计”。
- **问题：** 行数不固定，审计/复算/目标名次（尤其 >20）不便。
- **建议：**
  - E1-A 输出全部 m 条（m≤40，成本低），保留 `rank` 1..m；这样 `target_rank` 可精确到 m，不仅 Top-20；
  - E1-B 输出全部 100 条（语义块 + 尾部），保留 `tail_rank`/`in_unscored_tail`；
  - E3 输出 Top-20 即可（指标只用到 K=20），但完整 100 排序可选保存。
- **影响模块：** `p3_e1_fixed100.py`、输出 CSV schema、`p3_validate.py`。

### S2. 明确 E2 per-user CSV 范围与全量描述性统计文件

- **问题：** `p3_e2_per_user_{split}.csv` 未说明只含 3,392/3,414 可评估用户，还是 5,197/5,200 候选用户；全量 35,306 描述性统计无独立文件名。
- **建议：**
  - `p3_e2_per_user_*` 只含 `evaluable` 用户（3,392/3,414），并带 `status` 字段；
  - 新增 `p3_e2_descriptive_all_profiles.json`（或独立 CSV）保存 35,306 用户的 Coverage/Diversity/Novelty 描述统计；
  - 在 `p3_metadata.json` 标注两个口径不可混用。
- **影响模块：** `p3_e2_fullcatalog.py`、输出 schema、报告。

### S3. 明确 E1-A S1/S2/S3 指标相同

- **问题：** S1/S2/S3 的指标都只在 S4 可评估集合上计算，数值完全相同；文档未显式说明，读者可能误以为是三套独立证据。
- **建议：** 在 E1 结果 JSON 加 `metrics_same_evaluable_set=true` 或备注“S1/S2/S3 的指标值相同，差异仅在分母/排除原因”；报告只把 S4 作为指标主表，S1/S2/S3 作为用户覆盖分层。
- **影响模块：** `p3_e1_fixed100.py`、报告。

### S4. E1-A Diversity 也报告 n_u 分布

- **问题：** E1-A 的列表长度 `L_u=min(20,m_u)`，m<20 时 n_u=m，和 n_u=20 的多样性均值不可直接平均比较；当前只对 E1-B/E3 要求报告 n_u 分布。
- **建议：** 所有 Diversity 计算都输出 `n_u` 分布（min/median/mean/max）与 `not_computable_users`；E1-A 至少按 `m<20` / `m≥20` 分组报告。
- **影响模块：** `p3_common.py`、`p3_group_metrics.py`、报告。

### S5. Novelty 的“概率”表述

- **问题：** `p_b=(c_b+1)/363,293` 在 E2 的 36,044 目录上总质量为 1.0069（2,509 本阶段四外图书也获得 `1/363,293`），不是严格概率分布。
- **建议：** 保留固定分母 363,293（跨实验可比），但改称“平滑热度权重”或注明“总质量不为 1，仅作 Novelty 打分”；如坚持概率解释，E2 需单独分母 `213,559+36,044=249,603`，但会破坏跨实验固定分母，不推荐。
- **影响模块：** `p3_metric_definitions.md`、`p3_common.py` 注释、报告。


### S6. 修正“E2 为 35,306 口径对应每用户候选集”的表述

- **问题：** `p3_metric_definitions.md` §1 把 35,306 说成“口径对应每用户候选集”，35,306 是用户数，不是候选数。
- **建议：** 改为“35,306 名有画像用户；每用户可用语义候选 31,895–36,043 本；评估使用 P2 已保存 Top-20”。
- **影响模块：** `p3_metric_definitions.md`。

### S7. 基线复现检查覆盖 8 项指标与逐用户校验

- **问题：** 清单写“复现 Recall/HR/NDCG/MRR”，未明确 MRR@10/20 与逐用户；本轮实测 8 项全部 0.0。
- **建议：** 复现检查输出 8 项指标（Recall/HR/NDCG/MRR @10/20）的 saved/recomputed/diff；同时抽查/全量核对逐用户指标与候选数 100；记录 `actual_max_abs_diff=0.0`。
- **影响模块：** `p3_baseline_reeval.py`、`p3_validate.py`、报告。

### S8. 明确 Windows 无 `resource` 模块

- **问题：** 本轮复现时 `import resource` 在 Windows Python 3.11 报 `ModuleNotFoundError`。
- **建议：** P3 峰值 RSS 用 `psutil.Process().memory_info().rss` 定时采样；不要使用 `resource.getrusage`。清单中“记录峰值 RSS”应写明实现方式。
- **影响模块：** `p3_common.py`、所有运行脚本。

---

## 3. 可选优化（O）

### O1. 配对差值增加 bootstrap 置信区间

- 对 E3 vs Popularity/LightGCN、E1-A vs 基线，可在逐用户差值上做 paired bootstrap（固定 seed），报告均值差与 95% CI；不改变主指标，只增强稳健性。
- 影响：`p3_group_metrics.py`/报告；可选。

### O2. 基线进程内存优化

- 只读 `train_positive.csv` 与候选 pkl；构图后 `del splits/pos/tr_local/An` 中不再需要的对象；`gc.collect()`；`torch.set_num_threads(1)`；`torch.inference_mode()`。
- 影响：`p3_baseline_reeval.py`；建议与 M5 一起落实。

### O3. 同分规则双规则敏感性

- 对并列严重的场景（全 0 分尾部、clip 并列），额外用另一套 tie-break 计算敏感性并披露，不替换主结果；当前 E2 评估用户受影响为 0，可只做小规模核对。
- 影响：`p3_validate.py`/报告；可选。

### O4. 输出更多审计元数据

- 每个结果 JSON 记录输入哈希、脚本版本/参数快照、运行时间、峰值 RSS、可用内存最低值、`clip` 条数、`m` 分布、`n_u` 分布；便于追溯。
- 影响：`p3_finalize.py`/metadata；可选但推荐。

---

## 4. 修订优先级建议

| 优先级 | 条目 | 建议完成时点 |
|---|---|---|
| P0（编码前） | M2、M7 | P3-1 前；否则指标实现/文档依据不可靠 |
| P0（运行前） | M5、M4 | P3-2 前；内存安全与逐用户基线 |
| P0（E1/E3 前） | M3 | P3-3/P3-5 前；否则结论会被机械命中/结构性零命中误导 |
| P0（E2 前） | M1 | P3-4 前；保持 P2 输出不被改写 |
| P1（若执行可选模块） | M6 | 执行 E3b/E2 探索性对照前；否则移出范围 |
| P1 | S1–S8 | 可与对应模块同步 |
| P2 | O1–O4 | 主流程完成后按需 |

---

## 5. 修订后的预期效果

- E1-A/E1-B/E3 的“纯语义能力”与“协议保底/尾部/回退/结构性零命中”完全分离，报告不会把构造必然值当成模型效果。
- E2 评估的是 P2 已验收推荐列表本身，clip 只影响分数校验，不改变推荐顺序；同时保留 3 名非评估用户/0 名评估用户的敏感性证据。
- 阶段五基线既有汇总复现，也有逐用户明细，可支撑配对差值与独立复算。
- 指标 JSON 的 numerator/denominator 语义统一，独立校验可复算。
- 低内存环境下基线进程有明确启动/中止阈值与内存优化，降低系统不稳定风险。
