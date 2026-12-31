# P4-Admin-3 定向核实报告：C2 数据管线图数据口径

- 核实时点：2026-12-31
- 核实范围：仅 C2 数据管线图（`BX 评分清洗 5 阶段`，`GET /api/admin/data/pipeline` → `etl_metrics`）
- 结论：**C2 五个数字均逐项可溯源、彼此自洽，且与当前 MySQL `bx_ratings_clean`（383,793 行）一致；与 Stage 4 最新验收审计的差异来自不同数据处理阶段、不同快照与不同统计口径，不是「同一口径用了旧数据」。按任务要求保留 C2 原数据，只在图表说明中明确标注来源、口径与差异，避免误读为同一批数据的连续处理结果。**

## 1. C2 五项的真实来源、生成时间与口径

来源表：MySQL `etl_metrics`，`stage='bx_raw2clean'`，`run_id='clean-bx-20261207-083657'`，生成日期 **2026-12-07**（Spark 清洗脚本 `bigdata-lab/p_book/spark/clean_bookcrossing.py` 的静态记账；入库表 `bx_ratings_clean` 由此批次写入）。

| C2 显示项 | metric_name | 数值 | 真实统计口径 |
|---|---|---:|---|
| 原始评分 | `ratings_in_raw` | 1,149,780 | 归档 `Ratings.csv` 全量数据行 |
| 0 分隐式评分（删除） | `ratings_implicit_0_dropped` | 716,109 | `raw − explicit`（实测原始 0 分行恰为 716,109 条） |
| 显式评分 1–10（保留） | `ratings_explicit_1_10` | 433,671 | Spark 按 `Book-Rating` 转 int 后 `between(1,10)` 过滤（不校验 ISBN 是否为空） |
| ISBN 未匹配（剔除） | `ratings_unmatched_isbn` | 49,878 | `explicit − joined` 的差额：含 ISBN 未匹配、空 ISBN（24 条显式行）及 (user,isbn) 重复去重（15 对） |
| 清洗后入仓 | `ratings_joined_clean` | 383,793 | 显式评分与 `bx_books_clean`（270,930 本）按规范化 ISBN 内连接，再按 `(user_id, isbn)` 去重 |

自洽校验：1,149,780 − 716,109 = 433,671；433,671 − 383,793 = 49,878。当前 MySQL 实测 `bx_ratings_clean` 383,793 行（rating∈1–10、无重复 user-isbn），`bx_books_clean` 270,930 行，`bx_users_clean` 278,189 行，与 C2 一致。

## 2. 与 Stage 4 最新验收审计的对照

Stage 4 最新验收审计文件：`项目代码/model_datasets/stage4_ncf/reports/interaction_data_audit.json`（生成 **2026-12-25 16:20**，读 `processed/explicit_ratings.csv`，由 `build_datasets.py` 生成；`stage4_report.md` 正文引用同一审计）。

| 项目 | C2 / Spark 清洗（2026-12-07） | Stage 4 NCF 审计（2026-12-25） | 差异 |
|---|---:|---:|---:|
| 原始评分 | 1,149,780 | 1,149,780（data_quality_report） | 0 |
| 0 分隐式 | 716,109 | 716,078（另列非法 55，其中 31 条实为 0 分且 ISBN 为空） | −31（分类先后不同） |
| 显式评分 | **433,671** | **433,632** | **−39** |
| 已关联 | **383,793** | **384,074** | **+281** |
| 未关联 | **49,878** | **49,558** | **−320** |

差异归因（已逐项实测/复算）：

1. **同一原始快照**：两者均源自同一归档 `Ratings.csv`（1,149,780 行，原始 0 分实测 716,109 条）。
2. **显式评分 −39 = 空 ISBN 显式行 24 条 + 重复 (user,isbn) 去重 15 条**：Spark 只按评分 1–10 过滤，空 ISBN 行先计入显式、关联时失配；`build_datasets.py` 先把空 ISBN 计为非法（55 条，其中 24 条评分 1–10、31 条为 0 分），并在写 `explicit_ratings.csv` 前按首条去重 15 对 → 433,647 → 433,632。
3. **已关联 +281 / 未关联 −320**：关联书目与规则不同——Spark 对清洗后的 `bx_books_clean`（270,930 本，含 ISBN 格式校验剔除 115 条）按规范化 ISBN 精确内连接；建模口径使用 `build_datasets.py` 统一书目（270,997 本，多 67 本）并做 ISBN-10/13 变体映射。同时两套对「未关联」定义不同：Spark 的 49,878 是差额（还含重复去重与空 ISBN），Stage 4 的 49,558 是显式去重后无 `bx_book_id` 的未关联记录数。
4. **文件级小出入（如实记录）**：`stage4_report.md` 正文写显式 433,630 / 未关联 49,556，与其同目录 `interaction_data_audit.json`（433,632 / 49,558）及 `explicit_ratings.csv` 实测（433,632 行，其中带 `bx_book_id` 384,074、无 `bx_book_id` 49,558）差 2 条；JSON 与 CSV 互相印证，以 JSON/CSV 为准。
5. **数据快照时点不同**：C2 是 2026-12-07 的课程阶段四批处理清洗记账；Stage 4 审计是 2026-12-25 的建模阶段四预处理结果，两者不是同一处理流程的连续结果。

## 3. 处置与验证

- **保留原数据**：C2 五条数值、`admin_api.py`、数据库、原始数据、历史实验资产均未修改。
- **说明补正**：仅修改 `bigdata-lab/web/src/admin/AdminData.vue` 中 C2 的 `note`（并同步顶部注释），写明来源（etl_metrics / clean_bookcrossing.py / run id / 日期 / 入仓表）、各项口径（含第 4 项 49,878 为差额而非仅 ISBN 未匹配），并明确标注与建模阶段四 NCF 审计（433,632 / 384,074 / 49,558）为不同口径、不可直接对照。
- **构建与测试**：`npm run build` 成功并重建 frontend 容器；复跑 `run_p4_admin_3_ui.py` **56/56 通过**（含 `C2.funnel_values_match_api`、`C2.ol_separate_card`），测试账号残留 `admin_rows_left=0`。

## 4. 结论

C2 属「不同口径 + 不同处理阶段/快照」，非同一口径的旧数据；保留原数据并在图表说明中标注来源与口径差异即可满足要求。后端统计 API、数据库、原始数据与历史实验资产零改动。

> 后续如需在管理员端并列展示两套口径（Spark 入仓口径 vs 建模统一书目口径），需另行立项并先评审 API 口径，不在本次核实范围内。
