# 管理员端统计 API 设计（修订版 v2 —— 统计口径/数据真实性/性能约束）

> v2 修订：按联合修订任务书补充 4.1–4.9 全部约束，第 5 节为 15 端点全字段清单。全部数据源、字段、索引基于 2026-12-30 只读查询实测；标注 ⚠️ 的为实测发现的数据缺口或环境缺口。
>
> **示例数字声明**：本文档响应示例中的数字为 2026-12-30 盘点时点的真实查询结果或占位说明，仅作**结构示例**；不代表验收时的实时统计结果。

## 0. 全局约定

- 全部端点 `GET /api/admin/*`，统一挂 `require_admin`（路由组级，权限实时性见权限设计文档 §3.1）。
- 全部为只读聚合；**admin_api.py 禁止任何写语句**（代码审查项）。
- 时间语义三字段（对应任务书 4.8）：
  - `generated_at`：本次 API 响应生成时刻（= 查询执行时刻）。**不等于业务数据更新时间**；
  - `data_updated_at`：数据最近更新时刻，**仅在能准确获得时返回**（如 outbox 类可取 `MAX(updated_at/sent_at)`）；不能准确获得时不返回该字段，不虚造；
  - `time_range`：当前统计范围（如 `{"from": null, "to": null, "note": "全量累计"}`）。
- 空态约定：聚合无数据返回 `{"value": 0, "empty": true}`；比率类无分母时返回 `null`（见 4.1）。前端渲染「暂无数据」占位。

---

## 1. 专项统计口径定义（对应任务书 4.1–4.8）

### 4.1 任务成功率（/overview）

**任务与批次是两个统计对象**：任务 = `t_event_outbox` 行（实测 155）；推荐批次 = `t_rec_batch` 行（实测 52）。一个任务最多产出一个批次（merged 任务不产出独立批次）。**禁止把批次数当任务数。**

成功率公式（v2.1 统一命名为**「已执行终态任务成功率」**）：

```
executed_terminal_success_rate = COUNT(status='success') / (COUNT(status='success') + COUNT(status='failed'))
```

- **命名约束**：该指标只描述"已进入终态的任务中成功的比例"，**不得描述为全部任务的完成率**——merged（105，正常去重终态）不在公式内，但它是绝大多数任务的实际归宿；前端标签写「已执行终态任务成功率」，同时**五个状态数量全部分别展示**（success/failed/merged/pending/processing 各自计数），不给单一"完成率"数字。
- 分母**不含** `merged`，理由：merged 表示该任务的需求已被后续任务合并执行（正常去重终态，实测占 105/155），它既不是执行成功也不是执行失败；若计入分母会把"重复行为被正确合并"误报为任务失败，严重歪曲 Worker 健康度。merged 数量单独展示。
- 分母**不含** `pending`/`processing`：未达终态，计入会瞬时虚低（Worker 正常轮询下这两个状态仅短暂存在）；两者数量单独展示。
- **空态**：分母为 0（无任务）时成功率返回 `null` 且 `empty: true`，前端显示「暂无任务」，不显示 0% 或 100%。

### 4.2 用户行为统计定义（type-distribution / daily-trend / interest-overview）

五种统计对象严格区分，不得互串：

| # | 统计对象 | 来源 | 说明 |
|---|---|---|---|
| 1 | 行为事件记录次数 | `t_behavior_event` 行计数 | append-only 事件流，含被去重的重复提交 |
| 2 | 当前有效收藏状态 | `t_user_book_state WHERE favorite_active=1` 计数 | 状态表，重复收藏不重复计数 |
| 3 | 当前有效评分状态 | `t_user_book_state WHERE current_rating IS NOT NULL` 计数 | 同一(用户,书)只一行 |
| 4 | 兴趣状态变化次数 | `t_user_interest.state_version` 或 `t_user_book_state.state_seq` | 状态跳变次数 ≠ 事件次数（同分重评、重复收藏不跳变） |
| 5 | 行为产生的推荐任务数 | `t_event_outbox` 计数 | 与 #1 不等（多事件可合并为一任务，merged 105/155） |

C6 图表同时呈现 #1（事件次数）与 #2/#3（有效状态），图例分开；**禁止把事件累计次数解释为"当前收藏数量"**。

**每日趋势时间字段**：统一用 `event_time`（客户端事件发生时间，业务语义）。`received_at` 是服务端接收时间，两者差异：正常前端即时提交时相差毫秒级；延迟/离线提交、或 BX 内部回放链路批量注入时差异可达分钟级以上。

**延迟事件对历史趋势的影响**（必须注明）：按 `event_time` 统计意味着晚到的历史时间事件会**修改已过日期的计数**——趋势图不是不可变的。缓解：图表标注「按事件发生时间统计，晚到事件会回填历史日期」；服务端负载分析（C18）用 `received_at`（不可变、append-only）互补。

### 4.3 Worker 状态真实性（/overview、/worker-throughput）

**实测结论：数据库无 Worker 心跳字段、无 worker 状态表。** `t_event_outbox` 仅含任务行，`docker` 容器状态属部署层非业务层。

因此：
- **禁止返回未经证实的 `alive: true/false`**。Worker 活动性仅返回可准确获得的事实：

```json
"worker_activity": {
  "last_sent_at": "2026-12-30T15:29:41",
  "last_success_at": "2026-12-30T15:29:41",
  "recent_task_results": [{"outbox_id": 1, "status": "success", "sent_at": "..."}]
}
```

- 前端展示「最近处理任务时间」，**不展示"运行中/已停止"徽标**（无证据支撑）。距 now 过久时前端可显示「长时间无任务处理」提示（事实陈述，非存活判断——系统空闲时也会长时间无任务）。
- 未来可选扩展（**本阶段不实施、不建表**）：Worker 轮询时 UPDATE 心跳表；记录于缺口报告。

### 4.4 评估文件读取安全（eval-summary、dynamic-eval）

**实测发现的环境缺口（⚠️ 必须解决才能实现这两个端点）**：

**模型登记表数量统一（v2.1，统计时点 2026-12-30 16:05，统计对象 = `t_model_registry` 全表）**：
- 总行数 **20**（model_id 与 model@version 均为 20 个唯一值，每模型恰一行）；
- `metrics_path_json` 非 NULL **20 行**（无一缺失）；
- `metrics_path_json` 实际有效路径总数 **22 条**（JSON_LENGTH 求和——个别行数组含 2 条路径）；
- 当前已验证评估文件数量：**API 容器内可读 = 0**（见下）；宿主机源文件层面，与推荐模型相关的核心评估文件（stage4/5/6 metrics JSON、p3、p4_5 dynamic v2）已人工确认存在，但**未经端到端读取验证的数量为 0**——"已验证"以实际读取解析成功为准，本阶段只读设计无验证动作。
- v1/v2 文档中「19 条」源自 P4-1 验收报告时点（当时登记 19 条），其后 rec.semantic_dynamic 等登记使总数增至 20——本文档统一以 **20（2026-12-30 实测）** 为准，历史报告数字不追溯修改。

**结构与环境事实**：
- `metrics_path_json` 实测结构为 **JSON 字符串数组**，元素为相对路径（如 `["model_datasets/stage_semantic/p4/p4_5/results/p4_5_dynamic_eval.json"]`），相对根**推断**为宿主机 `项目代码/` 目录（依据：全部路径顶层目录均位于 `项目代码/` 下——此推断需实施阶段首日验证，不作为已确认事实）。
- **API 容器挂载实测**：仅 `bigdata-lab -> /lab` 与 checkpoints 卷；`项目代码/`（评估文件所在）**未挂载进 API 容器**——当前容器内无法读取登记路径指向的文件。

**补充设计条件（二选一，实施阶段任务书决定）**：
- 方案 A：compose 给 api 服务追加只读挂载 `../项目代码/model_datasets:/eval_assets/model_datasets:ro`（修改 compose，需独立评审）；
- 方案 B（推荐）：预生成**评估摘要 JSON**（仅含指标数字与元信息）放入 `bigdata-lab/model_datasets/admin_dashboard/assets/`（该目录经 /lab 已在容器内），由实施脚本从源文件生成并校验哈希；API 只读 assets 目录。

**路径安全（两种方案均适用）**：
- 端点**不接受任何客户端路径参数**——读取哪个文件完全由服务端代码固定或从 `t_model_registry.metrics_path_json` 解析；
- 解析后必须 `Path.resolve()` 并校验真实路径前缀在白名单目录内（如容器内 `/lab/model_datasets/admin_dashboard/assets/` 或 `/eval_assets/model_datasets/`），越界即 403——**防御 `../` 路径穿越与符号链接逃逸**；
- 禁止读取白名单外任何系统文件。

**错误处理（不得伪造数据）**：

| 情况 | 返回 |
|---|---|
| 文件不存在 | 404 + `{"detail": "评估资产缺失: <登记路径>"}`，前端显示「暂不具备数据条件」——**绝不解释为指标为 0** |
| JSON 解析失败 | 502 + `{"detail": "评估资产格式错误"}` |
| 预期字段缺失 | 422 + 指明缺失字段名 |
| 结构/版本不兼容 | 422 + 当前解析器支持的 schema 版本说明 |

`metrics_path_json` 结构评价：字符串数组结构**足以**安全解析（每条是单一相对路径），但**相对根未在库内显式登记**——若实施阶段验证发现相对根不统一，需先在登记表补 `metrics_root` 字段或统一改写为容器内规范路径（独立小迁移），不得在 API 层猜测拼接。

### 4.5 全局兴趣聚合（v2.1：/interest-overview，替代原单用户 interest-detail）

**v2.1 撤销原 `/users/{pid}/interest-detail`**（与管理员"不读其他用户私有数据"原则矛盾，见权限设计文档 §3.4.5），原位替换为**全局聚合端点** `GET /api/admin/interest-overview`：

- **无 PID 参数、无单用户视角**：不返回任何单个用户的兴趣画像、top_interest_json 明细或行为时间线；单用户兴趣解释仅保留给用户本人（现有 /api/me/interest）。
- **返回指标（全部经 2026-12-30 只读实测验证字段存在）**：
  1. 全局有效收藏总数：`COUNT(*) FROM t_user_book_state WHERE favorite_active=1`（实测 2）；
  2. 全局有效评分总数：`WHERE current_rating IS NOT NULL`（实测 10）；
  3. 有状态用户数：`COUNT(DISTINCT user_id, user_id_type)`（实测 14）；
  4. 兴趣画像状态分布：`GROUP BY profile_status FROM t_user_interest`（实测：22 行**全部 NULL**——该字段当前未被写入，分布图为空态并注明「字段未被使用」，**不虚构分布**）；
  5. 兴趣状态版本分布：`MIN/MAX/COUNT(state_version)`（实测 min 1 / max 39）+ 按区间分桶直方图；
  6. 兴趣来源分布：`GROUP BY interest_source`（实测单值 behavior_events×22）。
- **数据真实性标注**：当前 t_user_book_state 的状态行几乎全部来自 BX 内部测试链路（platform 用户的 favorite_active=0、有效评分 0 实测）——图表注明「含验收测试流量」（对应 GAP-5），不把测试数据描述为真实用户行为。
- **字段缺口标记**：若某聚合字段实施时发现与本文档实测不符（如 profile_status 未来启用），以实时 DESCRIBE 结果为准并更新本节，不假设。

### 4.6 推荐覆盖率与来源构成（rec/coverage、rec/source-composition）

**来源分类规则（基于实测字段，非名称猜测）**——数据库字段足以区分，无数据缺口：
- 批次级：`t_rec_batch.candidate_source` ∈ {dynamic_semantic, popular_fallback, popularity, semantic_static}（4 值实测）+ `recommendation_type` ∈ {personalized, global_popularity, semantic_static_top20}；
- 条目级：`t_rec_item.is_fallback`（0/1）+ `fallback_reason`（实测值 `no_effective_semantic_interest`）。
- **区分规则**：语义个性化 = candidate_source='dynamic_semantic' AND is_fallback=0；热门回退 = candidate_source='popular_fallback' OR is_fallback=1（fallback_reason 明细展示）。**热门回退条目绝不并入语义个性化**——环形图两个扇区 + fallback_reason 可展开。

**覆盖率实测数字（v2.1 重新只读核对，统计时点 2026-12-30 16:05，对象 = t_rec_item 全表按 model_id 分组）**：

| 组 | 批次数 | 明细行数 | 用户数 | 每用户条数 | COUNT(DISTINCT book_id) |
|---|---|---|---|---|---|
| rec.semantic_dynamic | 50 | 1,000 | 27（bx 9 + platform 18） | 恒 20 | 176 |
| rec.popularity | 1 | 940,400 | 47,020 | 恒 20 | **20** |
| rec.semantic_p2_top20 | 1 | 706,120 | 35,306 | 恒 20 | 32,950 |

**940,400 的解释（修正 v2 错误）**：940,400 = **47,020 BX 用户 × Top20**（恒定每用户 20 条，实测整除）。v2 文档中「3,305 用户 × Top10」是**旧表 `t_recommendation`** 的数字（3,305×10=33,050），与 P4-3 批次无关——两套数字此前混淆，v2.1 已修正，覆盖率统计对象仅限 t_rec_item/t_rec_batch，与旧表无关。

**图书覆盖率口径（v2.1 重大修正）**：
- 分子 `COUNT(DISTINCT book_id)` 可靠可算（上表）。
- **分母当前不可靠**：`t_rec_item.book_id` 为 `bx_book_id` 数字空间（book_id_type='bx_book_id' 实测），而 `bx_books_clean` 与 `feat_books` 的主键均为 **isbn**（实测 SHOW COLUMNS），**库内不存在 bx_book_id→书目全集的映射表**。因此 v2 的「分母 = bx_books_clean 270,930」口径错误，**图书覆盖率比率暂标记为数据缺口（GAP-6）**——首版只展示各组的 distinct_books 绝对值（如 popularity 组仅 20 本，本身就是热门集中度的直接证据），不展示"覆盖了 X%"比率。
- **orphan_count 同样暂无法统计**：book_id 空间与书目表主键不同，无法 LEFT JOIN 判孤儿——标记为缺口，不返回未经校验的 0。
- **补齐方案（未来独立任务书）**：给 bx_books_clean 补回原始 book_id 列（表结构变更）或建 bx_book_id 映射表 / 在语义资产记账表（GAP-3）登记 bx_book_id 全集大小。
- **图书覆盖率 ≠ 推荐效果**：文档与图表禁止把覆盖率表述为推荐质量/效果指标；它只反映推荐目录广度。
- **用户覆盖率单独定义**：某组用户覆盖率 = 该组 DISTINCT user_id 数 ÷ 对应用户空间全集（popularity/p2 组为 BX 用户空间，dynamic 组为平台+BX 混合）。BX 用户空间全集（47,020 有交互用户 / 278,189 清洗用户）口径在图表中写明；dynamic 组 27 用户（含 9 个 bx 测试身份 + 18 个 platform 身份，**platform 数 18 > 当前账号数 12**，因历史批次含已清理测试账号的孤儿推荐——如实注明，不清理历史批次）。

**热门集中度**：popularity 组 distinct_books=20 是"全局 Top20 榜单复制给 47,020 用户"的结构性事实，帕累托图按组绘制。

### 4.7 系统任务统计定义（system/*）

**t_event_outbox 实际结构（v2.1 以 SHOW COLUMNS 重新核实：9 列，v2 误写"10 列"已修正）**：

| 列 | 类型 | 键/默认 | 说明 |
|---|---|---|---|
| outbox_id | bigint unsigned | PRI, auto_increment | |
| event_id | varchar(64) | UNI (uk_outbox_event) | |
| topic | varchar(128) | | |
| payload_json | json | NOT NULL | 任务参数 + 失败信息（见下） |
| status | varchar(16) | MUL, default 'pending' | 实测分布：failed 2 / merged 105 / success 48（pending/processing 实时为 0，为默认/瞬时态） |
| retry_count | int | default 0 | **语义 = 已尝试执行次数**（Worker 每领取执行一次 +1；达到 max_attempts 后才置 failed） |
| next_retry_at | datetime(6) | | 仅重试等待期非 NULL |
| created_at | datetime(6) | NOT NULL | 任务入队时间 |
| sent_at | datetime(6) | | 完成处理时间（failed 时为最后尝试时刻） |

索引实测：PRIMARY(outbox_id)、uk_outbox_event(event_id)、idx_outbox_status_next(status, next_retry_at)。**无 created_at/sent_at 索引**（性能见 §4.9）。

| 端点 | 字段 | 口径 |
|---|---|---|
| task-status | status 计数 | `GROUP BY status`；五状态全部分别展示；未知新值归入 `other` 并如实显示（不丢弃） |
| task-latency | created_at, sent_at, status | 耗时 = `TIMESTAMPDIFF(MICROSECOND, created_at, sent_at)/1e6` 秒，`WHERE sent_at IS NOT NULL AND status IN ('success','merged')`（口径：任务入队→Worker 完成出队，含 ≤5s 轮询等待，非纯计算耗时——说明注明）。failed 的 sent_at 语义为最后尝试时刻，**单独序列**展示不混入成功耗时分布。P50/P95 分位 + >60s 散点高亮 |
| worker-throughput | sent_at | `GROUP BY DATE_FORMAT(sent_at, '%Y-%m-%d %H:00')` WHERE sent_at IS NOT NULL；merged 计入吞吐（Worker 确实处理了它们），说明注明吞吐=处理事件数≠生成批次数 |
| task-failures | payload_json, retry_count, status | `WHERE status='failed'`；见下方失败异常持久化核实 |

**失败异常持久化核实（v2.1，实读 `recommendation_worker.py:416-428`）**：

| 问题 | 核实结论 |
|---|---|
| 失败异常是否持久化 | **是**。Worker 在任务失败时 UPDATE payload_json，写入 `error`（`f"{type(err).__name__}: {err}"` **截断 500 字符**）、`failed_at`（ISO 时间字符串）、`request_id` |
| payload_json 是否含 error 字段 | 是（实测 2 条 failed 行均含） |
| 是否存在独立失败时间列 | **否**——无 `failed_at` 列，失败时间在 payload_json JSON 内（非一等列） |
| retry_count 语义 | 已尝试次数（达到 max_attempts 才置 failed），非"剩余重试次数" |

**C17 响应结构据此确定**：
- 返回：event_id、retry_count、错误类型归类（取 error 字符串冒号前的异常类型名）、error 消息（**服务端二次截断 ≤200 字符**）、failed_at（JSON 内提取）、sent_at；
- **不返回 payload_json 原文**——payload 含 user_id 等任务参数（实测样例含 `"user_id": "888824"`），原文返回会跨用户暴露内部测试身份信息；只返回上列脱敏白名单字段；
- 异常原因**有可靠持久化来源**（error 字段），因此保留错误分类统计；但当前仅 2 条且均为测试注入，图表注明样本来源（GAP-5）；
- **空态**：失败 0 条时返回 `{"empty": true}`，不虚构异常类型；
- 错误日志独立持久化（如 t_task_error_log 表、结构化 error_code 列）列为未来独立改进，本阶段不实施。

### 4.9 性能设计

**逐查询分析（基于实测索引）**：

| 查询 | 过滤/GROUP BY | 现有索引 | 风险与结论 |
|---|---|---|---|
| overview 各 COUNT | 全表计数 ×5 表 | — | bx_ratings_clean 38 万行 COUNT 无 WHERE 走聚簇索引扫描，实测可接受；建议实施时用 `information_schema.TABLES.TABLE_ROWS` 近似或保留精确 COUNT（首版精确） |
| type-distribution / daily-trend | GROUP BY event_type / DATE(event_time)，可按 user_id_type 过滤 | t_behavior_event 有 user_id_type MUL 索引 | 全表 155 行，无风险；数据量增长后考虑 (event_time) 或 (event_type,event_time) 索引 |
| rec/coverage | JOIN batch 过滤 model_id → GROUP BY book_id | t_rec_item: uk_item_batch_user_rank(batch_id,user_id,rank_no)、idx_item_source(source_model_id,...) | **主风险**：按 model_id 过滤 batch 后取 item 再 `GROUP BY book_id`——book_id 无索引，去重聚合需扫描组内全部行（dynamic 组 1,000 行 OK；popularity 组 940,400 行需评估；distinct_books 实测仅 20/176/32,950，聚合基数极小）。**索引建议（本阶段不执行）**：`ALTER TABLE t_rec_item ADD INDEX idx_item_book (book_id)` |
| source-composition | GROUP BY candidate_source / is_fallback，过滤 recommendation_type='personalized' | t_rec_batch: model_id MUL、candidate_source/recommendation_status MUL（建表时定义） | batch 级聚合 52 行无风险；条目级 fallback 聚合走 batch 过滤后分组 |
| task-latency / worker-throughput | 时间范围过滤 + 排序 | **无时间索引** | 155 行全表扫无感知；数据量 >10 万行后建议 `ADD INDEX idx_outbox_sent (sent_at)`（本阶段不执行） |

- **分页评估**：聚合端点结果行数 = 分组基数（状态 5 行/类型 6 行/按小时 ≤48 行），**分页无实际意义**，不实现；仅明细型端点（task-failures）用固定 limit（100）。interest-overview 为纯聚合，无明细行。
- **缓存**：首版不引入。若验收实测超标，按"物化摘要表"或"60s 内存缓存"顺序评估（记录于验收报告，不默认加）。
- **量化验收标准**：普通聚合查询 **P95 ≤ 2 秒**（连续 20 次请求实测）；单次 >2s 的端点必须在验收报告中记录实测耗时、EXPLAIN 结果、原因与优化方案——**不得虚构响应时间或隐藏慢查询**。coverage 端点若 popularity 组聚合超标，允许在报告中申请物化方案，验收前不得上线。

---

## 2. API 清单（15 端点全字段，对应任务书第五节）

| # | API | 图表 | 数据源 | SQL 口径摘要 | 时间字段 | 分页 | 空态 | 错误 | 性能 | 可用性 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | GET /api/admin/overview | C1 | 5 表 + outbox | 各表 COUNT(*)；成功率见 §4.1；worker_activity 见 §4.3 | — | 无 | 各卡 empty:true | 500(DB) | 5 个 COUNT，快 | ✅ 全部可算 |
| 2 | GET /api/admin/data/pipeline | C2,C4,C5 | etl_metrics、bx_*_clean、feat_books | etl_metrics 全量行→按 metric_name 分组返回；稀疏度=三口径并列（§指标字典 C4） | 静态快照 | 无 | empty:true | 500 | 全表 COUNT | ✅（C5 向量数引用报告值⚠️GAP-3） |
| 3 | GET /api/admin/data/rating-distribution | C3 | bx_ratings_clean | GROUP BY rating（1-10），0 分不在表内 | 静态 | 无 | empty:true | 500 | 快 | ✅ |
| 4 | GET /api/admin/behavior/type-distribution | C6 | t_behavior_event、t_user_book_state | 事件计数 GROUP BY event_type×user_id_type + 有效状态计数（§4.2 五对象） | — | 无 | empty:true | 500 | 快 | ✅（click=0 空态展示） |
| 5 | GET /api/admin/behavior/daily-trend | C7,C18 | t_behavior_event | GROUP BY DATE(event_time)（?by=received_at 可切）；filter from/to/types/user_id_type | event_time（默认） | 无 | 单日/空 →「数据积累中」标注 | 400(参数非法) | 快；量大后需时间索引 | ✅（当前 1 天） |
| 6 | GET /api/admin/interest-overview（v2.1 原位替换单用户端点） | C8（全局聚合版） | t_user_interest、t_user_book_state | §4.5 全局聚合：有效收藏/评分总数、有状态用户数、profile_status 分布（实测全 NULL→空态）、state_version 分布、interest_source 分布；**无 PID 参数、无单用户明细** | last_recalculated_at（MAX，作为 data_updated_at） | 无 | profile_status 全 NULL→「字段未使用」注明 | 500 | 单表聚合，快 | ✅（数值含测试流量，注明 GAP-5） |
| 7 | GET /api/admin/models/eval-summary | C9 | t_model_registry.metrics_path_json → 评估摘要文件 | 按 task_type 分组返回指标；**路径白名单+resolve 前缀校验**（§4.4） | 评估文件生成时间（文件内元信息） | 无 | 404→「暂不具备数据条件」 | 404/422/502/403(越界) | 读小文件，快 | ⚠️ **环境缺口**：API 容器未挂载评估文件，需方案 A/B（§4.4） |
| 8 | GET /api/admin/models/dynamic-eval | C10 | p4_5 v2 评估资产 | 固定读取 dynamic v2 摘要；返回 dynamic vs popular Hit@20 | 同上 | 无 | 同上 | 同上 | 快 | ⚠️ 同上 |
| 9 | GET /api/admin/models/registry | C11 | t_model_registry、t_model_registry_event | 全行列表（脱敏：不含 checkpoint 全路径，仅 sha256 前 12 位）+ 按 model_id 可展开 event 流；**20 行**（2026-12-30 实测，§4.4） | updated_at / event.created_at | 预留 limit（20 行首版不翻页） | empty:true | 500 | 快 | ✅ |
| 10 | GET /api/admin/rec/coverage | C12 | t_rec_item、t_rec_batch | §4.6 实测口径：三组分批次数/行数/用户数/每用户条数/distinct_books；**图书覆盖率比率标记缺口 GAP-6**（book_id 空间无书目全集映射），只报绝对值；用户覆盖率单独定义 | generated_at | 无 | empty:true | 500 | popularity 组 94 万行聚合（distinct 基数仅 20）；建议 idx_item_book（不执行）；P95 实测 | ✅（比率⚠️GAP-6） |
| 11 | GET /api/admin/rec/source-composition | C13 | t_rec_batch、t_rec_item | §4.6 区分规则；批次级+条目级双视角 | created_at（批次） | 无 | empty:true | 500 | 快 | ✅ |
| 12 | GET /api/admin/system/task-status | C14 | t_event_outbox | GROUP BY status（5 值+other）；merged 单独注释 | — | 无 | 全零→empty | 500 | 走 idx_outbox_status_next，快 | ✅ |
| 13 | GET /api/admin/system/task-latency | C15 | t_event_outbox | §4.7 耗时公式；success/merged 与 failed 分离 | created_at→sent_at | 无（散点全量 ≤当前规模） | empty:true | 500 | **无时间索引**⚠️；155 行无感知，>10 万行建议 idx_outbox_sent | ✅ |
| 14 | GET /api/admin/system/worker-throughput | C16 | t_event_outbox | GROUP BY DATE_FORMAT(sent_at,'%Y-%m-%d %H:00')；粒度 ?granularity=hour/day | sent_at | 无 | empty:true | 400(粒度非法) | 同上无时间索引⚠️ | ✅ |
| 15 | GET /api/admin/system/task-failures | C17 | t_event_outbox | WHERE status='failed'；payload 提取 error 归类；明细 limit 100 | failed_at(payload 内) | limit 100 | empty:true（不虚构） | 500 | 走 status 索引，快 | ✅（当前 2 条测试注入） |

## 3. 是否需要新增 API？

**不新增。** 15 个端点已覆盖全部 P0/P1 图表；任务书要求的修订点（成功率定义、Worker 真实性、文件安全、最小化、口径公式）全部可在现有端点的响应结构内表达。Worker 心跳、兴趣快照、线上效果属数据采集缺口（GAP 报告），补齐数据后若需展示，再按新任务书评估——不提前建接口。

## 4. 响应示例（结构示例，数字为 2026-12-30 实测）

```json
GET /api/admin/overview
{
  "generated_at": "2026-12-30T15:50:00+08:00",
  "time_range": {"from": null, "to": null, "note": "全量累计"},
  "platform_users": 12,
  "bx_books": 270930,
  "behavior_events": {"total": 155, "by_user_type": {"platform_user_id": 82, "bx_user_id": 73}},
  "rec_batches": 52,
  "tasks": {"total": 155, "success": 48, "failed": 2, "merged": 105,
            "pending": 0, "processing": 0,
            "executed_terminal_success_rate": 0.96,
            "rate_note": "已执行终态任务成功率 = success/(success+failed)；merged 与未终态不计入，不得描述为全部任务完成率"},
  "worker_activity": {"last_sent_at": "2026-12-30T15:29:41",
                      "last_success_at": "2026-12-30T15:29:41",
                      "recent_task_results": []}
}
```

> 注：示例中 worker_activity 的 last_sent_at 为盘点时点实测值；`recent_task_results` 略去明细。验收时以实时查询为准。

## 5. 与现有端点的关系（不变）

公开统计端点（/api/etl/metrics、/api/rec/models 等）保持不动，admin 版是带权限的增强版；不重构现有接口，不加 CORS。
