# P4-Admin-4（阶段 C）实施报告：管理员后台 5 张 P1 图表

- 实施日期：2026-12-31
- 依据：`design/admin_dashboard_implementation_plan.md` 阶段 C（C4、C5、C12、C16、C17 五张 P1 图表）+ `design/admin_visualization_metric_catalog.md`
- 范围：仅前端展示与既有 API 接入；**未修改** `admin_api.py`、数据库、Worker、推荐算法、历史资产与 P4-7 业务流程
- 状态：5 张 P1 图表全部完成，已停止，等待人工验收

## 1. 完成情况

| 页面 | 图表 | 展示形态 | 数据来源（已有真实接口） | 状态 |
|---|---|---|---|---:|
| 数据分析 | C4 用户—图书交互稀疏度 | 三口径并列指标卡（平台清洗库 / NCF 实验 / LightGCN 训练图） | `GET /api/admin/data/pipeline` → `sparsity_calibers` | ✅ |
| 数据分析 | C5 图书语义/特征覆盖 | 环形图（36,044 / 270,930）+ 指标卡 | `GET /api/admin/data/pipeline` → `semantic_coverage` | ✅ |
| 推荐模型分析 | C12 推荐目录覆盖 | 分组横向条形（distinct_books）+ 分组明细表 | `GET /api/admin/rec/coverage` | ✅ |
| 系统运行分析 | C16 Worker 处理量趋势 | 按小时/按日切换的堆叠柱状图（按 status 堆叠） | `GET /api/admin/system/worker-throughput?granularity=hour|day` | ✅ |
| 系统运行分析 | C17 任务失败原因分布 | 错误类型横向条形 + 脱敏明细表 | `GET /api/admin/system/task-failures` | ✅ |

## 2. 图表与 API 对照（真实字段，未猜测）

| 图表 | 使用字段 | 关键口径与展示约束 |
|---|---|---|
| C4 | `caliber_library{users,books,interactions,density,sparsity}`、`caliber_ncf_audit{n_users,n_books,linked_ratings,density,sparsity}`、`caliber_lightgcn_graph{n_users_graph,n_items_graph,n_edges,density}` | 三口径**并列、不合并、不取平均**；密度 = 交互 ÷ (用户×图书)，稀疏率 = 1 − 密度；LightGCN 为评分≥8 训练正向边，API 未返回稀疏率时显示「—（API 未返回）」不补算 |
| C5 | `semantic_vectors`、`ratio_vectors_over_all_books`、`feat_books`、`semantic_profile_users`、`gap_note`、`counts.bx_books_clean` | 分母写死 270,930；向量 36,044（13.3%）；feat_books 7,312（评分≥8 高质量书）；`feat_books` 内向量覆盖为 **null → 显示「—（不可算，GAP-3）」不填 0** |
| C12 | `groups[*].{batches,items,users,users_by_type,items_per_user,distinct_books,user_coverage_ratio,user_coverage_space}`、`computed_at`、`gap_note`、`cache` | 按 `model_id` 分组、不合并；用 `distinct_books` 绝对数（不用条目总数代替）；**图书覆盖率比率/孤儿条目数按 API GAP-6 显示「—」**；`computed_at` 与缓存说明展示在图注 |
| C16 | `throughput`、`by_status`、`granularity`、`total_processed`、`last_sent_at` | 柱高 = 各时段事件数，按 status 堆叠；切换小时/日用 `granularity` 真实重查；注明 merged 计入处理量、时间戳为合并时刻、吞吐 ≠ 批次数、无心跳不判断存活 |
| C17 | `failed_total`、`error_type_counts`、`items[{outbox_id,event_id,retry_count,error_type,error,failed_at}]`、`payload_note`、`empty` | 0 失败时显示「无失败任务（空结果）」；不返回/不展示 payload 原文；error 服务端截断 ≤200 字符；当前失败样本为 P4-5.1 测试注入（event_id 前缀 p45t/p451t），页面已如实注明不代表线上真实故障率 |
| C12 热门集中度 | —（API 无逐 book_id TopN 分布字段） | **本阶段不展示、不臆造**；图注明确写明需逐 book_id TopN 分布、已验收 API 未提供。见 §6 已知限制 |

## 3. 修改文件清单

| 文件 | 变更 |
|---|---|
| `bigdata-lab/web/src/admin/AdminData.vue` | 新增 C4 三口径指标卡、C5 环形图+指标卡及对应样式；导入 `fmtPct` |
| `bigdata-lab/web/src/admin/AdminModels.vue` | 新增 C12 横向条形图+分组明细表、`cov` 资源与口径说明 |
| `bigdata-lab/web/src/admin/AdminSystem.vue` | 新增 C16（粒度切换 + 堆叠柱）与 C17（失败类型条形 + 明细表 + 空态） |
| `bigdata-lab/web/test_p4_admin_4_ui.cjs`（新建） | P1 图表浏览器测试 34 项 |
| `bigdata-lab/model_datasets/admin_dashboard/tests/run_p4_admin_4_ui.py`（新建） | P1 UI 测试编排（建临时管理员→运行→清理） |
| `bigdata-lab/web/test_p4_admin_3_ui.cjs` | 仅同步数据页 ECharts 实例计数断言 2→3（新增 C5 图表） |
| 截图 `reports/screenshots/admin_{data,models,system}_p1.png`、`admin_models_c12_p1.png` | 浏览器实测截图 |

**未修改**：`app/admin_api.py`、`app/auth_api.py`、数据库表/数据、Worker、推荐算法/模型/checkpoint、历史实验资产、`router.js`/`App.vue`、普通用户端 8 Tab。

## 4. 空态 / 异常状态

- 加载态与接口失败态复用 `useAdminResource` + `ChartCard`（失败卡片提供重试按钮；401/403 经既有 `refreshAuth` 交由 AdminLayout 展示登录引导/403 页，无重复权限逻辑）。
- 空态验证：拦截 `system/task-failures` 返回 `empty=true, failed_total=0` → 页面显示「无失败任务（空结果）」；拦截 `rec/coverage` 返回空 groups → 显示「暂无推荐批次覆盖数据（空结果）」。
- 失败态验证：拦截 `system/worker-throughput` 返回 500 → 显示「加载失败（HTTP 500）」+ 重试；取消拦截点重试后图表恢复（画布数量回到 4）。
- 所有 null 值（`feat_books_vector_coverage`、`book_coverage_ratio`、动态组 `user_coverage_ratio`、LightGCN `sparsity`）均以「—」+ 原因展示，不填 0。

## 5. 数据口径核对结果

- C4：三口径数值全部来自 API 实时响应，卡片逐项与 `sparsity_calibers` 核对一致；页面无「合成单一密度」表述。
- C5：环形两段值 = `[semantic_vectors, bx_books_clean − semantic_vectors]`，与 API 逐值一致；GAP-3 文案与 API `gap_note` 一致。
- C12：条形图三个值 = `groups.{rec.semantic_dynamic, rec.popularity, rec.semantic_p2_top20}.distinct_books`（实测 249 / 20 / 32,950），与 API 一致；未合并组、未用 entries 总数替代 distinct_books；展示 `computed_at`。
- C16：小时视图 6 个时段、按日视图 2 天的堆叠合计逐桶等于 API `throughput`；切换后重新请求 `?granularity=day` 并更新图表。
- C17：横条 = `error_type_counts`（AttributeError 1 / KeyError 1），明细行数 = `failed_total`（2），明细字段仅白名单键；失败样本测试注入说明已展示。

## 6. 已知限制

1. **C12 无帕累托/热门集中度**：目录原设想 C12 含「Top10 书目占比」，但已验收 API `/rec/coverage` 仅返回分组聚合，没有逐 `book_id` 的 TopN 分布字段；本阶段按「不猜字段、不改后端」原则仅展示分组 `distinct_books` 与分组明细，并在图注与测试断言中明确「不展示、不臆造」。若后续需要，需另立项评估 API 扩展。
2. **C12 图书覆盖率比率不可算（GAP-6）**：`t_rec_item.book_id` 与书目 `isbn` 主键无映射表，只能展示 `distinct_books` 绝对数。
3. **C5 `feat_books` 内向量覆盖不可算（GAP-3）**：库内无映射表，显示「—（不可算）」。
4. **C16 数据点较少**：当前 outbox 有 `sent_at` 的任务集中在 2 天（小时 6 桶），图形较稀疏属真实数据状态。
5. **C17 失败样本为测试注入**：本阶段验收时 2 条均为 P4-5/P4-5.1 测试脚本注入（p45t_fail1 / p451t_m2broken），页面已注明不代表真实线上故障率。**后续定向核实（2026-12-31）确认其为回归测试残留并已清理，C17 现为「无失败任务（空结果）」空态，详见 `p4_admin_4_c17_failures_verification.md`。**
6. ECharts 仍为全量引入（约 1.2 MB 构建产物），沿用阶段 B 现状，未在本阶段改动打包策略。

## 7. 测试结果

| 测试 | 结果 |
|---|---:|
| **P4-Admin-4（P1 图表）UI 测试** `run_p4_admin_4_ui.py` | **34 / 34 通过** |
| P4-Admin-3（P0 图表）UI 回归 `run_p4_admin_3_ui.py` | 56 / 56 通过 |
| P4-Admin-2 API 回归 `test_p4_admin_2.py` | 117 / 117 通过 |
| P4-Admin-1 API 回归 `test_p4_admin_1.py` | 18 / 18 通过 |
| 测试账号残留 | `residual=[]`，`admin_rows_left=0` |

P1 UI 测试覆盖：5 张图表/卡片数值与真实 API 逐值比对、C16 小时→按日切换、C4 三口径禁合并、C5 GAP-3、C12 GAP-6 与禁止合并组、C17 白名单字段与测试注入说明、空态（C17/C12）、500 失败与重试恢复、页面切换实例数不增长、控制台零错误。

补充验证：`npm run build` 成功并重建 frontend 容器；三页截图目检通过（见 `reports/screenshots/`）。

## 8. 是否满足进入最终验收条件

满足。5 张 P1 图表（C4/C5/C12/C16/C17）已全部基于真实管理员 API 完成，口径与空态/异常状态符合指标目录与既有纪律，后端/数据库/历史资产零改动，回归全过。**本阶段完成后停止，未进入 C18 或其他 P2 图表、未扩展新管理员功能，等待人工验收。**
