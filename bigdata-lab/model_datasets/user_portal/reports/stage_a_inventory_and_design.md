# 用户端整体重构 · 阶段 A 报告：现状盘点与页面设计

- 核实时点：2026-12-31
- 基线版本：`4dcce66`（工作区干净，10 个容器运行中：7 基础 + api / worker / frontend）
- 范围：仅做现状盘点、信息架构与 API 能力映射、缺口清单与分阶段计划；**阶段 A 不修改任何前端/后端/数据库/模型资产**
- 结论：现有后端已具备「认证 + 图书检索/详情（无简介/封面）+ 行为事件 + 兴趣聚合 + 动态推荐批次 + 推荐任务状态」闭环，可直接支撑首页、图书库、图书详情、行为交互、为我推荐、个人中心；但**首次兴趣冷启动持久化、我的书架列表/浏览历史、图书简介与封面字段、书级口碑在线推理、个人评分在线预测、预测历史**存在明确后端缺口。缺口部分已给出最小补充建议与数据结构建议，**未实施，等待人工确认后再进入对应阶段**。

## 1. 现有用户端盘点（8 个 Tab，`web/src/App.vue` 单页 Tab 机制）

当前用户端不是路由页面：除 `/admin/*` 外全部通过 `App.vue` 的 `active` 状态切换 Tab 组件（hash 仅用于 `/admin`）。

| 现 Tab | 组件 | 实际功能 | 现有 API | 新信息架构处置 |
|---|---|---|---|---|
| 数据大屏 | `DashboardView.vue` | 汇总数、评分分布、ETL 账目 | `/api/summary`、`/api/ratings/distribution`、`/api/etl/metrics` | 不在新主导航；可移入「关于/数据说明」或移除入口（API 保留） |
| 书目检索与画像 | `BooksView.vue` | 列表搜索/分页 + 内联详情 + ECharts 评分分布 + 评分/收藏 | `/api/books`、`/api/books/{isbn}`、`/api/me/book-state/{bx_book_id}`、`POST /api/events` | 拆为「图书库」+ 独立「图书详情」页，复用现有交互逻辑 |
| 评分预测排序 | `PredictView.vue` | 展示 `/api/predict/baseline` 的规则基线排序（高口碑榜/OL 冷启动候选） | `/api/predict/baseline` | 并入「智能预测」页，但必须标明为**基线规则排序**，不得宣称模型推理 |
| 个性化推荐 | `RecommendView.vue` | ① 我的动态推荐（真实行为驱动）② BX 历史用户离线推荐演示 | `/api/me/recommendations`、`/api/recommendation-tasks/{id}`、`/api/recommend/{user_id}`、`/api/users`、`POST /api/events` | 仅保留①作为「为我推荐」主内容；②BX 历史用户演示移出主导航（可放关于/实验演示，不动后端） |
| 用户兴趣引导 | `ProfileView.vue` | 实际是 **BX 历史用户画像查询**（`/api/users/{user_id}`），非平台注册用户兴趣 | `/api/users`、`/api/users/{user_id}` | 不沿用旧语义；新「个人中心」使用登录会话用户；BX 用户画像不进入主导航 |
| 回放实时监测 | `ReplayView.vue` | Kafka 历史回放窗口统计 | `/api/stream/replay` | 不在新主导航；可移入「关于/系统说明」 |
| 模型分析 | `ModelsView.vue` | model_metrics 指标表 | `/api/model/metrics` | 可移入「智能预测」页的模型说明区或「关于」页 |
| 系统说明 | `AboutView.vue` | 项目/数据源/技术栈说明 | `/api/meta/system` | 可并入首页底部说明或「关于」路由 |

现有登录/注册入口：顶栏「登录 / 注册」按钮 + `AuthView.vue`；P4-6 已实现登录/注册、HttpOnly Cookie、`/api/auth/me`、管理员登录自动跳转 `/#/admin/overview`、顶栏管理员「管理端」入口。

## 2. 后端能力盘点（按任务书 §十二 九项）

核对依据：`app/api.py`、`app/auth_api.py`、`app/events_api.py`、`app/recommendations.py`、`app/admin_api.py`（只读核对）、MySQL 实际表结构与 `t_model_registry`。

| 能力 | 状态 | 真实实现与边界 | 证据 |
|---|---|---|---|
| 认证 | ✅ 已实现，可直接接入 | `POST /api/auth/register`（注册即登录，role 固定 `user`）、`POST /api/auth/login`、`POST /api/auth/logout`、`GET /api/auth/me`（返回 `platform_user_id/username/display_name/role`）；会话 HttpOnly Cookie；管理员由受控脚本/运维提升，前端不可自提权 | `app/auth_api.py` |
| 图书库 | ⚠️ 部分实现，可前端适配 | `GET /api/books?kw=&page=&size=`：`kw` 匹配 title/author/isbn，分页 size≤100，固定按评分人数降序（无排序/筛选参数）；返回 `isbn,title,author,pub_year,publisher,rating_cnt,avg_rating`；**无 description / cover / 显式 source 字段**。`GET /api/books/{isbn}` 返回 book + distribution + `ol_enriched`(可空) + `bx_book_id`；`ol_books_clean` 仅 2,443 条富化数据（无封面/简介列） | `app/api.py:117-171` |
| 行为 | ✅ 已实现，可直接接入 | `POST /api/events`：`event_id` 幂等；`event_type ∈ {view,rating,favorite,unfavorite,search,click_recommendation}`；`user_id_type=platform_user_id` 身份只认登录会话（伪造他人 403、未登录 401）；图书类事件 `book_id_type` 仅 `bx_book_id` 且在映射表内；rating 为 1–10 整数；rating/favorite 为状态型（重复幂等、可改分/取消收藏）；`search` 需 payload.query 且长度≥2；成功后登记 outbox 推荐任务并返回 `task_request_id` | `app/events_api.py:79-216` |
| 兴趣 | ⚠️ 部分实现，需前端适配 | `GET /api/me/interest` 返回本人行为聚合（`state_version/top_interest{book_weights,counters,last_search}/profile_status`）；`GET /api/me/book-state/{bx_book_id}` 返回单本当前 `favorite_active/current_rating/last_state_event_time`；**无初始偏好存储、无 onboarding 完成标记、无批量状态列表**；兴趣键为 `bx_book_id`，返回不含书名 | `app/events_api.py:592-644` |
| 书级口碑预测 | ❌ 未实现在线推理，存在缺口 | 仓库有阶段二/三离线模型文件（如 `stage3_text/models/*.pt`）与离线预测 CSV，但**没有任何正式推理 API**；`t_model_registry` 中全部 `book_quality.*` 均为 `offline_usable=0, online_usable=0`、`inference_status=implemented_unusable/not_implemented`；`/api/predict/baseline` 只是基于 `bx_ratings_clean`/`ol_books_clean` 的规则排序列表，不是单书模型推理，且无输入特征/缺失值处理契约 | `app/api.py:268-303`；`t_model_registry` |
| 个人评分预测 | ❌ 未实现在线推理，存在缺口 | 无任何个人评分预测 API；`rating.bias` 为 `not_implemented`、`rating.ncf_neumf` 为 `smoke_tested`，`online_usable=0`；NCF 使用 Book-Crossing `user_id`/`book_id` 映射训练，**平台用户 `platform_user_id` 不在映射空间，且禁止混用**；不得用热门均分伪装个人预测 | `t_model_registry`；`stage4_ncf/mappings/` |
| 推荐 | ⚠️ 部分实现，可前端适配 | `GET /api/me/recommendations?top_k=20`（会话身份；无批次/无记录时 404）；每个 item 含 `bx_book_id,isbn?,title?,author?,rank,score,score_type,is_fallback,candidate_source,reason_code,reason_text,reason_metadata`；来源两类：`semantic_interest`（语义兴趣，个性化）/ `popular_fallback`（热门回退，非个性化）；`GET /api/recommendations/batches/{batch_id}` 可补 `generated_at/model_name/model_version`；`GET /api/recommendation-tasks/{request_id}` 可查 pending/processing/merged/success/failed；**无“不感兴趣”事件类型、无独立“立即重算”触发接口**；响应体本身不含 `generated_at` | `app/events_api.py:647-664`；`app/recommendations.py`；`recommendation_worker.py` |
| 我的书架 | ❌ 无集合查询 API（表已有数据） | `t_user_book_state` 已存在（按 `user_id_type=platform_user_id` 有 12 个用户、26 行）；但目前只有单本 `GET /api/me/book-state/{book_id}`；**无我的评分列表、我的收藏列表、最近浏览列表 API**；`t_behavior_event` 有个人事件但无查询接口；评分修改可复用 rating 事件，**删除评分无接口**；表里评分/收藏共用 `last_state_event_time`，无独立评分时间/收藏时间 | `app/events_api.py:621-644`；`t_user_book_state` |
| 预测历史 | ❌ 未实现 | 无预测记录表、无 POST/GET 预测历史 API；且在线推理本身尚不存在 | 全库无相关表/接口 |

其他既有数据事实（用于页面口径）：`bx_books_clean` 270,930 本；`ol_books_clean` 2,443 条；`feat_books` 7,312 本；`book_id_isbn_map.csv` 270,998 行映射；平台用户有 22 个（含历史测试/演示账号），行为事件 231 条；`t_recommendation` 仅 33,050 行 `method='popularity'`（BX 历史用户离线推荐，非平台用户动态推荐）。**普通用户列表/推荐/搜索不得编造封面或数据。**

## 3. 目标信息架构与路由规划（Hash 路由）

沿用现有 `vue-router@4.5` hash 模式（`/#/...`），**不引入新依赖**；`/admin/*` 路由、`AdminLayout` 及管理员统计 API 完全保持不变；普通用户端采用独立 `UserLayout`（顶部导航 + 内容区 + 页脚），不再使用旧 Tab 堆叠。

| 路由 | 页面 | 主要数据来源（全部为真实 API） | 核心交互 |
|---|---|---|---|
| `/` | 首页 Home | 未登录：`/api/books?size=...` 或 `/api/popular`（公开真实书目）；登录：`/api/auth/me`、`/api/me/recommendations`、`/api/me/interest`；`/api/me/book-state/{id}` | 搜索框跳转 `/library?kw=`；推荐摘要、热门/精选真实书目、最近评分/收藏/浏览（待 G2 接口补齐后展示，当前显示真实空态/不展示占位假数据）、智能预测入口、兴趣摘要 |
| `/library` | 图书库 Library | `GET /api/books?kw=&page=&size=`（仅用已支持参数） | 关键词搜索、分页、图书卡片（封面占位样式 + 书名/作者/均分/评分人数/出版年）；不展示虚假筛选/排序；点击进入详情 |
| `/books/:isbn` | 图书详情 Book Detail | `GET /api/books/{isbn}`、`GET /api/me/book-state/{bx_book_id}`；行为 `POST /api/events` | 展示书名/作者/ISBN/出版年/出版社/评分人数/均分/评分分布/OL 富化字段/来源标签；登录后打分（1–10）、收藏/取消收藏（提交后重新读取状态）；进入详情自动发 `view`（每次进入一次）；未登录引导登录；简介/封面缺失时显示真实缺省说明 |
| `/predict` → `/predict/reputation`、`/predict/personal` | 智能预测 Prediction（两个独立模块） | 当前无正式模型推理 API；可展示 `GET /api/model/metrics` 的离线模型说明（明确为实验指标）；`/api/predict/baseline` 仅作为“规则基线排序”展示且不冒充模型预测 | 模块 A 图书口碑预测：选择书/新书输入表单 UI 骨架 + 明确“在线推理未开放（原因）”状态；模块 B 我的个人评分预测：选择书 + 明确“模型暂不支持平台用户在线预测（冷启动/域外）”状态；不生成任何假分数 |
| `/recommend` | 为我推荐 Recommendations | `GET /api/me/recommendations?top_k=20`；`GET /api/recommendations/batches/{batch_id}`；逐条 `GET /api/me/book-state/{bx_book_id}`；`GET /api/recommendation-tasks/{request_id}`；`POST /api/events` | 推荐卡片 + 封面占位 + 理由 + 来源徽标（语义兴趣/热门回退）+ 批次/模型/生成时间；卡片内收藏/评分；查看详情；`click_recommendation` 记录；刷新（重新 GET，不伪装重算）；空态（404/无批次）+ 任务状态轮询；不提供“不感兴趣”（后端不支持） |
| `/my-books`（子标签 query：`?tab=ratings|favorites|views|predictions|interests`） | 我的书架 My Books | 现有可用：`GET /api/me/interest`（counters/last_search/book_weights 原样展示，无法解析书名时如实说明）；其余列表/浏览/预测记录待 G2/G6；后续可复用 `/api/me/book-state/{id}` | 我的评分（真实评分/最近状态变更时间；改分复用 rating 事件；删除评分不支持）、我的收藏（取消收藏复用 unfavorite）、最近浏览（待 API）、我的评分预测（待 G6）、我的兴趣（真实 counter/权重摘要 + 调整偏好入口，待 G1） |
| `/profile` | 个人中心 Profile | `GET /api/auth/me`、`POST /api/auth/logout` | 展示用户名/昵称/平台用户 ID/角色；兴趣设置入口（待 G1）、我的书架入口、管理员显示「管理端」入口、退出登录；不展示密码哈希/Cookie/内部字段 |
| `/onboarding` | 首次兴趣引导（3 步） | 第 1/2 步类别/主题/作者需后端偏好存储（G1）；第 3 步候选书列表可来自 `/api/books?size=...` | 进度条、上一步/下一步/跳过、完成后回首页；**在 G1 确认前不实现持久化，不以 localStorage/伪造评分代替**；仅对已完成/已跳过用户不再强制进入 |

导航建议：顶部品牌区（BookWise 可沿用项目名）+ 主导航「首页 / 图书库 / 智能预测 / 为我推荐 / 我的书架」+ 右侧用户区（未登录：登录/注册；已登录：昵称下拉 → 个人中心、我的书架、管理端[仅 admin]、退出登录）。移动端折叠为抽屉/底部导航（桌面优先，平板/手机适配）。

## 4. 页面/组件与视觉设计规划

**设计语言（普通用户端）**：现代书店/阅读平台气质，暖纸色底（`#f8f4ec` / `#fbfaf7`）、墨色文字（`#221f1a` / `#4b463d`）、陶土/木色主强调（`#a6543a`）、鼠尾草绿辅助（`#4f6f5e`）；标题用衬线字体栈（Georgia / Noto Serif SC 本地回退），正文无衬线；卡片少而精、留白、细分隔线；不沿用管理员后台蓝色仪表盘风格。所有页面统一按钮、徽标、输入框、分页、加载/空/错/未登录态。

**共享组件清单（计划新增 `web/src/user/` 或 `web/src/components/user/`）**
- `UserLayout.vue`、`UserNav.vue`、`UserFooter.vue`
- `BookCover.vue`（无封面字段：用书名/作者做确定性排版封面 + 明确 `aria-label`，不伪造图片）
- `BookCard.vue`、`BookGrid.vue`、`SearchBox.vue`、`Pagination.vue`
- `StateBlock.vue`（loading/empty/error/unauth 统一组件）、`SourceTag.vue`、`ReasonBadge.vue`
- `RatingInput.vue`（1–10）、`FavoriteButton.vue`、`Toast/InlineFeedback.vue`
- `PredictionUnavailable.vue`（诚实说明缺口）、`OnboardingStepper.vue`（Stage D 待确认后接持久化）
- 复用 `store/auth.js` 的 `auth/refreshAuth/logout/postEvent`（可把 `postEvent` 扩展支持自定义 payload，但保持原有签名兼容）

**图书来源标识口径**：仅依据接口真实字段——所有 `/api/books` 书目属于 `bx_books_clean`（标「Book-Crossing 主书目」）；详情若 `ol_enriched != null` 追加「Open Library 富化」；不虚构其他来源。封面/简介无真实字段 → 使用排版封面与「简介暂未接入」提示（不伪造）。

## 5. 缺口清单与最小后端补充建议（本阶段未实施，需确认）

| 编号 | 缺口 | 影响的页面/验收步骤 | 当前事实依据 | 最小后端补充建议（不改现有 API 语义） | 是否阻塞 |
|---|---|---|---|---|---|
| G1 | 初始兴趣冷启动无持久化、无完成状态、无偏好查询/更新 | 首次兴趣引导（步骤 3）、个人中心调整兴趣、我的书架-我的兴趣 | `POST /api/events` 仅支持 6 类行为事件，无 preference 类型；`t_platform_user`/`t_user_interest` 无偏好字段 | 新增 `GET/PUT /api/me/preferences`（需登录会话）：请求 `{genres:[], topics:[], favorite_books:[bx_book_id], skipped_steps:[]}`；响应含 `onboarding_completed, preferences, updated_at`；存储建议新增 `t_user_preference(platform_user_id PK/FK, preferences_json JSON, onboarding_completed TINYINT, created_at, updated_at)`（或在 `t_platform_user` 增加可空列，二选一需评审）。**明确与行为事件、评分、收藏分离**；在未确认前不使用 localStorage 冒充持久化，不把偏好伪装成 rating。若希望初始偏好影响推荐，需另行批准 Worker/兴趣口径改动（本任务禁止改推荐算法，建议先只做偏好展示与画像，或产品确认 onboarding 第 3 步仅通过真实 favorite 行为驱动） | **阻塞阶段 D 的持久化部分** |
| G2 | 我的书架列表缺失：我的评分/我的收藏/最近浏览无集合接口 | 我的书架（3 个子标签）、首页「最近浏览/最近评分或收藏」 | 仅 `GET /api/me/book-state/{book_id}` 单本；`t_behavior_event` 无查询 API；`t_user_book_state` 无独立评分/收藏时间字段 | 建议新增只读聚合接口：`GET /api/me/bookshelf?include=ratings,favorites,recent_views&limit=50` 或分别 `GET /api/me/book-states?kind=rating|favorite` 与 `GET /api/me/recent-views?limit=20`（会话身份；JOIN 书目返回 `isbn,title,author,bx_book_id`；返回 `last_state_event_time/updated_at` 并注明是“最近状态变更时间”而非独立评分时间）。评分删除若无接口，前端不提供删除按钮；修改评分可直接复用 rating 事件 | **阻塞我的书架列表与首页个人活动区** |
| G3 | 图书简介/封面/来源字段缺失；`/api/books` 无排序/筛选参数 | 图书卡片简介摘要、详情简介/来源、成熟筛选 | `bx_books_clean` 仅 5 列；`ol_books_clean` 无简介/封面列；描述文本仅存在于离线文件 `cleaned_descriptions.jsonl`/`unified_books.jsonl`；`/api/books` 只有 kw/page/size | 最小方案：① `/api/books/{isbn}` 补充只读 `description`（从既有 cleaned_descriptions 经评审后导入/读取，返回 `description, description_source, description_language`，无简介返回 null）；② `/api/books/{isbn}` 补充 `sources:["bookcrossing", "openlibrary"]` 可由表存在性推导；③ 如确需排序/筛选，再给 `/api/books` 增加 `sort` 白名单（如 `rating_cnt|avg_rating|pub_year|title`）与 `year_from/year_to`，否则前端只提供关键词+分页；封面无真实字段，**建议不做外部抓取，前端用排版占位封面并在页面说明** | 简介/筛选**部分阻塞**；基础列表可先用现有字段上线 |
| G4 | 书级口碑预测无正式在线推理 API | 智能预测-模块 A（验收步骤 8） | 模型文件与离线预测 CSV 在 `stage3_text/`，但无 API；`t_model_registry` 中 `book_quality.*` 全部 `offline_usable=0/online_usable=0` | 需先完成模型治理（选定正式模型、固定特征列/预处理/缺失值规则/输出范围），再新增 `POST /api/predict/book-quality`：输入 `{mode:"existing_isbn", isbn}` 或 `{mode:"new_book", features:{title,author,publisher,pub_year,description,...}}`；响应 `{status:"ok|unsupported", prediction, model_id, model_version, predicted_at, missing_fields, reason, features_used}`；明确新书仅作临时预测、不落库；输入缺关键特征时返回 `unsupported` 与原因。**本任务不训练模型、不新建推理服务；在 API 未提供前，阶段 E 只能交付“未开放/不可预测”的真实状态说明，不伪造预测分** | **阻塞模块 A 的真实预测** |
| G5 | 个人评分预测无正式在线推理 API，平台用户不在 NCF 域内 | 智能预测-模块 B（验收步骤 9） | `rating.ncf_neumf` `online_usable=0`，仅 BX ID 映射；`rating.bias` `not_implemented`；无 API；不得用热门均分冒充 | 建议先明确产品口径：平台注册用户当前没有可用的个性化评分模型（非“接口缺失”而是模型域不覆盖）。最小方案：若未来提供 `POST /api/predict/rating`，必须返回适用性元数据 `{status:"ok|unsupported|cold_start", predicted_rating, model_id, model_version, predicted_at, reason}`，平台用户在模型域外时返回 `unsupported/cold_start` 并说明原因；若要做真正预测需另行立项训练/接入平台行为模型（会触及算法，超出本任务）；不得将 BX 用户映射到平台用户 | **阻塞模块 B 的真实预测** |
| G6 | 预测历史无持久化 | 我的书架-我的评分预测、详情页预测对比 | 无预测历史表/接口，且在线推理未实现 | 在前述预测 API 确认后，新增 `t_prediction_history`（id, platform_user_id, book_id/isbn, prediction_type, predicted_value, model_id, model_version, input_snapshot_json, created_at）与 `GET /api/me/predictions`；当前阶段不建表 | **阻塞预测历史** |
| G7 | 「不感兴趣」反馈无事件类型 | 为我推荐-负反馈 | `ALLOWED_EVENT_TYPES` 无 `not_interested`/`dismiss` | 如确需该交互，需新增事件类型并定义其兴趣权重语义（涉及兴趣更新逻辑变更，须评审）；未确认前推荐页不展示该按钮 | 非阻塞（可不做） |
| G8 | `bx_book_id` 无法直接转书目详情/标题（兴趣权重展示、推荐 item 缺 isbn 时） | 我的书架-我的兴趣、推荐卡片兜底详情 | `/api/books/{isbn}` 只接受 ISBN；`/api/me/interest` 的 `book_weights` 仅 `bx_book_id` 键；推荐 item 的 `isbn` 依赖映射，缺失时无标题 | 最小方案：新增 `GET /api/books/by-bx-id/{bx_book_id}`（或让 `/api/books/{key}` 兼容 bx_book_id，需评审不破坏现有 ISBN 契约），或在 `/api/me/interest` 返回 `top_interest_books` 含 `bx_book_id/isbn/title/author` | 非阻塞（可展示真实空态/ID 权重并说明） |

## 6. 分阶段实施计划与停止点

- **阶段 A（本次完成）**：现状盘点、信息架构/路由规划、API 对照表、缺口清单、设计方向。**不改代码、不改后端、不改数据库结构**。停点：等待人工确认缺口处置（尤其 G1/G2/G4/G5/G6 是否批准最小后端补充；G3 简介是否必须）。
- **阶段 B（待启动）**：新建统一用户端布局与路由（`UserLayout` + 7 页壳 + 首页/登录注册视觉），保留认证/角色分流（普通用户→首页，管理员→`/admin/overview`）、保留管理员 `/admin` 路由与 API 不受影响；建立统一状态/卡片/排版封面组件。仅前端改动。
- **阶段 C（待启动）**：图书库（现有 `/api/books` 关键词+分页）、独立详情页、评分/收藏/浏览行为接入；回归验证行为事件、兴趣更新、Outbox、Worker 推荐批次链路不被破坏；不臆造不存在的排序/筛选/简介/封面。
- **阶段 D（需先确认 G1）**：首次登录兴趣引导 + 个性化推荐页（真实来源标注：`semantic_interest` / `popular_fallback`）。若 G1 未获批：引导页不得以 localStorage 或伪评分持久化，只能做“真实能力不可用”说明；推荐页可用现有 `/api/me/recommendations` 完成。
- **阶段 E（需先确认 G4/G5/G6）**：智能预测两模块、我的书架各子页。若推理 API 未提供：只实现真实缺口说明/不可预测状态与基线排序展示（明确非模型预测），不得调用训练脚本冒充在线推理，不编写随机/硬编码预测。
- **阶段 F**：整体回归验收（未登录/注册登录/退出/引导/图书库/详情/行为/推荐/预测边界/权限/管理员后台/P4-7 行为驱动闭环/控制台与网络错误/Docker 部署）。既有 P4-6/P4-7 UI 测试依赖旧 `.tabs` DOM 与按钮文案，阶段 B/C 重构后需同步更新选择器（仅测试适配，不改变后端断言口径）。

## 7. 阶段 A 结论

1. 用户端重构可直接建立在现有认证、图书查询、行为事件、动态推荐和推荐任务接口之上，无需改数据库结构与推荐算法即可完成阶段 B、C 与“为我推荐”主体。
2. 严格按“不伪造功能”原则，以下能力当前**无法真实实现**，已列为缺口并给出最小后端方案：初始兴趣偏好持久化/完成态（G1）、我的书架评分/收藏/浏览列表（G2）、图书简介与排序筛选（G3）、书级口碑在线预测（G4）、平台用户个人评分在线预测（G5）、预测历史（G6）。
3. 管理员后台、现有 API、数据库结构、推荐算法、Worker、历史实验资产在阶段 A **零改动**；接下来请确认阶段 B 启动及上述缺口的最小后端方案取舍后再继续。
