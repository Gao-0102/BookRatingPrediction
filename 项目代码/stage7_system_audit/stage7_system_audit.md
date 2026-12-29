# 阶段七前置审查：项目现状审查报告（stage7_system_audit）

- 审查时间：2026-12-27（UTC+8）
- 审查方式：只读扫描仓库源码 + 实时探测本机 Docker / MySQL / HTTP 接口（未修改任何代码、数据、容器配置或模型产物）
- 审查范围：
  - `bigdata-lab/`（compose、sql、app、web、p_book、docker、scripts）
  - `项目代码/model_datasets/`（阶段三～六模型产物与报告，仅核对文件存在与指标出处）
  - `docs/`、`AGENTS.md`、`README.md`
- 审查边界：本阶段只做现状审查与实施规划，**不开发、不训练、不迁移数据、不改 compose**。

---

## 一、结论摘要

1. **项目已经具备“可演示的只读展示系统”**：Docker Compose 9 个容器全部在运行（HDFS 一主三从、MySQL、Kafka、workspace、api、frontend），FastAPI 14 个路由可访问，Vue3 8 个页面上线，MySQL 12 张表中有真实数据（图书 270,930、评分 383,793、用户 278,189、推荐 33,050 行等）。
2. **项目尚不具备“平台级业务闭环”**：没有平台用户体系（注册/登录/会话）、没有用户行为采集与写入接口、没有收藏/评分/点击/搜索日志、没有平台侧用户兴趣状态、没有 Kafka 实时行为链路、没有模型注册表，也没有将 LightGCN / MCCLK 接入服务层；`t_recommendation` 仅有 `method=popularity` 一种离线基线结果（3,305 用户 × Top10）。
3. **存在多处可复现的现有缺陷**（非推测，已实测）：
   - `GET /api/recommend/popular` 恒返回 **422**（被 `/api/recommend/{user_id}` 路由遮蔽）。
   - Open Library 富化在图书详情中 **永远不生效**：`ol_books_clean` 全为 13 位 ISBN、`bx_books_clean` 基本为 10 位 ISBN，直接 `isbn` 等值 JOIN 命中 **0 行**。
   - “用户兴趣引导”页面文案描述的兴趣勾选与“评分满 5 条自动并入协同过滤”**没有对应实现**。
   - 图书详情页二次打开时 ECharts 实例复用旧 DOM，存在图表空白缺陷。
   - 关键接口响应偏慢（单次实测：`/api/summary` ≈1.30s、`/api/books?kw=harry` ≈3.10s、`/api/recommend/{id}` ≈1.11s），MySQL buffer pool 仅 128MB 且查询无缓存。
   - 模型指标页含硬编码文案且数据源 `model_metrics` 只有旧的 MLP/NCF/基准 10 行，不含 LightGCN 与 MCCLK 的任何指标。
4. **推荐模型定位必须按已有实验结论执行**：LightGCN 是系统集成的主要推荐算法候选；MCCLK 保留为实验模型，不得设为默认；Popularity 作为基线与冷启动兜底。平台侧 `t_recommendation` 的 `user_id` 是 **Book-Crossing 数据集用户 ID**，与未来平台用户 ID 必须分命名空间，严禁直接混用。
5. **资源约束**：审查时宿主物理内存 15.75GB，仅 **0.84GB 可用**；C 盘剩余约 25.2GB；API 容器内存上限 512MB、仅装 fastapi/uvicorn/pymysql（无 torch）。因此模型推理/导出必须留在离线侧，不得在 API 容器内加载 PyTorch 模型。

---

## 二、运行环境核查

### 2.1 Docker Compose 服务状态（实测 `docker ps -a`）

| 服务 | 容器 | 状态 | 端口 | 备注 |
|---|---|---|---|---|
| namenode | bdprac-20261206-namenode-1 | Up 2 weeks (healthy) | 127.0.0.1:19870→9870 | HDFS 主节点 |
| datanode ×3 | …datanode-1 / 2 / 3 | Up 2 weeks (healthy) | — | 一主三从，副本 2 |
| mysql | bdprac-20261206-mysql-1 | Up 2 weeks (healthy) | 127.0.0.1:13316→3306 | `practicum` 库 |
| kafka | bdprac-20261206-kafka-1 | Up 2 weeks (healthy) | 容器内 9092 | compose 中属 `streaming` profile |
| workspace | bdprac-20261206-workspace-1 | Up 2 weeks | — | 挂载 `./:/lab:ro` |
| api | bdprac-20261206-api-1 | Up 5 days | 127.0.0.1:18000→8000 | compose `web` profile |
| frontend | bdprac-20261206-frontend-1 | Up 5 days | 127.0.0.1:18080→8080 | nginx 反代 `/api/` → api:8000 |

- 另有无关项目 `cinelab` 3 个容器在运行，**不得触碰**。
- 项目 compose 网络 `default` 为 `internal: true`，容器不能访问外网；新增依赖只能走已有镜像或以离线方式处理。本阶段规划原则是 **不新增 Python/npm 依赖**。
- `/lab` 在容器内为**只读挂载**（`./:/lab:ro`）。SQL 迁移脚本需从宿主机通过 `docker exec -i … mysql` 执行，不能在容器内写 `/lab`。
- `api` 镜像（`docker/api/Dockerfile`）基于 `bdprac-runtime:3.5.5-host3`，额外安装 `fastapi uvicorn pymysql`；**没有 torch / numpy / sklearn / kafka-python**。

### 2.2 前后端连通性（实测 curl）

| 请求 | 结果 |
|---|---|
| `GET http://127.0.0.1:18080/` | 200 |
| `GET http://127.0.0.1:18080/api/summary`（nginx 反代） | 200，与后端一致 |
| `GET /api/summary` | 200，1.30s |
| `GET /api/books?kw=harry&page=1&size=20` | 200，3.10s |
| `GET /api/books/0316666343` | 200，`ol_enriched=null`（见缺陷 B2） |
| `GET /api/recommend/11676?limit=10` | 200，1.11s，返回 `method=popularity` |
| `GET /api/recommend/popular?limit=3` | **422** `int_parsing`（见缺陷 B1） |
| `GET /api/users?limit=50&min_ratings=50` | 200，0.057s |
| `GET /api/users/1` | 404 “用户不存在（画像表未收录）” |
| `GET /openapi.json` | 14 个路径，均为 GET |

### 2.3 HDFS / Kafka / Spark 现状

- HDFS `/lab` 目录：`/lab/raw`、`/lab/clean`、`/lab/features`、`/lab/demo` 与演示文件 `订单 中文.csv`。
- Kafka 现有 Topic：`bx-ratings-replay-replay-p09-20261209080635`（历史评分回放）、`smoke-77e6…`（冒烟）。
- Kafka 当前无活跃 consumer group（回放流任务为 `trigger(availableNow=True)`，跑完即退出）。
- Spark 相关代码分两类：
  - 真实业务管线：`p_book/spark/clean_bookcrossing.py`、`clean_openlibrary.py`、`build_features.py`；`p_book/stream/replay_ratings.py`、`replay_stats.py`。
  - 课程/演示脚本：`app/batch.py`、`app/stream.py`、`app/events.py`、`app/check.py`、`app/verify_runtime.py`（处理 `订单 中文.csv`、`事件 中文.jsonl` 的 4 条样例数据，**不是平台业务实时链路**）。

---

## 三、数据库现状

MySQL `practicum` 库共 **12 张表**（`information_schema.table_rows` 为估算值，下表为 `COUNT(*)` 精确值）：

| 表 | 精确行数 | 用途 | 备注 |
|---|---:|---|---|
| `bx_books_clean` | 270,930 | BX 清洗后书目 | 10 位 ISBN 主导（270,928 条长度 10，2 条长度 11） |
| `bx_ratings_clean` | 383,793 | BX 显式评分 1–10 | 模型/推荐/画像的共同数据基础 |
| `bx_users_clean` | 278,189 | BX 用户 | **数据集用户 ID，不是平台账号** |
| `ol_books_clean` | 2,443 | Open Library 爬取书目 | 全部 13 位 ISBN；无封面、无简介字段 |
| `feat_books` | 7,312 | 口碑预测特征表（评分≥8） | 含 `ol_subjects/ol_language/ol_pages/ol_enriched` |
| `etl_metrics` | 27 | 清洗/特征账目 | `bx_raw2clean` 12、`ol_raw2clean` 5、`feat_build` 10 |
| `bx_replay_stats` | 39 | 回放流窗口统计 | 仅 1 次 run：`replay-p09-20261209080635`，合计 383,793 条，模拟时间 00:06:40–00:13:00 |
| `model_metrics` | 10 | 旧建模评估表（阶段7） | 6 个 `model_name`：3 个基准 + MLP（full/3 消融）+ NCF（full/overfit）+ Popularity；**无 LightGCN / MCCLK** |
| `t_user_profile` | 68,089 | 画像聚合（`sql_agg`） | 覆盖全部有评分用户；其中评分≥50 的用户 **1,180** 人 |
| `t_recommendation` | 33,050 | 离线推荐结果 | **只有 `method=popularity`**，3,305 用户 × rank 1–10，无孤儿 ISBN |
| `batch_stats` | 3 | 演示批处理结果 | 课程样例 |
| `stream_stats` | 3 | 演示流处理结果 | 课程样例 |

**缺失的表（与阶段七需求的对应）**：
- 平台账号/会话：无（`t_platform_user` / `t_platform_session`）
- 平台用户对图书的评分、收藏、搜索、浏览、点击日志：无
- 行为事件表、事件幂等键、Kafka outbox：无
- 用户兴趣状态表：无
- 模型注册表/版本表/当前服务模型配置：无
- 推荐批次/缓存/请求日志：无（仅有扁平结果表 `t_recommendation`）
- ISBN-10 ↔ ISBN-13 映射：无（`feat_books` 内部已做过换算，但 Web 查询未复用）

**数据口径风险**：
- `t_user_profile`、`t_recommendation` 的 `user_id` 都是 BX 用户 ID。前端“选择用户”下拉直接暴露 BX 用户 ID。后续若新增平台用户，**绝不可把平台自增 ID 写入这两张表或与 BX ID 比较**。
- 平台“用户评分”写入不可复用 `bx_ratings_clean`（它同时是训练/评估输入，写了会污染数据口径）；必须新建 `t_platform_rating` 独立存放。
- `t_recommendation` 的 popularity 结果由 `p_book/model/export_recommendations.py` 生成：候选池为 **评分人数前 300 本**（`LIMIT 300`）、阈值 `min_book_cnt=25`、`min_user_ratings=20`、`top_n=10`；而 API 兜底 `_popular_fallback` 是 `HAVING cnt >= 25` 全量排序（无 300 限制），二者候选池口径不一致，同一用户可能因走导出表还是走兜底得到不同列表。

---

## 四、后端 FastAPI 审查

### 4.1 现有接口清单（`app/api.py`，实测 OpenAPI 14 条）

| 路由 | 行号 | 功能 | 数据来源 | 实测/问题 |
|---|---:|---|---|---|
| `/api/summary` | 63 | 9 项汇总计数 | 多表 COUNT | 1.30s，每请求 9 次全表 COUNT，无缓存 |
| `/api/ratings/distribution` | 81 | BX 评分分布 | `bx_ratings_clean` | 正常 |
| `/api/etl/metrics` | 88 | 清洗账目 | `etl_metrics` | 支持 stage 过滤 |
| `/api/books` | 104 | 书目检索分页 | `bx_books_clean` + 评分聚合 | `LIKE '%%'` 全扫描 3.1s；只支持 kw，无作者/年份/评分筛选与排序参数 |
| `/api/books/{isbn}` | 124 | 图书画像 | 书目 + 分布 + `ol_books_clean` | **OL 富化恒为 null（B2）**；无封面/简介字段 |
| `/api/popular` | 143 | 热门榜 | `bx_ratings_clean` 聚合 | 无前端页面调用（孤立接口） |
| `/api/users` | 157 | 活跃用户列表 | `t_user_profile` | 仅 `min_ratings` + `limit`，无分页 |
| `/api/users/{user_id}` | 166 | 用户画像 + 评分历史 | `t_user_profile` + `bx_ratings_clean` | 字段名 `recent_ratings` 实际按 `rating DESC` 排序（BX 无时间戳，非“最近”） |
| `/api/recommend/{user_id}` | 223 | 推荐 | `t_recommendation` → 兜底 `_popular_fallback` | 导出表与兜底候选池不一致；无请求日志 |
| `/api/recommend/popular` | 229 | 热门推荐 | `_popular_fallback(None)` | **被上一行路由遮蔽，恒 422（B1）** |
| `/api/predict/baseline` | 237 | 口碑/冷启动基线排序 | SQL 规则 | 只读规则，未接 MLP；`cold_start` 按 OL `ratings_count` 排序，`ol_avg` 可为 null |
| `/api/stream/replay` | 274 | 回放窗口 | `bx_replay_stats` | 标注“历史事件回放·模拟时间”，仅只读 1 次 run |
| `/api/model/metrics` | 289 | 模型指标明细 | `model_metrics` | 仅 10 行旧指标，无 LightGCN/MCCLK |
| `/api/meta/system` | 301 | 系统说明 | 硬编码 JSON | 文案描述“离线模型+在线服务”，但当前仅 popularity 基线 |

### 4.2 代码结构问题

1. **单文件 318 行集中所有路由**，无 APIRouter 分层、无 Pydantic 响应模型、无统一异常处理；数据库异常会直接 500。
2. **每次请求新建 MySQL 连接**（`rows_cursor`），无连接池，读操作也 `autocommit=False`。
3. **无鉴权/授权/审计**：所有接口公开，没有用户概念，也没有管理员接口。
4. **无请求限流/参数深度校验**：`page` 可为 0 或负数（导致 `OFFSET` 负数 SQL 错误）；`user_id` 无存在性前置校验（走兜底也返回 200）。
5. **写接口为 0**：除离线导出脚本写 `t_recommendation`、回放脚本写 `bx_replay_stats` 外，API 层没有任何 INSERT/UPDATE 路径。
6. `app/db.py` 强制从环境变量读密码（合理），但 **API 容器读不到 `.env`？** 实测容器内 `MYSQL_PASSWORD` 由 compose 注入，API 正常运行。切勿打印或落盘 `.env` 内容。

### 4.3 离线导出脚本审查（`p_book/model/export_recommendations.py`）

- 可插拔结构（`BUILDERS` 字典）设计合理，可直接扩展 `lightgcn` 等 builder。
- 当前问题：
  - 写入表 `t_recommendation` 主键 `(user_id, method, rank_no)`，**没有批次/版本维度**，重导会覆盖同 method 旧结果（`ON DUPLICATE KEY UPDATE`），无法保留历史批次、无法标记模型版本、无法回滚。
  - `user_id` 直接是 BX 用户 ID，无主体类型字段，无法区分平台用户。
  - 只在 `api` 容器文档中给出运行方式，但该容器 **没有 torch**，无法在此加载 LightGCN / MCCLK；需要独立的离线导出执行方式（宿主机 GPU Python 3.11 或独立环境），并解决数据库写入通道。
  - 候选池 300 本硬编码，对模型推荐不适用（LightGCN 需在全量 / 子集候选空间排序）。

---

## 五、前端 Vue3 审查

### 5.1 页面现状（`web/src/App.vue` 8 个 Tab，无 vue-router）

| 页面 | 文件 | 已实现 | 缺口/问题 |
|---|---|---|---|
| 数据大屏 | `DashboardView.vue` | 8 张统计卡（接口返回 9 项，`rec_users` 未展示）、评分分布柱图、清洗账目表 | 无用户行为、收藏、推荐请求、模型使用、任务执行、Kafka 指标；无数据缓存/加载态骨架 |
| 书目检索与画像 | `BooksView.vue` | 关键词检索、分页、详情（评分分布图 + OL 富化区） | 无封面/简介展示；**无作者/年份/评分筛选**；无搜索/浏览行为上报；详情图表二次打开复用旧实例（B4）；无“评分”交互 |
| 评分预测排序 | `PredictView.vue` | 高口碑榜 + OL 冷启动榜（SQL 基线），页面有“基线”标注 | 未接 MLP 模型分；无模型版本切换；冷启动 `ol_avg` 可能为空 |
| 个性化推荐 | `RecommendView.vue` | 选择活跃用户 → Top-10 卡片、理由、method 徽章 | 仅 BX 用户 + popularity；无平台用户入口；无“来自模型/兜底”区分；无收藏/点击按钮；用户下拉最多 50 人且是 BX ID |
| 用户兴趣引导 | `ProfileView.vue` | 实际是**用户画像查询**（评分历史） | 页面 note 声称“勾选兴趣获得内容匹配推荐、评分满 5 条自动并入协同过滤”，**无任何实现**（文案与功能不符，B3）；无兴趣状态管理 |
| 回放实时监测 | `ReplayView.vue` | 39 个回放窗口的条数/均分图 + 前 20 行表 | 无 live 刷新；无平台实时行为区分；`onBeforeUnmount` 移除未注册的 resize 监听，图表无自适应；表格 `:key="w.window_start"` 多 run 时可能重复 |
| 模型分析 | `ModelsView.vue` | MAE 对比图 + 指标明细表 | 硬编码“MLP 0.4845…”文案；图表只画 MAE（NCF 行无 MAE 被过滤）；无 LightGCN/MCCLK 指标；无模型注册/版本/服务状态 |
| 系统说明 | `AboutView.vue` | 读 `/api/meta/system` 展示 | 文案中的“离线模型”目前仅有 popularity 基线，需在后续更新口径 |

### 5.2 前端工程现状

- 依赖仅 `vue 3.5.13` + `echarts 5.6.0`，Vite 6 构建，产物 `web/dist` 由 nginx 服务，`/api/` 反代到 `api:8000`；同源无 CORS。
- **无状态管理（Pinia）、无路由、无请求封装/统一错误处理**：各组件直接 `fetch`，未检查 `r.ok`，404/422 的 JSON 会被当成正常数据进入后续逻辑再抛错。
- 新增页面需要宿主机 `npm run build` 后重建 frontend 镜像/容器（AGENTS.md 已注明）；**不要引入新 npm 包**，沿用 Vue + ECharts 即可。
- 没有登录页、注册页、个人中心、行为埋点、管理后台。

---

## 六、已有模型与平台接入现状

| 模型/成果 | 产物位置（只读，不得覆盖） | 阶段结论（已验收） | 平台接入状态 |
|---|---|---|---|
| 口碑预测 MLP | `项目代码/model_experiments/rating_prediction/…`、`model_datasets/stage3_text/models/mlp_*.pt`；`model_metrics` 有 0.4845 | MAE 0.4845（优于基准 0.5052） | ❌ 未接入；`/api/predict/baseline` 仍是 SQL 规则 |
| NCF | `model_datasets/stage4_ncf/models/ncf_best.pt`；`model_metrics` 有 0.5048/0.3445 | 低于热门榜基线（0.5120/0.3507） | ❌ 未接入，且不应作为主推 |
| LightGCN | `stage5_lightgcn/checkpoints/lightgcn_final.pt`（md5 `d292a1fd…`），test 指标 R@20=0.5942 / N@20=0.4053（验证 R@20=0.5902 / N@20=0.4096） | 系统集成的主要推荐算法候选 | ❌ 未接入；无导出 builder、无服务入口 |
| MCCLK v2.1（E1/E2/E4/E5） | `stage6_mcclk/training_v2_1/runs/formal/<exp>/grid/lr0.001_reg0.001/best_checkpoint.pt`（4 个最佳 ckpt，md5 见 `final_test_v2_1/checkpoint_manifest.json`）；test 最佳 E5 R@20=0.5417 / N@20=0.3631 | 四组均未超过 LightGCN 与 Popularity；不得设为默认 | ❌ 未接入，保持“实验模型”定位 |
| Popularity | 规则（评分人数 + 均分）；`t_recommendation` 现有 33,050 行 | 基线/兜底 | ⚠️ 仅通过离线脚本静态落库，API 兜底口径不一致 |
| E3 文本 kNN | 未实施 | — | ❌ 不启动 |

- 平台侧**没有任何加载 checkpoint 的代码**；`app/` 中无 torch 引用，`t_recommendation` 无模型版本字段。
- 阶段六模型实验使用独立 Python 3.11 GPU 环境（torch 2.11.0+cu126，RTX 4050 6GB），与 `bigdata-lab` 容器环境隔离；后续 LightGCN 离线导出应复用该 GPU 环境或 CPU 版现有环境，**不修改两个 Python 环境、不重训模型**。
- 当前模型文件与平台代码之间没有任何硬编码路径耦合，具备“离线导出 → 表契约 → API 查表”的解耦基础。

---

## 七、发现的问题与风险清单

| 编号 | 级别 | 问题 | 位置/证据 | 影响 |
|---|---|---|---|---|
| B1 | 高 | `/api/recommend/popular` 被 `/api/recommend/{user_id}` 先注册遮蔽，恒 422 | `app/api.py:223` 先于 `:229`；实测 422 | 热门推荐接口不可用 |
| B2 | 高 | 图书详情的 OL 富化恒为 null：`ol_books_clean` 全 13 位 ISBN，`bx_books_clean` 270,928/270,930 为 10 位，等值 JOIN 命中 0 | `app/api.py:137`；SQL 实测 join=0 | “Open Library 增强信息”在详情页永远看不到 |
| B3 | 中 | “用户兴趣引导”页文案承诺的兴趣勾选、满 5 条并入协同过滤均无实现；导出实际阈值为 20 条/3,305 用户 | `ProfileView.vue` note 与 `export_recommendations.py` | 误导验收/演示 |
| B4 | 中 | 图书详情二次打开时 `chart ??= echarts.init(plot.value)` 复用旧 DOM 实例，图表空白；Resize 监听未解绑 | `BooksView.vue:27,40` | 交互缺陷 |
| B5 | 中 | 导出表 popularity（候选池前 300、用户≥20）与兜底 `_popular_fallback`（全量 ≥25）口径不一致；兜底对未知用户亦返回同榜单且无来源区分 | `app/api.py:200-225`、`export_recommendations.py:26-52` | 推荐结果不可复现/不可解释 |
| B6 | 中 | `/api/summary` 每请求 9 次 COUNT，1.30s；书目 `LIKE '%kw%'` 3.10s；无缓存、无分页越界保护 | 实测；`app/api.py:104` | 演示卡顿，并发差 |
| B7 | 中 | `model_metrics` 无 LightGCN/MCCLK；ModelsView 硬编码文案，图表只画 MAE | `ModelsView.vue:9,26`；MySQL 查询 | 模型管理形同虚设，与阶段五/六成果脱节 |
| B8 | 中 | 无任何平台用户、鉴权、行为写入能力；`t_recommendation.user_id` 与 BX 用户强绑定 | 代码与表结构 | 平台业务闭环缺失，ID 混用风险 |
| B9 | 中 | 宿主内存仅剩 ~0.84GB；API 容器 512MB 且无 torch；`/lab` 只读 | 系统实测、`compose.yaml` | 不能把推理塞进 API 容器；迁移/构建需避开内存峰值 |
| B10 | 低 | `recent_ratings` 字段名与排序（rating DESC）不符；`page<=0` 未校验；无统一异常处理 | `app/api.py:104,171` | 语义与健壮性 |
| B11 | 低 | `ReplayView` 未监听 resize；`:key` 在多 run 时可能重复；未校验 `r.ok` | `ReplayView.vue`、各组件 fetch | 展示缺陷 |
| B12 | 低 | `sql/` 只有 `01-schema.sql`、`03_web_tables.sql`，缺 AGENTS.md 提到的 `02-features.sql`；各表 DDL 分散在脚本里 | `sql/` | 新环境初始化不完整 |
| B13 | 低 | `/api/popular` 无前端使用；大屏未展示 `rec_users` | `api.py:143`、`DashboardView.vue` | 能力闲置 |

---

## 八、对照阶段七需求的差距总览

| 需求域 | 现状一句话 | 差距 |
|---|---|---|
| 用户管理 | 只有 BX 数据集用户与只读画像，无平台账号 | 需新增平台注册/登录/会话、个人资料、平台评分/收藏/行为查询 |
| 图书管理 | 列表/分页/关键词/详情已有；封面/简介数据本身不存在；OL 富化失效 | 需修复 ISBN 关联、补筛选/排序、补行为按钮；封面/简介只能标注“未采集”，不得伪造 |
| 推荐服务 | 只有 popularity 离线表 + 不一致兜底 | 需新增 LightGCN 离线导出与批次表、冷启动规则、排除已交互、来源/理由、缓存/批次管理；区分平台用户与 BX 用户 |
| 用户行为系统 | 完全缺失（无事件表/接口/收藏/评分/点击/搜索日志） | 需建事件模型（event_id 幂等、event_time/received_at 分离）、写入接口、关注兴趣更新、统计 |
| 实时数据处理 | 有历史回放脚本与静态结果；无平台实时行为流 | 需新增行为事件→outbox→Kafka→流处理/汇总链路，明确区分“历史回放/平台实时” |
| 模型管理 | 只有 10 行旧指标表，无注册/版本/产物/服务状态 | 需建模型注册表，登记 MLP/NCF/LightGCN/MCCLK/Popularity；默认服务模型可配置（LightGCN 为候选） |
| 数据可视化 | 8 页只读大屏，指标有限 | 需补平台行为、推荐请求/任务/模型使用/Kafka 队列等真实指标，全部来自真实表 |
| 工程健壮性 | 单文件路由、无测试、缓存缺失、4 个已复现缺陷 | 需在不重构前提下增量修复并补验收测试 |

---

## 九、审查结论

- 现有系统是**阶段八的只读展示原型**，可作为阶段七的稳定基线；其“离线导出 → MySQL 表 → FastAPI 查表 → Vue 展示”的解耦方向正确，应保留并扩展，而不是推倒重写。
- 阶段七的真实工作量集中在：**平台账号与两套用户 ID 隔离、行为事件采集与消息链路、版本化推荐批次与 LightGCN 离线导出接入、模型注册与可视化补齐**；同时修复 B1/B2/B3/B4/B5 等已复现缺陷。
- 所有新增能力必须以“**新增表 + 新增路由 + 新增页面/区块 + 新增离线脚本**”方式叠加，不改动阶段一至六数据与模型产物、不覆盖 `t_recommendation` / `model_metrics` 既有口径、不伪造业务数据。
- 下一步详见 `stage7_implementation_plan.md` 与 `stage7_module_matrix.md`；**本次审查未修改任何现有文件，未启动开发**。

---

## 十、修订与核验补充（2026-12-27 实施前置审查实测）

> 本节为后续只读实测的补充与更正，**正文第一至九节保持原貌、不回改历史记录**；与本节冲突处，以本节实测为准。对应的实施计划已更新为 v2（`stage7_implementation_plan.md`）。

### 10.1 对前文环境/依赖描述的事实更正

1. **`api` 容器依赖**（第 2.1 节）：实测另有 `kafka-python 2.0.2`、`pyspark 3.5.5`、`py4j`；仍**无 torch / numpy / pandas**（`import numpy` 失败）。API 容器上限 512MiB/0.5 核、启动无 `--reload`、挂载 `./:/lab:ro`——修改宿主机代码后必须重启 api 容器才生效。
2. **`workspace` 容器**：除既有包外实测有 `kafka-python 2.0.2`、`PyMySQL 1.1.1`、`pyspark 3.5.5`；无 torch；3GiB/2 核；`/lab:ro`、`/checkpoints:rw`（现 30MB）；`/opt/spark/bin/spark-submit` 与 `/opt/hadoop/bin/hdfs` 不在 PATH。
3. **Kafka 版本**：实际运行镜像为 `apache/kafka:4.3.1`（`compose.yaml` 写的 3.9.1 被 `compose.host.yaml` 覆盖）；broker 声明 `KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`；现有 topic 2 个、无活跃 consumer group；Spark 3.5.5 的 `spark-sql-kafka-0-10_2.12-3.5.5.jar` 与 `spark-token-provider-kafka-0-10_2.12-3.5.5.jar` 已存在，历史回放已验证可用；**新 topic 端到端未验证**。
4. **网络**：合并后的 `bdprac-20261206_default` 实测 `internal=false`（`compose.host.yaml` 覆盖 `compose.yaml` 的 true）。
5. **宿主机环境**：Python 3.11.3 已装有 `torch 2.11.0+cu126`、`numpy 2.2.6`、`pandas 2.2.2`、`pymysql 1.1.1`；Node v22.23.4 / npm 10.9.9；`web/node_modules` 含 vue 3.5.13、echarts 5.6.0、vite 6.0.7；GPU 为 RTX 4050 Laptop 6GB（空闲约 5.8GB，未加载 checkpoint 验证）。原“宿主机缺 MySQL 驱动、需 CSV+LOAD DATA”的担心不成立（CSV 仅作退路）。
6. **资源**：实测宿主物理内存 15.75GB、**可用约 0.40GB**（比第 1 节记录的 0.84GB 更紧）；C 盘剩余约 26GB；Docker 镜像/卷/构建缓存合计约 13GB（均不清理）。
7. **MySQL 参数**：8.4.11，`time_zone=SYSTEM`（实际值未核实，计划统一在连接级 `SET time_zone='+00:00'`）、`innodb_buffer_pool_size=128MB`、`max_connections=151`；`student@%` 对 `practicum.*` 有 ALL。
8. **`web/Dockerfile` 为 `COPY dist`**：前端无源码挂载，`npm run build` 后必须重建 frontend 镜像/容器才生效（正文 5.2 已提及，此处明确为部署约束）。
9. **前端未检查 `r.ok`**：各组件直接 `fetch().then(r=>r.json())`，404/422/500 的 JSON 会被当正常数据进入逻辑（补充第 5.2 节）。
10. **API 路由顺序**：`/api/recommend/{user_id}`（L223）先于 `/api/recommend/popular`（L229）。

### 10.2 新发现缺陷（实测，编号续前）

| 编号 | 级别 | 问题 | 位置/证据 | 影响 |
|---|---|---|---|---|
| B14 | 高 | `/api/books` 关键词过滤恒真：SQL `WHERE %s='' OR b.title LIKE %s …`，参数 `("" if kw else "''", like, like, like)`，`kw` 非空时第一条件为 `''=''` 恒真。实测 `kw=harry` 与 `kw=zzzzqqq` 均返回 `total=270930` 且前三条完全相同 | `app/api.py:104` 附近；curl 实测 | 现有“关键词检索”功能事实失效，是 P2 第一项修复内容 |
| B15 | 中 | `/api/books?page=0&size=3` 返回 **HTTP 500**（`OFFSET -3`；`page` 无 `ge=1` 校验） | `app/api.py:105`；curl 实测 | 参数健壮性缺陷，P2 修复并加回归 |
| B16 | 中 | `ol_books_clean.average_rating` 全为 NULL（2,443/2,443）；`feat_books.ol_enriched=1` 仅 26 行；ISBN 实测：OL 全 13 位（978：2,367，979：76 不可转 10 位），标准 13→10 换算后命中 `bx_books_clean` **214** 条，原始等值 JOIN 命中 0；`etl_metrics` 的 627 为变体口径未确认 | MySQL 只读 SQL + 换算探测 | 原计划“覆盖全部 2,443 本”的预期不成立；富化上限与冷启动候选需按真实口径修正（B2 连带：`/api/predict/baseline` 冷启动 `bx_cnt` 因错配恒 0） |
| B17 | 低 | 磁盘存在未入库的 Open Library 扩展集：`项目代码/openlibrary_collector/expanded_dataset/`（约 5,040 本去重、2,803 条简介含 cover_url；`new_books_dedup.jsonl`/`descriptions.jsonl`/`books_enriched.jsonl`/`processed/descriptions_new.jsonl`） | 目录与报告文件实测 | 与“封面/简介未采集”表述冲突；阶段七决定不导入、不改 `ol_books_clean`，页面写“在线数据库尚未收录” |
| B18 | 低 | 映射与训练数据哈希未被阶段五报告记录（grep 无命中）：`stage4_ncf/mappings/user_id_map.json`（68,160 条，md5 `e75b98e9…`）、`book_id_map.json`（149,734 条，md5 `4848f985…`）、`train_positive.csv`（213,559 行，md5 `8ff57305…`） | 哈希实测 | 导出前必须显式断言哈希与映射规模；LightGCN 局部索引排序需复现 `graph_builder.py`，不得用 stage4 全局索引直接查 embedding |

### 10.3 阶段五/六产物实测哈希（供 P0/P4 对照）

- 阶段五：`stage5_lightgcn/checkpoints/lightgcn_final.pt`（36,510,057 B；md5 `d292a1fd0af4a2a35a31b767bf7cf2da`；sha256 `787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea`）；`models/lightgcn.py` md5 `c18ad0654d5f0c98b7362f03b39381c9`；`graph_builder.py` md5 `545d445c7da5e44f3089a65601d1d7cf`；`data_loader.py` md5 `4771d6337dca415ab8cf883362b39b71`；`data/train_positive.csv` md5 `8ff573052adbcd4f898dc54d7042f083`；`eval_candidates_test.pkl` md5 `45902578…`。**checkpoint 内部结构未加载（未核实）**。
- 阶段六：四组 `best_checkpoint.pt` md5 与 `final_test_v2_1/checkpoint_manifest.json` 一致（E1 `b551a1f0…` 49,562,992 B；E2 `2e552f5e…` 49,546,608 B；E4 `33ec31e8…` 49,565,168 B；E5 `c6843034…` 48,199,280 B）；test R@20/N@20：E1 0.487349/0.333341、E2 0.520825/0.324188、E4 0.487738/0.333740、E5 0.541650/0.363113。

### 10.4 对“下一步”的更新

- 前置审查结论为：**修改计划后可以进入 P0**。计划已按审查意见修订为 v2（见 `stage7_implementation_plan.md`），矩阵同步校准（见 `stage7_module_matrix.md`）。
- 本轮仅修订上述规划文档；**未执行 P0、未创建备份、未执行 SQL、未改动任何业务代码/数据库/模型/容器/依赖/Compose**，停在规划修订验收点等待人工确认。
