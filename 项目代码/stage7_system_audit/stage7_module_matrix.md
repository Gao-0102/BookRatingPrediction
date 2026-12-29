# 阶段七：功能模块实现状态矩阵（stage7_module_matrix）

- 审查时间：2026-12-27（UTC+8）
- 同步修订：2026-12-27（与 `stage7_implementation_plan.md` v2 对齐；依据前置审查实测补充 B14–B18 与口径修正）
- 判定口径：以当前仓库源码与实际运行环境核验为准，**不把文档/页面文案当作已实现**。
  - ✅ 已实现：有可用代码路径 + 实际数据/接口验证通过
  - ⚠️ 部分实现：有代码或数据，但能力不完整、口径不一致或存在已复现缺陷
  - ❌ 未实现：无代码、无表、无接口
- 对应代码位置均相对于仓库根目录 `工程项目实习/`。

## 一、总矩阵

| 模块 | 已实现 | 部分实现 | 未实现 | 对应代码位置 | 后续工作（对齐实施计划 v2） |
|---|---|---|---|---|---|
| **1. 用户管理** | — | ⚠️ BX 活跃用户列表（`/api/users`）、BX 用户画像与评分历史（`/api/users/{id}`，`recent_ratings` 实际按 rating 降序而非时间序） | ❌ 平台注册、登录、会话、登出；❌ 用户基本信息维护；❌ 平台用户评分写入；❌ 平台用户行为记录；❌ 用户兴趣状态；❌ 用户与 BX ID 的显式映射机制 | `bigdata-lab/app/api.py:157-176`；`bigdata-lab/sql/03_web_tables.sql:8-16`；`bigdata-lab/web/src/components/ProfileView.vue` | P1 新增 `t_platform_user/t_platform_session/t_platform_profile/t_platform_rating/t_user_favorite/t_user_interest`；P2 新增 `/api/auth/*`、`/api/me/*`（PBKDF2、HttpOnly Cookie、CSRF、登出吊销、登录失败锁定、`init_admin.py`）；两套用户 ID 严格隔离 |
| **2. 图书管理** | ✅ 书目分页列表、书名/作者关键词检索（但见右侧缺陷）；✅ 图书详情基础信息；✅ BX 评分分布 | ⚠️ **关键词过滤实际失效**：`WHERE %s='' OR ...` 恒真（B14 实测 `kw=harry` 与 `kw=zzzzqqq` 均返回 total=270,930）；⚠️ `page<=0` 致 OFFSET 错误 HTTP 500（B15）；⚠️ OL 富化恒为 null（`ol_books_clean` 全 13 位 vs `bx_books_clean` 270,928/270,930 为 10 位，直接等值 JOIN 命中 0；标准 13→10 换算实测命中 214，B2）；⚠️ 仅关键词筛选，无作者/出版社/年份/评分筛选与排序；⚠️ 搜索全表 LIKE，约 3s；⚠️ `/api/popular` 存在但前端未用 | ❌ 封面字段与展示（现有在线库无 cover 列，不得伪造）；❌ 图书简介（在线库无 description 列）；❌ 评论/文本；❌ 用户评分/收藏/行为入口；❌ 搜索/浏览埋点 | `bigdata-lab/app/api.py:104-140,143-151`；`bigdata-lab/sql/03_web_tables.sql`；`bigdata-lab/p_book/spark/build_features.py`（已有 ISBN 换算逻辑）；`bigdata-lab/web/src/components/BooksView.vue` | P2 **第一项**修复关键词过滤、`total` 同条件、`page>=1`/`size<=100`、作者/年份/排序筛选；新增 `t_book_isbn_link`（978→10 校验位、979 不转）并修复 `/api/books/{isbn}` 双路径富化，未命中返回 null+`not_covered`；P3-A 补评分/收藏/浏览接口；P5 修 B4 图表并加交互与“在线数据库尚未收录”文案 |
| **3a. 推荐服务（模型推荐）** | — | ⚠️ 离线导出框架 `export_recommendations.py`（BUILDERS 仅 popularity）；⚠️ `t_recommendation` 存 popularity 3,305 用户×Top10；⚠️ 查询时排除已评分（导出与兜底各自实现） | ❌ LightGCN 离线 Top-K 导出（checkpoint 未接入）；❌ 版本化推荐批次表/current 指针；❌ 推荐请求日志与用量统计；❌ 模型来源/版本写入结果；❌ 结构化理由；❌ 推荐接口区分平台用户/BX 用户 | `bigdata-lab/p_book/model/export_recommendations.py`；`bigdata-lab/sql/03_web_tables.sql:18-28`；`bigdata-lab/app/api.py:179-231`；产物 `项目代码/model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt`、`stage6_mcclk/.../best_checkpoint.pt` | P4-A 先做只读加载兼容性检查；`export_lightgcn.py` 断言 md5/sha256 与映射哈希、复现 `graph_builder.py` 局部索引、分块打分、排除用户全部 `bx_ratings_clean` 已评分、覆盖 47,020 warm 用户写 `t_rec_batch/t_rec_item`；`export_popularity.py` 统一口径；current 用 `current_key` 唯一约束 + 事务切换；P4-B 新增 `/api/recommend/bx/{id}`、`/api/me/recommendations`、`/api/recommend/popular`；P1 初始默认 Popularity，LightGCN 仅 `registered` |
| **3b. 推荐服务（冷启动/兜底）** | ✅ 匿名/未知用户返回热门榜兜底（`_popular_fallback`） | ⚠️ 兜底候选池（全量 `cnt>=25`）与离线 popularity（`LIMIT 300`）不一致（B5）；⚠️ 未知用户同一榜单且无来源标识；⚠️ 兜底 `NOT IN` 子查询；⚠️ `/api/recommend/popular` 路由遮蔽恒 422（B1） | ❌ 平台新用户基于兴趣标签的规则推荐；❌ 新书（OL 无评分）入口；❌ 全类型已交互过滤（现仅排除 BX 评分） | `bigdata-lab/app/api.py:200-231`、`bigdata-lab/web/src/components/RecommendView.vue` | P2 修路由顺序；P4-A/4-B 统一候选定义（评分人数≥25、排序后前 300，写入配置与 `config_json`）；用户不在当前 LightGCN 批次/图外→回退 Popularity（批次或 SQL 兜底，非空）；平台用户规则推荐排除 `t_platform_rating`∪`t_user_favorite`；新书接口 `/api/books/new-releases` 标注规则排序未接模型 |
| **4. 用户行为系统** | — | ⚠️ 仅有只读历史评分表 `bx_ratings_clean`；⚠️ `app/events.py` 为 4 条样例 JSONL 的 Kafka 演示脚本，非平台业务 | ❌ 搜索/浏览/收藏/取消收藏/评分/点击推荐的事件采集接口与事实表；❌ `event_id` 幂等（1062 判定）；❌ `event_time`(UTC)/`received_at` 分离；❌ 收藏状态表；❌ 平台评分表；❌ Outbox（默认时间+索引+退避/死信）；❌ 分钟统计与兴趣确定性重算；❌ 行为触发刷新标记 | `bigdata-lab/p_book/stream/replay_ratings.py`（仅历史回放）；`bigdata-lab/app/events.py`（演示）；`bigdata-lab/sql/01-schema.sql`（演示表） | P1 建 `t_behavior_event/t_event_outbox/t_behavior_stats_minute/t_user_interest/t_rec_dirty_user/t_platform_rating/t_user_favorite`；P3-A 实现 `/api/events` 与便捷接口（同事务写事件+副作用+outbox，仅 1062 判重，提交后才返回成功）；P3-B relay 与 Spark 按事实表全量重算分钟统计与 `interest_v1` 兴趣（流只触发） |
| **5a. 实时数据处理（历史回放）** | ✅ 383,793 条历史评分 Kafka 回放；✅ Structured Streaming 10s 窗口/30s watermark 写 `bx_replay_stats`（39 窗口）；✅ 前端回放页与模拟时间标注 | ⚠️ 仅 1 次回放结果，无重跑/进度 API；⚠️ 一次性 `availableNow`，当前无活跃流任务 | ❌ 回放任务管理接口/状态表；❌ 多 run 对比 | `bigdata-lab/p_book/stream/replay_ratings.py`、`replay_stats.py`；`api.py:274-283`；`ReplayView.vue` | 历史回放链路保持不动；仅补“历史回放”显式标识；P5 修 ReplayView `:key` 与 resize |
| **5b. 实时数据处理（平台行为流）** | — | — | ❌ 平台事件→Kafka 中继（outbox 轮询）；❌ 平台行为流处理（分钟统计/兴趣/脏用户）；❌ 消费进度/异常恢复观测；❌ 前端平台实时事件展示 | 无（`app/stream.py`、`app/events.py` 为演示） | P3-B 显式创建 `platform-behavior-events-v1`（3 分区、RF1）；`relay_outbox.py`（workspace，kafka-python）状态机+退避+死信；`platform_behavior_stream.py`（Spark，foreachBatch 用 pymysql 对事实表全量重算）；独立重算脚本；新 topic 端到端属 P3-B 验收（当前未验证）；与回放严格分表分展示 |
| **6. 模型管理** | ✅ API 只读 `model_metrics`（10 行旧指标）；✅ ModelsView 表格 | ⚠️ 页面硬编码文案（B7）；图表仅 MAE；⚠️ 指标无 LightGCN/MCCLK；⚠️ 无版本/协议/产物出处 | ❌ 模型注册表与版本；❌ 产物路径/哈希登记；❌ 加载入口（离线导出器绑定）；❌ 服务默认模型配置；❌ 多模型对比与切换；❌ 状态生命周期；❌ E3（不实施） | `api.py:289-295`；`model_common.py`；`ModelsView.vue`；`stage6_mcclk/final_test_v2_1/checkpoint_manifest.json` | P1 建 `t_model_registry`（role=用途：baseline/production_candidate/experiment/rating_model；status=生命周期：registered/active/disabled/retired；规范化相对路径）并登记 8 条（popularity、lightgcn、mcclk_e1/e2/e4/e5、mlp_rating_predictor、ncf_neumf）；初始默认 popularity，LightGCN 仅 registered，MCCLK/NCF/MLP 禁设默认；P4-B 新增 `/api/models` 与 admin 激活/状态接口；P5 重写 ModelsView 数据驱动并分列 val/test |
| **7. 数据可视化** | ✅ 大屏 8 卡 + 评分分布 + 清洗账目；✅ 回放窗口图/表；✅ 模型 MAE 图/表；✅ 图书详情评分分布 | ⚠️ `rec_users` 未展示；⚠️ `/api/summary` 约 0.87–1.3s 无缓存；⚠️ 模型页硬编码 | ❌ 平台用户数/行为总数/收藏数；❌ 用户活跃；❌ 热门图书排行页；❌ 推荐请求量与模型使用分布；❌ 推荐任务/批次状态；❌ Kafka 积压/outbox 指标；❌ 平台评分统计 | `api.py:63-79`；`DashboardView.vue`、`ModelsView.vue`、`RecommendView.vue`、`BooksView.vue` | 不建 `t_metric_cache`，用进程内 TTL 30s 缓存（`app/cache.py`，响应带 `generated_at`，单进程局限如实说明）；P4-B/P5 新增 `/api/stats/*` 真实聚合；P5 增加平台运营/推荐服务/事件链路分区，空态显示 0/暂无，历史回放与平台实时分区标注 |

## 二、按验收模块汇总（通过/缺口）

| 需求模块 | 已实现要点 | 关键缺口 | 优先级 |
|---|---|---|---|
| 用户管理 | BX 用户只读画像 | 平台账号体系、平台评分/收藏/行为/兴趣 | P0 |
| 图书管理 | 检索、分页、详情、评分分布（但关键词过滤与分页校验已失效） | 关键词/分页修复、OL 富化关联（实际命中 214）、筛选、封面/简介（在线库无数据需标注） | P1 |
| 推荐服务 | popularity 离线结果、兜底、排除已评分 | LightGCN 接入、版本化批次与 current、平台/BX 隔离、来源展示、冷启动、统一兜底口径 | P0 |
| 用户行为系统 | 无（仅只读历史评分） | 事件采集、幂等（1062）、收藏、平台评分、点击、搜索埋点、Outbox | P0 |
| 实时数据处理 | 历史回放链路完整、前端标注 | 平台实时行为流、outbox 中继、确定性重算、任务观测 | P1 |
| 模型管理 | `model_metrics` 只读页 | 注册表（8 条种子）、版本/产物/协议、默认模型配置、LightGCN/MCCLK 指标 | P0 |
| 数据可视化 | 大屏/回放/模型/图书图表 | 行为、推荐用量、批次、队列等真实指标 | P1 |

## 三、重要口径备注（v2 校准）

1. **两套用户 ID 严格隔离**：`bx_users_clean` / `t_user_profile` / `t_recommendation` 中的 `user_id` 是 Book-Crossing 数据集用户 ID；平台账号使用新表自增 ID，两者不得互查、不得按数值相等关联。**LightGCN 覆盖的 47,020 是图内 warm 用户，不是平台注册用户；阶段四映射 68,160 也不等于 47,020。**
2. **历史回放 ≠ 平台实时行为**：`bx_replay_stats`（39 行，单 run）是历史评分按模拟时间回放结果；平台行为只写新表/新主题并单独展示。
3. **模型结论（已验收，不得违背）**：MCCLK v2.1 四组均未超过 LightGCN 与 Popularity（test 最佳 E5 R@20=0.5417 / N@20=0.3631；LightGCN 0.5942 / 0.4053；Popularity 0.6088 / 0.3799）；只做实验登记，不设默认；NCF 亦不默认；MLP 仅评分预测登记。初始服务默认模型为 Popularity，LightGCN 在 P4 批次 ready 并校验后才可激活。
4. **不伪造数据**：
   - 在线 MySQL `ol_books_clean` 无 description/cover 列，`average_rating` 全为 NULL（2,443/2,443）；页面只能显示“在线数据库尚未收录”，不得生成占位假图假文；
   - 磁盘 `项目代码/openlibrary_collector/expanded_dataset/` 已有约 5,040 本去重书目、2,803 条简介、cover_url，但**未入 MySQL**；本轮阶段七不导入、不改 `ol_books_clean`，仅登记为待单独审批的离线增强数据集；
   - 所有统计来自 SQL 聚合或明确标注来源。
5. **ISBN 口径（实测）**：`ol_books_clean` 2,443 条全 13 位（978：2,367；979：76）；979 不能反向转 ISBN-10；标准 13→10 换算（未过滤校验位时）实测命中 `bx_books_clean` 214 条；原始等值 JOIN 命中 0；`etl_metrics` 的 627 为变体口径未确认，不计入；`feat_books` 中 `ol_enriched=1` 仅 26 行。
6. **推荐排除规则**：产品展示排除 BX 用户在 `bx_ratings_clean` 中全部已评分（非仅训练正样本）及平台用户已评分/已收藏；这是展示过滤，不改变阶段五/六已验收的离线评估口径；图外图书（95,591 之外）不参与 LightGCN 排序，只能由兜底或新书入口提供。
7. **时间统一 UTC**：平台 `DATETIME(3)` 全存 UTC，API ISO8601 输出带 `Z`，Spark 分钟窗口 UTC，连接级 `SET time_zone='+00:00'`。
8. **阶段一至六产物只读**：`model_datasets/`、`bigdata-lab/p_book/spark` 既有脚本与数据不在阶段七修改范围。
9. **缓存**：仅进程内 TTL 30s；不建 `t_metric_cache`。
