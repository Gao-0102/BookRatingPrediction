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

成功率公式：

```
task_success_rate = COUNT(status='success') / (COUNT(status='success') + COUNT(status='failed'))
```

- 分母**不含** `pending`/`processing`：未达终态，计入会瞬时虚低（Worker 正常轮询下这两个状态仅短暂存在）；两者单独展示数量。
- 分母**不含** `merged`，理由：merged 表示该任务的需求已被后续任务合并执行（正常去重终态，实测占 105/155），它既不是执行成功也不是执行失败；若计入分母会把"重复行为被正确合并"误报为任务失败，严重歪曲 Worker 健康度。merged 数量单独展示。
- **空态**：分母为 0（无任务）时 `task_success_rate = null` 且 `empty: true`，前端显示「暂无任务」，不显示 0% 或 100%。

### 4.2 用户行为统计定义（type-distribution / daily-trend / interest-detail）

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
- **禁止返回未经证实的 `alive: true/false`**。v1 设计中的 Worker 状态卡修订为：

```json
"worker_activity": {
  "last_sent_at": "2026-12-30T15:29:41",      // MAX(sent_at)，可准确获得
  "last_success_at": "2026-12-30T15:29:41",   // MAX(sent_at) WHERE status='success'
  "recent_task_results": [{"outbox_id":..., "status":"success", "sent_at":...}, ...]  // 最近 5 条
}
```

- 前端展示「最近处理任务时间」，**不展示"运行中/已停止"徽标**（无证据支撑）。距离 now 过久时前端可显示「长时间无任务处理」提示（事实陈述，非存活判断——系统空闲时也会长时间无任务）。
- 未来可选扩展（**本阶段不实施、不建表**）：Worker 轮询时 UPDATE 心跳表或 redis key；记录于缺口报告。

### 4.4 评估文件读取安全（eval-summary、dynamic-eval）

**实测发现的环境缺口（⚠️ 必须解决才能实现这两个端点）**：
- `t_model_registry.metrics_path_json`（20/20 行非 NULL）实测结构为 **JSON 字符串数组**，元素为相对路径（如 `["model_datasets/stage_semantic/p4/p4_5/results/p4_5_dynamic_eval.json"]`），相对根**推断**为宿主机 `项目代码/` 目录（依据：全部 20 条路径的顶层目录均位于 `项目代码/` 下——此推断需实施阶段首日验证，不作为已确认事实）。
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

### 4.5 用户兴趣详情数据最小化（/users/{pid}/interest-detail）

- **返回字段白名单**（完整清单见权限设计文档 §3.4.5）：top_interest_json 的 Top-N 摘要（book_id+权重）、state_version、profile_status、last_event_time、last_recalculated_at、有效收藏数/有效评分数、按 event_type 聚合计数、最近 20 条事件时间线（event_time/event_type/book_id/state_seq）。
- **禁止返回**：payload_json 原文（含搜索关键词等原始输入）、密码/会话/Cookie/令牌相关任何字段、兴趣向量原始数组。
- **pid 空间**：仅接受 `t_platform_user.platform_user_id`；bx_user_id 空间值一律 404，两空间禁止经参数互跨。
- **响应策略**：

| 情况 | 响应 |
|---|---|
| 用户不存在（含 bx 空间值） | 404 `{"detail": "platform user not found"}`（不区分不存在与空间错误，防枚举） |
| 用户存在但 status != 'active' | 200 + `user_status` 字段如实标注 + 空态数据（管理员可见停用事实） |
| 用户正常但无兴趣记录 | 200 + `{"empty": true}`（兴趣部分），事件计数可正常返回 |
| 用户无行为事件 | 事件聚合返回 `{"value": 0, "empty": true}` |

### 4.6 推荐覆盖率与来源构成（rec/coverage、rec/source-composition）

**来源分类规则（基于实测字段，非名称猜测）**——数据库字段足以区分，无数据缺口：
- 批次级：`t_rec_batch.candidate_source` ∈ {dynamic_semantic, popular_fallback, popularity, semantic_static}（4 值实测）+ `recommendation_type` ∈ {personalized, global_popularity, semantic_static_top20}；
- 条目级：`t_rec_item.is_fallback`（0/1）+ `fallback_reason`（实测值 `no_effective_semantic_interest`）。
- **区分规则**：语义个性化 = candidate_source='dynamic_semantic' AND is_fallback=0；热门回退 = candidate_source='popular_fallback' OR is_fallback=1（fallback_reason 明细展示）。**热门回退条目绝不并入语义个性化**——环形图两个扇区 + fallback_reason 可展开。

**覆盖率定义**（coverage）：
- 分子：`COUNT(DISTINCT t_rec_item.book_id)`——**按 book_id（bx_book_id 空间）去重**，同一书被推荐多次只计一次；重复推荐条目不去重会使分子虚高，故明确去重。
- 分母：`COUNT(*) FROM bx_books_clean`（270,930，book_id 同为 bx_book_id 空间，分子分母同空间）。
- **统计范围必须按批次组分开**（v1 已定，v2 强化公式化）：每组 = `t_rec_batch WHERE model_id=?` 的批次集合关联其 t_rec_item 行。三组（dynamic 50 批 / popularity 1 批 / semantic_static 1 批）分别输出分子/分母/覆盖率；全量合计 32,953/1,647,520 仅作参考卡并注明「被 Popularity 大批次主导，不作为覆盖率结论」。
- 排除：`t_rec_item.book_id` 不在 bx_books_clean 的孤儿条目（理论上 FK 保证不存在，查询时 LEFT JOIN 防御并返回 orphan_count）。

### 4.7 系统任务统计定义（system/*）

**t_event_outbox 实际结构（10 列实测）**：outbox_id、event_id(UNI)、topic、payload_json、status、retry_count、next_retry_at、created_at、sent_at。状态域实测：pending/processing/success/failed/merged。

| 端点 | 字段 | 口径 |
|---|---|---|
| task-status | status 计数 | `GROUP BY status`；状态域固定 5 值，未知新值归入 `other` 并如实显示（不丢弃） |
| task-latency | created_at, sent_at, status | 耗时 = `TIMESTAMPDIFF(MICROSECOND, created_at, sent_at)/1e6` 秒，`WHERE sent_at IS NOT NULL AND status IN ('success','merged')`（口径：任务入队→Worker 完成出队，含 ≤5s 轮询等待，非纯计算耗时——说明注明）。failed 的 sent_at 语义为最后尝试时刻，**单独序列**展示不混入成功耗时分布。P50/P95 分位 + >60s 散点高亮 |
| worker-throughput | sent_at | `GROUP BY DATE_FORMAT(sent_at, '%Y-%m-%d %H:00')` WHERE sent_at IS NOT NULL；merged 计入吞吐（Worker 确实处理了它们），说明注明吞吐=处理事件数≠生成批次数 |
| task-failures | payload_json, retry_count, status | `WHERE status='failed'`；错误分类 = 从 payload_json 提取 `error` 字段按**异常类型名前缀**归类（如 AttributeError/KeyError），原文完整展示不截断归因。**空态**：失败 0 条时返回 `{"empty": true}`，不虚构 |

**字段缺口核查**：上表全部字段实测存在，无"假设字段"。已知限制：①失败任务无独立 error_code 列，错误信息在 payload_json 内（JSON 提取，`JSON_UNQUOTE(JSON_EXTRACT(payload_json,'$.error'))`）；②t_event_outbox **无 created_at/sent_at 索引**（实测仅 PRIMARY/uk_event_id/(status,next_retry_at)）——时间范围过滤当前为全表扫描（155 行无感知），数据量增长后需补索引，见 §4.9。

### 4.9 性能设计

**逐查询分析（基于实测索引）**：

| 查询 | 过滤/GROUP BY | 现有索引 | 风险与结论 |
|---|---|---|---|
| overview 各 COUNT | 全表计数 ×5 表 | — | bx_ratings_clean 38 万行 COUNT 无 WHERE 走聚簇索引扫描，实测可接受；建议实施时用 `information_schema.TABLES.TABLE_ROWS` 近似或保留精确 COUNT（首版精确） |
| type-distribution / daily-trend | GROUP BY event_type / DATE(event_time)，可按 user_id_type 过滤 | t_behavior_event 有 user_id_type MUL 索引 | 全表 155 行，无风险；数据量增长后考虑 (event_time) 或 (event_type,event_time) 索引 |
| rec/coverage | JOIN batch 过滤 model_id → GROUP BY book_id | t_rec_item: uk_item_batch_user_rank(batch_id,user_id,rank_no)、idx_item_source(source_model_id,...) | **主风险**：按 model_id 过滤 batch 后取 item 再 `GROUP BY book_id`——book_id 无索引，去重聚合需扫描组内全部行（dynamic 组仅 1,000 行 OK；popularity 组 940,400 行需评估）。实测策略：dynamic/semantic_static 组直接聚合；popularity 组的 distinct book 数实测 ≈ 940,400 行内 Top10 池（3,305 用户×Top10），可由 `SELECT COUNT(DISTINCT book_id)` 实测确认行数后决定是否物化。**索引建议（本阶段不执行）**：`ALTER TABLE t_rec_item ADD INDEX idx_item_book (book_id)` |
| source-composition | GROUP BY candidate_source / is_fallback，过滤 recommendation_type='personalized' | t_rec_batch: model_id MUL、candidate_source/recommendation_status MUL（建表时定义） | batch 级聚合 52 行无风险；条目级 fallback 聚合走 batch 过滤后分组 |
| task-latency / worker-throughput | 时间范围过滤 + 排序 | **无时间索引** | 155 行全表扫无感知；数据量 >10 万行后建议 `ADD INDEX idx_outbox_sent (sent_at)`（本阶段不执行） |

- **分页评估**：聚合端点结果行数 = 分组基数（状态 5 行/类型 6 行/按小时 ≤48 行），**分页无实际意义**，不实现；仅明细型端点（task-failures、interest-detail 时间线）用固定 limit（20/100）。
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
| 6 | GET /api/admin/users/{pid}/interest-detail | C8 | t_platform_user、t_user_interest、t_user_book_state、t_behavior_event | 白名单字段（§4.5）；Top-N 摘要+聚合计数+20 条时间线 | last_event_time | 时间线固定 limit 20 | empty:true | 404(用户不存在/空间错)；500 | 单用户索引查询（user_id 有 MUL 索引），快 | ✅ |
| 7 | GET /api/admin/models/eval-summary | C9 | t_model_registry.metrics_path_json → 评估摘要文件 | 按 task_type 分组返回指标；**路径白名单+resolve 前缀校验**（§4.4） | 评估文件生成时间（文件内元信息） | 无 | 404→「暂不具备数据条件」 | 404/422/502/403(越界) | 读小文件，快 | ⚠️ **环境缺口**：API 容器未挂载评估文件，需方案 A/B（§4.4） |
| 8 | GET /api/admin/models/dynamic-eval | C10 | p4_5 v2 评估资产 | 固定读取 dynamic v2 摘要；返回 dynamic vs popular Hit@20 | 同上 | 无 | 同上 | 同上 | 快 | ⚠️ 同上 |
| 9 | GET /api/admin/models/registry | C11 | t_model_registry、t_model_registry_event | 全行列表（脱敏：不含 checkpoint 全路径，仅 sha256 前 12 位）+ 按 model_id 可展开 event 流 | updated_at / event.created_at | model_id 分页（19 行首版可不翻页，接口预留 limit） | empty:true | 500 | 快 | ✅ |
| 10 | GET /api/admin/rec/coverage | C12 | t_rec_item、t_rec_batch、bx_books_clean | §4.6 公式；三批次组分别输出；book_id 去重 | generated_at（无 data_updated_at——item 无更新时间语义） | 无 | empty:true | 500 | **主风险**：popularity 组 94 万行聚合；建议 idx_item_book（不执行）；P95 实测 | ✅ |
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
            "success_rate": 0.96, "rate_note": "success/(success+failed)，merged 与未终态不计入"},
  "worker_activity": {"last_sent_at": "2026-12-30T15:29:41",
                      "last_success_at": "2026-12-30T15:29:41",
                      "recent_task_results": []}
}
```

> 注：示例中 worker_activity 的 last_sent_at 为盘点时点实测值；`recent_task_results` 略去明细。验收时以实时查询为准。

## 5. 与现有端点的关系（不变）

公开统计端点（/api/etl/metrics、/api/rec/models 等）保持不动，admin 版是带权限的增强版；不重构现有接口，不加 CORS。
