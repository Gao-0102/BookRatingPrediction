# P3 文档修订报告（M1–M7 / S1–S8 / 配置设计 / 执行顺序）

> 日期：2026-12-28
> 范围：仅修订 P3 相关 Markdown 文档；不创建 `p3/` 目录与 `p3_config.json`，不编写/运行 P3 代码，不触碰任何 P1/P2、阶段四/五/六产物与系统环境。
> 依据：`p3_preimplementation_review.md`、`p3_implementation_corrections.md`、`p3_execution_readiness.md`（三份审查报告未修改，保留为历史审查记录）。

---

## 1. 总体结论

- **M1–M7 全部完成**，**S1–S8 全部落实**；`p3_config.json` 配置设计完整（12 类内容 + 协议表 + 预期快照 + 输入哈希），已写入实施清单第 4 节并在评估方案第 11.1 节列出对应关系。
- P3-0 至 P3-7 的执行顺序、阶段名称、输入输出、验收门槛与依赖关系在三份文档中已统一，并明确“每阶段完成后停止等待人工验收、不自动连续执行、后续阶段只使用前面已验收产物、P3-7 独立校验不复用同一套计算逻辑”。
- 实际修改文件仅 3 个（均为 P3 设计文档），新增报告 1 个；**未触碰任何禁止修改的文件**。
- 所有历史人数、分布、敏感性、边界上限数字均改为“2026-12-28 审计快照，仅供运行时核对”，明确不得写死为运行结果，不一致时报告并停止相关评估。
- **P3-0 可以开始执行**（人工确认本报告与三份修订文档后，下一条任务直接进入 P3-0）。

---

## 2. M1–M7 完成情况

| 编号 | 要求 | 状态 | 落实位置与要点 |
|---|---|---|---|
| M1 | E2 保留 P2 原始推荐顺序 | **完成** | `p3_evaluation_plan.md` §0.8、§3.2、§5.1、§11.3；`p3_implementation_checklist.md` §3.1、§3.5、§4、§6、§7.3。固定 `use_saved_p2_order=true`、`clip_applied=true`、`clip_tie_reorder_applied=false`；clip 仅校验/敏感性；不写回 P2、不生成重排文件；`p3_common.py` 不提供 E2 重排接口；敏感性数字（3 名全局用户/6 个名次/0 名评估用户）标注为快照，运行时重新计算 |
| M2 | 统一指标定义与元数据 | **完成** | `p3_metric_definitions.md` §2.1、§2.3、§5（公式 + 字段表）；`p3_evaluation_plan.md` §3.4；`p3_implementation_checklist.md` §3.1、§3.2、§6、§7.4。Precision：`numerator=总命中数`、`denominator=N×K`、`denominator_kind=users_x_k`；Recall 宏平均：`numerator=sum(hits/P_u)`、`denominator=N`、`denominator_kind=users`；明确禁止 `sum(hits)/sum(P)` 作为通用宏平均；全指标恒满足 `value == numerator/denominator` |
| M3 | 明确 E1/E2/E3 评估边界与机械检查 | **完成** | `p3_evaluation_plan.md` §4.2（E1-A 主比较 `S4∩{m≥20}`、S4 补充、S5 单独且机械值不作能力解释）、§4.3（E1-B 四类分层、目标无语义仅 `tail_protocol_only`、第 4 类结构性零命中）、§6.3（E3 六类、主子集第 2 类、整体上限说明）；`p3_implementation_checklist.md` §3.1/§3.4/§3.6/§4（`layering`）/§5/§7.4（机械边界校验）。实际人数运行时重算，与快照不符则报告并停止 |
| M4 | 增加逐用户基线结果 | **完成** | `p3_implementation_checklist.md` §2、§3.3、§5（P3-2）、§6.2、§7.4 第 20 项；`p3_evaluation_plan.md` §4.4、§11.2/§11.3。新增 `p3_baseline_per_user_{validation,test}.csv`，字段覆盖要求的全部列（含 `split/user_index/protocol/user_subset/candidate_count`、8 项指标、`target_rank`、`target_is_cold_item`）；protocol 覆盖 `full100_warm`、`e1a_semantic_subset_s4`、`e1b_full100_s2`、`e3_full100_warm`；基线 JSON 记录各 protocol 的 numerator/denominator/users；阶段五 8 项历史指标只读复现核对 |
| M5 | 落实内存保护 | **完成** | `p3_evaluation_plan.md` §10、§12；`p3_implementation_checklist.md` §3.1、§3.3、§4（`resource_limits`）、§5、§8。轻量 0.35/0.20 GB；LightGCN 基线 0.80/0.35 GB、RSS >1.0 GB 记录并停止；psutil 采样；独立进程、只读 train/候选、`inference_mode/no_grad`、`set_num_threads(1)`、`weights_only=True`、释放对象 + `gc.collect()`；不结束未知进程、不清理历史文件 |
| M6 | 移除 E3b 与 E2 全目录探索性实验 | **完成** | `p3_evaluation_plan.md` §5.4、§6.4、§8.2、§13.1；`p3_implementation_checklist.md` §1、§3.5/§3.6、§4（`optional_modules` 全为 false）、§5（P3-6 验收）、§7.4 第 25 项。标注“未执行、后续可选研究”；未来如实施必须单独定义 `protocol=full_catalog_exploratory`；禁止混用 `book_index` 与 `bx_book_id` |
| M7 | 全面修复指标定义文档 | **完成** | `p3_metric_definitions.md` 全文重写：清除全部空表/残片，公式独立成块，表格单元格内数学竖线改用 `\lvert`/`\rvert`（无未转义竖线）；三份文档表格列数一致性脚本检查通过（0 处不匹配） |

---

## 3. S1–S8 落实检查

| 编号 | 要求 | 状态 | 落实位置 |
|---|---|---|---|
| S1 | E1-A 输出全部 m 条；E1-B 输出全部 100 条；E3 至少 Top-20 | **完成** | 清单 §3.4/§3.6、§6.2；方案 §11.2；校验第 12 项核对行数（E1-A = m、E1-B = 100、E3 = Top-20） |
| S2 | E2 per-user 仅可评估用户；另存 `p3_e2_descriptive_all_profiles.json` | **完成** | 方案 §5.2、§11.2；清单 §2、§3.5、§6.2、§7.3 第 13 项 |
| S3 | E1-A S1/S2/S3 使用一致可评估集合，S4 为主表，其余作覆盖/排除说明 | **完成** | 方案 §4.2；清单 §3.4、§6.1（`metrics_same_evaluable_set=true`）、§7.2 第 10 项 |
| S4 | Diversity 输出 `n_u` min/median/mean/max 与 `not_computable_users` | **完成** | 指标定义 §3.2、§5；方案 §3.4；清单 §3.1/§3.7、§6.1、§7.4 第 23 项；E1-A 按 `m<20`/`m≥20` 分组 |
| S5 | Novelty 改称“平滑热度权重”，不称严格概率分布 | **完成** | 指标定义 §3.3、§5、§7；方案 §3.4；清单 §3.1、§4（`novelty_weight.name`、`strict_probability=false`） |
| S6 | 明确 35,306 是有画像用户数，非候选数 | **完成** | 指标定义 §1；方案 §5.1；清单 §3.5 |
| S7 | 基线复现 8 项指标、逐用户指标、每用户候选数 100 检查 | **完成** | 清单 §3.3、§5（P3-2）、§7.4 第 20 项；方案 §4.4、§9 第 13 项 |
| S8 | Windows RSS 使用 psutil，不用 `resource` | **完成** | 方案 §10；清单 §3.1、§3.2 第 12 项、§4、§8 |

---

## 4. 配置设计完整性

实施清单第 4 节给出 `p3_config.json` 完整结构（本轮不创建），覆盖任务书要求的全部 12 项：

| # | 要求内容 | 配置字段 | 状态 |
|---|---|---|---|
| 1 | 配置版本和协议版本 | `config_version`、`protocol_version`、`metric_definitions_version` | 完整 |
| 2 | 各实验用户集合定义 | `user_sets.status_priority`、`user_sets.definitions`（S1–S5、`S4_m_ge_20`） | 完整 |
| 3 | 候选集来源及过滤规则 | `candidate_sources`（E1/E3 pkl + SHA256 + 不改候选策略；E2 目录、排除规则、P2 Top-20 来源） | 完整 |
| 4 | 目标图书是否有语义的判断依据 | `target_semantic_rule`（`book_index→bx_book_id→P1 映射`，并与覆盖表字段核对） | 完整 |
| 5 | m 的计算方式 | `m_definition` | 完整 |
| 6 | 预期用户人数（仅运行时核对） | `expected_snapshot`（`purpose=runtime_verification_only_not_fixed_results`，含状态、子集、四类/六类、m 分布、分组、边界上限、clip 敏感性参考） | 完整 |
| 7 | E1/E2/E3 用户分层规则 | `layering`（E1A 主/补/单独；E1B 四类；E3 六类与主子集 layer_2） | 完整 |
| 8 | E2 使用 P2 保存顺序约束 | `e2_order`（`use_saved_p2_order=true`、`clip_tie_reorder_applied=false`、`write_back_to_p2=false`、`alternative_reordered_file=false`） | 完整 |
| 9 | clip 与 tie reorder 设置 | `clip_and_tie`（E1/E3 实时 `bx_book_id` 升序；E2 不重排；基线 `book_index` 升序） | 完整 |
| 10 | 资源保护阈值 | `resource_limits`（轻量 0.35/0.20 GB；基线 0.80/0.35 GB、RSS 1.0 GB；psutil） | 完整 |
| 11 | E3b 是否启用 | `optional_modules`（E3b、E2 探索性、全目录探索均为 false；未来协议 `full_catalog_exploratory`） | 完整 |
| 12 | 输入文件路径及哈希校验要求 | `inputs`（14 个关键只读输入路径/角色/SHA256）、`input_hash_check`（P1/P2 manifest、运行前后复核） | 完整 |

另含 `protocols` 表（16 个协议：基线 4 个含 `full100_warm`、E1-A 2 个、E1-B 2 个、E2 1 个、E3 7 个），逐协议登记用户集合、候选规则、是否纯语义、是否回退与角色，使脚本无需运行时临时解释用户/候选/目标归属。评估方案 §11.1 同步列出 12 类要求与对应配置项。

---

## 5. P3-0 至 P3-7 依赖关系统一情况

三份文档统一采用以下流程（清单 §5 为准，方案 §13.1 与 §11.2 一致）：

| 阶段 | 任务 | 前置依赖（只能用已验收产物） | 验收门槛 |
|---|---|---|---|
| P3-0 | 创建 P3 独立目录、配置、输入哈希校验 | 无（仅只读输入） | 目录/配置/`p3_input_hash_check.json`；输入哈希与审计一致；无输出冲突；配置含 12 类内容 |
| P3-1 | 公共指标函数与指标自检 | P3-0 配置 | 自检 12 项通过；阶段五 `rank_user` 8 项指标对照差 ≤1e-12 |
| P3-2 | 阶段五基线只读复现及逐用户基线生成 | P3-0、P3-1 指标函数 | 8 项指标复现差 ≤1e-5；每用户候选 100；逐用户 CSV 4 个 protocol；内存 ≥0.8 GB 独立进程 |
| P3-3 | E1-A / E1-B | P3-0–P3-2（含逐用户基线） | 分层人数与快照一致；主比较 `S4_m_ge_20`；S5 机械值、E1-B 四类校验通过；输出行数 m / 100 |
| P3-4 | E2 | P3-0–P3-3（含基线、分层工具） | 保留 P2 顺序；无重排文件；per-user 仅可评估；全量描述统计文件 |
| P3-5 | E3 | P3-0–P3-4（含逐用户基线、E1 结果对照） | 六类人数一致；第 4 类全 0；无画像与 Popularity 逐用户一致；配对差值完整 |
| P3-6 | Diversity、Novelty 等补充指标（含分组） | P3-3/4/5 结果 | 分组人数一致；`n_u` 分布字段齐全；未执行探索性全目录对照 |
| P3-7 | 独立校验、汇总和最终报告 | 全部前序产物 | 独立实现路径校验全部通过；哈希未变；manifest 完整；报告数字与 JSON 一致 |

共同约束已写入两份文档：每阶段完成后停止等待人工验收；不自动连续执行；不覆盖历史阶段产物；P3-7 独立校验不复用实验代码同一套指标实现；测试集为主报告、验证集为参考报告。

---

## 6. 实际修改文件与哈希

### 6.1 修改的文件（仅 3 个 P3 设计文档）

路径相对 `项目代码/model_datasets/stage_semantic/`：

| 文件 | 修改前 SHA256 | 修改后 SHA256 | 大小（前→后，bytes） | 修订内容 |
|---|---|---|---|---|
| `p3_evaluation_plan.md` | `aaaa72a4c0740ee3b43f1f686e779649952514c0277a8b483d859fd3b263d367` | `42845da5af1b498accdb3c192ae169b59c93a017a8c93fc57e9196a99ebe278a` | 36,498 → 54,370 | M1/M3/M5/M6、S1–S6、配置设计、快照口径、执行顺序 |
| `p3_implementation_checklist.md` | `d33ece98bbffc14429161e05d2a01376d1d6f900ccd591e5eafe1e7313a8b26c` | `ccff9c73fd2bfdacdc9ddb551302516a50000dfb43853ed795b9f39ebd83f4c9` | 25,280 → 51,011 | M1–M6、S1–S8、配置设计、逐用户基线、P3-0–P3-7 门槛、校验清单、资源规范 |
| `p3_metric_definitions.md` | `c6ca2f951b051ca7e23948cec05b3944756ecf5e0fc110936ebba70374d2210c` | `9609badadb0c831d04f60f57dc3d44add71f072b5ac1d3fd9d97330519b87d72` | 16,088 → 21,546 | M2/M7、S4/S5/S6，全文重写修复表格/公式 |

### 6.2 新增文件（仅 1 个）

- `stage_semantic/p3_document_revision_report.md`（本报告）。

### 6.3 未修改的 P3 文档（哈希保持不变）

| 文件 | SHA256 |
|---|---|
| `p3_data_protocol_audit.md` | `1d1f868ddcaa4d559e1554b64bf10fba1446edf236dd743761dcbfe292c39676` |
| `p3_preimplementation_review.md` | `141339e062a43a0627c004040560a9d5c0324069327311881d97b968669c5294` |
| `p3_implementation_corrections.md` | `af1cbe96e2baae1d1e99575d3a0d9fedae66302adf35b5fe0cf74257b7331253` |
| `p3_execution_readiness.md` | `bf8e2091bd4b39f2e7cd9ce26b0101d88b4eb4ba8fb1806d8587c2a927974d28` |

### 6.4 修改前后全量核对（禁止修改项检查）

- 修改前对 `项目代码/model_datasets/` 全部 **623 个文件**生成 SHA256 快照；修改后重新计算比对：
  - 变化文件：**3 个**（上表三份 P3 设计文档）；
  - 新增文件：**1 个**（本报告；不计入修改前快照对比时为快照后新增）；
  - 删除文件：**0 个**；
  - 其余 **620 个文件哈希全部一致**，包括 P1 清单 31 个文件、P2 清单 23 个文件、阶段四/五/六全部产物、固定候选 pkl、checkpoint、`p3_data_protocol_audit.md` 等。
- `stage_semantic/p3/` 目录仍不存在；未创建 `p3_config.json`；未编写/运行任何 P3 脚本；未安装/卸载依赖；未触碰 Docker、Kafka、MySQL、HDFS、系统业务代码。
- Git 状态：`model_datasets/` 整体为未跟踪目录（未纳入版本库），因此以 SHA256 快照对比作为变更证据；仓库中其他已跟踪文件无改动。
- 结论：**未触碰任何禁止修改的文件**。

---

## 7. 未完成/受限事项

- 无未完成的必须项；M1–M7、S1–S8、配置设计、执行顺序统一均已落实。
- 本轮按任务书要求**未**创建 `p3_config.json` 与 `stage_semantic/p3/`（留给 P3-0）；配置中哈希值为审计快照，P3-0 写入前需重新计算核对。
- 三份审查报告（`p3_preimplementation_review.md`、`p3_implementation_corrections.md`、`p3_execution_readiness.md`）保留原文，其中“建议修订”等表述为历史记录，不再代表当前设计状态；当前有效规则以本次修订后的三份文档为准。

---

## 8. 启动结论与停止条件

- **P3-0 可以开始执行**：文档矛盾已消除，配置设计完整，输入/输出/验收条件一致，无阻断启动的问题。
- P3-2 启动前仍需另行确认当时系统可用内存 ≥0.80 GB（不足则先释放内存或仅做只读校验）；P3-1 及之后按清单第 5 节逐阶段验收，不自动连续执行。
- 本轮到此停止：等待人工确认三份修订文档与本报告；确认后下一条任务直接进入 P3-0，不再安排新一轮全面审查。
