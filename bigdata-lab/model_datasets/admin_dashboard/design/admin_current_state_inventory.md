# 管理员端现状盘点（只读盘点，未修改任何代码/数据库/配置）

> 盘点时间：2026-12-30。本文件所有结论基于实际代码文件与 `practicum` 库实时只读查询（SHOW / DESCRIBE / SELECT），非历史报告转述。

## 1. 盘点范围与实际检查对象

| 类别 | 实际检查内容 |
|---|---|
| 前端代码 | `bigdata-lab/web/src/` 全部 12 个文件（App.vue、8 个 View 组件、main.js、store/auth.js）、`package.json` |
| 后端代码 | `bigdata-lab/app/` 下 api.py、auth_api.py、events_api.py、recommendations.py 的全部路由声明与认证函数 |
| 数据库 | `practicum` 库全部 24 张表 `DESCRIBE` + 关键统计 `SELECT`（仅只读语句） |
| 评估资产 | `项目代码/model_datasets/` 下 stage4_ncf、stage5_lightgcn、stage6_mcclk 的 metrics/eval JSON，stage_semantic p3/p4_5 评估报告 |
| 管理能力现状 | 全库检索管理员角色列、管理接口、管理页面（结论：均不存在） |

## 2. 前端现状

- **技术栈**：Vue 3.5.13 + Vite 6.0.7 + ECharts 5.6.0（`package.json` 实测）。无 vue-router、无 pinia。
- **结构形态**：**Tab 式单页应用**，无路由。`App.vue` 第 14 行 `const tabs = [...]` 定义 8 个标签页，组件按需懒加载（`component :is`）：Dashboard / Books / Models / Replay / Predict / Profile / Recommend / Auth。
- **ECharts 使用**：4 个组件（DashboardView / BooksView / ModelsView / ReplayView）以 `echarts.init(plot.value)` 局部初始化柱状图/折线图，无封装的图表组件层——管理员端建议抽出可复用的 chart 组件。
- **状态管理**：`store/auth.js`（reactive 单例），维护登录态、用户名、`postEvent` UUID 幂等事件提交。
- **API 访问**：同源相对路径 `/api/...`（nginx 反代），无 CORS。

**结论**：管理员端可复用同一 Vue 工程。任务书建议的 `/admin` 路由需要**新增 vue-router**（当前无路由系统），或沿用 Tab 机制加条件渲染 Tab（仅管理员可见）。两种方案在信息架构文档中对比。

## 3. 后端现状

实际路由清单（29 个端点）：

| 模块 | 端点 | 认证要求 |
|---|---|---|
| api.py（公开统计/查询） | /api/summary、/api/ratings/distribution、/api/etl/metrics、/api/books、/api/books/{isbn}、/api/popular、/api/users、/api/users/{user_id}、/api/recommend/*、/api/predict/baseline、/api/stream/replay、/api/model/metrics、/api/meta/system | 无 |
| auth_api.py | POST /api/auth/register、/login、/logout；GET /api/auth/me | 会话 Cookie |
| events_api.py | POST /api/events；GET /api/users/{id}/interest、/api/recommendation-tasks/{request_id}；GET /api/me/interest、/me/book-state/{book_id}、/me/recommendations | 平台身份=会话；BX 身份=X-Internal-Token（fail-closed） |
| recommendations.py | GET /api/rec/models、/models/{model_id}、/batches、/batches/{batch_id}、/（推荐查询） | 无 |

**认证机制**（auth_api.py 实测）：
- PBKDF2-SHA256（210k 迭代）密码哈希，`t_platform_user.password_hash/password_algo` 存储，无明文。
- 会话：`t_platform_session`（session_id 存 **SHA-256 哈希**而非原始 token），HttpOnly + SameSite=Lax Cookie，`SESSION_TTL_HOURS` 可配，支持 revoked_at 吊销。
- 依赖函数：`get_session_user(request)`（软校验）、`require_session_user`（硬校验 401）、`require_internal`（内部令牌 403）。
- **无任何角色概念**：`t_platform_user` 共 9 列（platform_user_id/username/display_name/status/legacy_bx_user_id/created_at/updated_at/password_hash/password_algo），**无 role/is_admin 列**。

**结论**：现有会话机制可直接扩展管理员角色（加列 + require_admin 依赖），无需重写认证。详见权限设计文档。

## 4. 数据库现状（24 张表）

### 4.1 身份与会话
- `t_platform_user`：12 行。平台用户主表，status='active'，legacy_bx_user_id 可空唯一。
- `t_platform_session`：session_id(PK, 存哈希)/platform_user_id/created_at/expires_at/revoked_at/last_seen_at。

### 4.2 行为与兴趣（动态闭环）
- `t_behavior_event`（155 行）：event_id PK、user_id/user_id_type（bx_user_id 73 + platform_user_id 82）、event_type（view/rating/favorite/unfavorite/search；**click_recommendation 当前 0 条**）、book_id/book_id_type、event_time、received_at、source、payload_json、processed_status。
- `t_user_book_state`：状态型收藏/评分（favorite_active/current_rating/state_seq/last_state_event_*），事件去重后的权威状态。
- `t_user_interest`（22 行）：每用户×来源一行**当前态**（state_version/last_event_*/top_interest_json/is_dirty），**无历史兴趣快照表**——兴趣变化曲线不可回溯，只能展示当前构成 + 事件时间线。
- `t_event_outbox`（155 行）：status ∈ pending/processing/success/failed/merged（实测 48 success / 105 merged / 2 failed / 0 pending / 0 processing），retry_count/next_retry_at/created_at/sent_at（153 行可算耗时，均值 3.29s）。

### 4.3 推荐结果
- `t_rec_batch`（52 批，全部 recommendation_status='ready'）：model_id、candidate_source、recommendation_type、item_count、request_id、supersedes_batch_id、error_code/error_message。
  - 实测构成：rec.semantic_dynamic 47 批 + popular_fallback 3 批（candidate_source 视角）；rec.popularity 1 批 940,400 条、rec.semantic_p2_top20 1 批 706,120 条、semantic_dynamic 50 批合计 1,000 条。
- `t_rec_item`（1,647,520 行）：rank_no/book_id/score/source_model_id/**is_fallback（60 条 true，fallback_reason='no_effective_semantic_interest'）**/reason_available。
- `t_rec_reason`：reason_code/reason_text/evidence_json，按 rec_id 关联。

### 4.4 模型资产
- `t_model_registry`（19 行，model_id+version 复合主键）：task_type（rating_prediction / topk_recommendation / book_quality_regression / text_embedding）、checkpoint_sha256、metrics_path_json、**offline_usable / online_usable（19 条全部 online_usable=0）**。
  - topk 类：rec.lightgcn(validated)、rec.bpr_mf、rec.itemknn、rec.mcclk_e1/e2/e4/e5、rec.popularity(validated)、rec.semantic_p2_top20(validated)、rec.semantic_dynamic(registered)、strategy.e3_hybrid(experimental)。
- `t_model_registry_event`：模型状态变更审计流（from_status/to_status/evidence/created_by）。
- `t_model_deployment`：scope/model_id/version/status/activated_at——部署履历，非运行时开关。

### 4.5 历史清洗/统计（旧 12 表）
- `etl_metrics`：27 项清洗记账指标（ratings_in_raw=1,149,780、ratings_implicit_0_dropped=716,109、ratings_joined_clean=383,793、ol_books_in=2,443、books_with_label=7,312 等）——数据来源对比图的直接数据源。
- bx_ratings_clean（383,793，1–10 分直方图实测：1分1,480 … 8分91,785 / 10分71,217）、bx_books_clean（270,930）、bx_users_clean（278,189）、ol_books_clean（2,443，列：isbn/work_key/title/authors/…/ratings_count/average_rating，**无 description 列**）、feat_books（7,312）、etl_metrics、model_metrics、batch_stats、bx_replay_stats、stream_stats、t_recommendation、t_user_profile。

## 5. 评估资产现状（模型分析图的数据源）

| 资产 | 路径 | 内容 | 可比性 |
|---|---|---|---|
| NCF | stage4_ncf/reports/metrics_summary.json | MAE/RMSE（评分预测）+ audit（68,160×149,734，density 3.76e-5） | 与 LightGCN/MCCLK **划分不同，不可直接对比** |
| LightGCN | stage5_lightgcn/reports/metrics_summary.json | Hit/NDCG@K（threshold=8, seed 4242, 全图书候选池） | 与 MCCLK final_test 条件接近需逐项核对 |
| MCCLK | stage6_mcclk/final_test_v2_1/eval_run_meta.json | E1/E2/E4/E5 消融 + Popularity + LightGCN 同实验对比 | **同实验内可比** |
| 语义静态 | p3/reports/p3_evaluation_report.md + p3_baseline_reeval.json | E1/E2/E3，popular 基线修正后 Hit@20=0.2967 | 独立协议 |
| 动态语义 | p4_5/reports/p4_5_dynamic_eval_report_v2.md + results/p4_5_dynamic_eval_v2.json | 代理留出协议 Hit@20=0.1467 vs popular 0.2967 | 独立协议，**低于基线** |

## 6. 管理能力现状结论

| 检查项 | 结论 |
|---|---|
| 管理员角色/列 | **不存在**（t_platform_user 无 role 列） |
| 管理接口 | 不存在（29 个端点无 /admin 前缀，无权限依赖） |
| 管理页面 | 不存在（8 个 Tab 均为普通用户功能） |
| 敏感操作审计 | 部分具备：t_model_registry_event 已是模型状态审计流；无用户/推荐管理审计 |
| 可复用基础 | 会话认证、X-Internal-Token 模式、recommendations.py 只读查询接口、ECharts、etl_metrics 记账习惯 |

## 7. 本阶段合规声明

本盘点仅执行：文件读取（Read/Grep）、`SHOW TABLES / DESCRIBE / SELECT` 只读查询。**未修改任何 Vue/FastAPI 代码、表结构、数据、.env、compose 配置、模型状态；未创建账号；未生成推荐批次。** 本目录（admin_dashboard/design/）为本次新增的唯一产物。
