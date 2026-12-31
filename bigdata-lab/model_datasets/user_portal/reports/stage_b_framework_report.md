# 用户端整体重构 · 阶段 B 实施报告：用户端基础框架与视觉重构

- 实施时点：2026-12-31
- 基线提交：`b215588`（阶段 A 报告）
- 范围：仅普通用户端前端（Vue 组件 / 路由 / 样式）。**未修改后端 API、数据库结构、Worker、推荐算法、模型资产、管理员后台页面与统计接口**；未升级前端依赖；未执行任何 `docker compose down -v`。
- 结论：阶段 B 完成统一用户端布局 `UserLayout`、Hash 路由信息架构、首页（未登录 / 已登录两态，全部真实 API）、登录注册页、个人中心、统一组件库与 7 个页面框架壳；管理员 `/admin/*` 登录跳转、权限与页面回归全部通过；阶段 B UI 测试 35/35 通过。

## 1. 信息架构与路由（Hash 模式，沿用 vue-router@4.5）

| 路由 | 页面 | 阶段 B 状态 | 数据来源 / 说明 |
|---|---|---|---|
| `/` | 首页 Home | ✅ 已实现 | 公开：`/api/summary`、`/api/books?page=1&size=8`；登录：`/api/me/interest`、`/api/me/recommendations?top_k=3` |
| `/library` | 图书库 Library | 框架页（阶段 C） | 接收首页搜索带入的 `?kw=`，如实说明阶段 C 接入 `/api/books` |
| `/books/:isbn` | 图书详情 | 框架页（阶段 C） | 展示图书标识，如实说明阶段 C 接入详情与行为 |
| `/predict` → `/predict/reputation`、`/predict/personal` | 智能预测（两个独立模块） | 框架页（阶段 E） | 如实说明 G4 / G5 能力边界，不生成任何假预测分 |
| `/recommend` | 为我推荐 | 框架页（阶段 D） | 如实说明真实接口与计划；首页已展示真实推荐摘要 |
| `/my-books` | 我的书架 | 框架页（阶段 E） | 如实说明 G2 列表接口缺口，不展示模拟数据 |
| `/profile` | 个人中心 | ✅ 已实现 | `/api/auth/me` 会话信息 + 退出登录 + 入口链接；不展示敏感字段 |
| `/onboarding` | 首次兴趣引导 | 框架页（阶段 D，依赖 G1） | 如实说明不使用 localStorage 伪造持久化 |
| `/login`、`/register` | 登录 / 注册 | ✅ 已实现 | 复用现有 `/api/auth/*` 与 HttpOnly Cookie；登录成功管理员 → `/admin/overview`，普通用户 → `/` |
| `/admin/*` | 管理员后台 | **完全不变** | `AdminLayout` 5 页面、路由与统计 API 未改动 |

顶部导航：品牌 BookWise + 首页 / 图书库 / 智能预测 / 为我推荐 / 我的书架；右侧未登录显示「登录 / 注册」，已登录显示昵称（→ 个人中心）、管理员额外显示「管理端」、退出登录。移动端导航折行并可横向滚动，页面无横向溢出。

## 2. 修改 / 新增文件清单

| 文件 | 类型 | 说明 |
|---|---|---|
| `web/src/user/UserLayout.vue` | 新增 | 统一用户端布局（顶部导航 / 用户区 / 页脚 / 主题变量 / 响应式） |
| `web/src/user/HomeView.vue` | 新增 | 首页：未登录（hero、搜索、统计、功能介绍、真实热门书目）与已登录（欢迎、推荐摘要、兴趣状态、智能预测入口、最近活动缺口、真实热门书目） |
| `web/src/user/LoginView.vue` | 新增 | 登录 / 注册页（双路由复用；错误反馈、管理员分流、已登录提示与切换账号） |
| `web/src/user/ProfileView.vue` | 新增 | 个人中心（真实账号信息、入口链接、退出登录、敏感信息不展示说明） |
| `web/src/user/StageShell.vue` | 新增 | 阶段 B 框架页通用壳（真实接口、后续接入内容、能力边界） |
| `web/src/user/LibraryView.vue`、`BookDetailView.vue` | 新增 | 图书库 / 图书详情框架页（带入查询关键词 / ISBN） |
| `web/src/user/format.js` | 新增 | 展示层格式化（均分、计数）与推荐来源 / 事件中文映射 |
| `web/src/user/components/BookCover.vue` | 新增 | 排版占位封面（基于书名 / ISBN 确定性配色，aria-label 标注暂无封面数据，不伪造图片） |
| `web/src/user/components/BookCard.vue` | 新增 | 统一图书卡片（封面、书名、作者、均分、评分人数、出版年、来源标签） |
| `web/src/user/components/SearchBox.vue` | 新增 | 统一搜索框（提交跳转 `/library?kw=`） |
| `web/src/user/components/StateBlock.vue` | 新增 | 统一状态块（loading / empty / error / gap / unauth，支持重试） |
| `web/src/user/components/SourceTag.vue` | 新增 | 来源标签（Book-Crossing 书目 / Open Library 富化 / 平台行为数据） |
| `web/src/App.vue` | 修改 | 改为根 `<router-view />`；保留原有全局样式以兼容管理员后台 |
| `web/src/router.js` | 修改 | 新增用户端路由树与登录 / 注册路由；`/admin/*` 保持原样；补充 `document.title` |
| `web/index.html` | 修改 | 标题更新为 `BookWise · 开放图书评分预测与个性化推荐系统` |
| `web/test_user_portal_stage_b_ui.cjs` | 新增 | 阶段 B UI 测试（35 项断言） |
| `model_datasets/user_portal/tests/run_stage_b_ui.py` | 新增 | 测试编排：建临时用户 / 管理员 → 运行测试 → 清理至 0 残留 |
| `web/test_p4_admin_1_ui.cjs`、`web/test_p4_admin_3_ui.cjs` | 仅测试适配 | 用户端断言由旧 `.tabs`（≥8）改为新 `.user-nav`（≥5）；权限断言未改 |

## 3. 首页真实数据接入与缺口如实呈现

**未登录首页**
- Hero 标题中的书目总量、统计区三项（清洗书目 270,930 / 显式评分 383,793 / Open Library 富化 2,443）来自 `GET /api/summary` 实时统计；未登录不访问任何个人接口。
- 热门书目网格来自 `GET /api/books?page=1&size=8`（按评分人数降序），书名 / 作者 / 均分 / 评分人数 / 出版年均与 API 一致；卡片带「Book-Crossing 书目」来源标签。
- 搜索入口：提交后跳转 `/#/library?kw=...`（阶段 C 前落框架页并带入关键词）；登录 / 注册 CTA 进入 `/login`、`/register`。

**已登录首页**
- 欢迎语取会话 `display_name || username`。
- 推荐摘要：先读 `GET /api/me/interest`；新用户无任何行为时直接给出空态（说明产生浏览 / 收藏 / 评分 / 搜索后由 Worker 异步生成），不再发无意义的 404 请求；有行为时调用 `GET /api/me/recommendations?top_k=3` 展示真实推荐卡片、排名、来源徽标（语义兴趣推荐 / 热门回退）与理由，并标注批次、模型与版本。
- 我的兴趣状态：展示 `state_version`、`profile_status`、行为计数器（翻译既有 key）与最近搜索；无记录时显示真实空态。
- 智能预测入口：两个独立入口，文案明确「在线推理暂未开放 / 当前模型域不含平台用户」，点击进入对应能力边界说明页。
- 最近活动（最近浏览 / 最近评分与收藏）：后端无列表接口（阶段 A 缺口 **G2**），以醒目的缺口状态块如实说明，不展示任何模拟活动或 localStorage 伪记录。

## 4. 视觉与组件规范

- 暖纸色阅读平台风格：底色 `#f5efe4`、纸面 `#fffdf8`、墨色 `#241f1a`、陶土主强调 `#9a4a31`、鼠尾草绿辅助 `#4f6f5e`；标题衬线字体栈（Georgia / Noto Serif SC / Songti SC），正文系统无衬线。
- 统一组件：`BookCover`（排版封面）、`BookCard`、`SearchBox`、`StateBlock`（loading / empty / error / gap / unauth）、`SourceTag`。
- 所有页面具备加载 / 空 / 错（可重试）/ 未登录 / 缺口状态；未新增 ECharts 装饰图表。
- 桌面端优先，390×844 移动端验证无横向溢出、导航与搜索可用。
- 未使用静态数组、随机数、硬编码推荐或本地持久化冒充任何业务数据。

## 5. 测试与验证

| 测试 | 结果 | 说明 |
|---|---|---|
| 阶段 B UI（`run_stage_b_ui.py`） | **35 / 35 通过** | 未登录首页 / 导航 / CTA / 真实书目与 `/api/books` 逐值对照 / 搜索跳转带关键词 / 5 个框架页缺口文案 / 登录错误反馈 / 普通用户登录首页推荐与兴趣空态对照真实 API / G2 缺口 / 真实热门书目 / 个人中心 / 退出刷新无残留 / UI 注册自动登录 / 管理员登录跳转管理端 / 返回用户端「管理端」入口 / 移动端 / 控制台与网络零错误 |
| Admin-3 UI 回归 | 56 / 56 通过 | 管理端页面、权限、图表与用户端新导航均正常 |
| Admin-4 UI 回归 | 35 / 35 通过 | 管理端 P1 图表、C17 空态等正常 |
| Admin-1 UI 回归（anon / user / admin） | 14 / 14 通过（2 + 3 + 9） | 未登录引导、普通用户 403、管理员 5 页面、用户端新导航 |
| 测试账号清理 | 0 残留 | 临时用户 / 管理员及其会话、审计记录全部清理；库内仍仅有既有 1 个管理员 `adm` |

结果文件：`reports/results/stage_b_ui_results.json`；截图：`reports/screenshots/stage_b_01_guest_home.png` ~ `stage_b_06_mobile_home.png`。

## 6. 已知限制与后续阶段边界

1. 图书库、图书详情、智能预测两模块、为我推荐、我的书架、兴趣引导当前为**阶段 B 框架页**，分别在阶段 C / D / E 接入真实交互；页面已明确标注阶段与能力边界，不提供无效按钮或模拟数据。
2. 后端缺口沿用阶段 A 结论：G1（初始偏好持久化）、G2（我的评分 / 收藏 / 浏览列表）、G3（简介 / 封面 / 排序筛选）、G4（书级口碑在线推理）、G5（平台用户个人评分预测）、G6（预测历史）、G7（不感兴趣事件）、G8（bx_book_id → 书目查询）。本阶段未擅自改后端或数据库；G1 / G2 / G4 / G5 / G6 需人工确认最小后端方案后再实施。
3. 旧 P4-6 / P4-7 用户端 UI 测试依赖旧 `.tabs` DOM 与按钮文案，重构后已不适用，将在阶段 F 按新页面重写（仅测试适配，不改变后端断言口径）；管理员 UI 测试已在本次完成最小适配并通过。
4. 旧 Tab 中的「数据大屏 / 回放实时监测 / 模型分析 / BX 历史用户离线推荐演示」不再出现在新主导航（相关后端 API 与旧组件文件保留未删），如需恢复可后续作为「关于 / 实验演示」子页接入。

## 7. 停止点

阶段 B 已完成并部署至 `http://127.0.0.1:18080`（`/#/`），**停止等待人工验收，不进入阶段 C**。验收通过后再启动阶段 C（图书库、独立详情页与评分 / 收藏 / 浏览行为接入），并在进入阶段 D / E 前确认 G1 / G2 等后端缺口取舍。
