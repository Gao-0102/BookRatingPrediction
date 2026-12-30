# P4-6 实施报告：Vue 前端接入、用户认证与真实行为交互

日期：2026-12-30 ｜ 状态：已完成，停止等待人工验收（不进入 P4-7）

## 一、交付概览

按任务书五个部分全部落地：用户认证与身份隔离、Vue 功能接入、推荐更新体验、
Worker 服务化、前后端联调。测试全绿：

| 测试集 | 结果 | 说明 |
|---|---|---|
| API 端到端（任务书 18 项流程） | **19/19** | `p4_6/test_p4_6_e2e.py`，含重复收藏幂等、改评分撤销、merged 追溯 |
| 浏览器 UI 端到端 | **11/11** | `bigdata-lab/web/test_p4_6_ui.cjs`（playwright-core + 本机 Chrome headless），真实注册/登录/搜索/评分/收藏/推荐/登出 |
| P4-5 回归（含 P4-4 26 项、P4-3 批次、旧 12 表、P1–P3 哈希） | **44/44** | A9 改为会话身份发事件（+1 断言），A9b 语义更新为 401（身份隔离收紧） |
| P4-5.1 专项 | **38/38** | 状态型/并发/merged/负向兴趣 |
| P4-5.1 指标单元 | **10/10** | Precision@20 分母锚定 |

历史资产保护：P4-3 两批次行数/状态零变化（940,400 / 706,120）、旧 12 表快照
diff=[]、P1–P3 四个关键文件哈希 unchanged、模型登记表未动（动态模型仍
registered / online_usable=0）。

## 二、登录认证机制

- **口令**：PBKDF2-HMAC-SHA256（stdlib，无新依赖），16 字节独立盐、210,000 次
  迭代，存 `t_platform_user.password_hash`（algo$iter$salt$hash 复合串）；
  登录用 `hmac.compare_digest` 常量时间比较；用户不存在与密码错误统一提示。
- **会话**：服务端会话表 `t_platform_session`（新迁移 004）；Cookie 令牌
  `secrets.token_urlsafe(32)`，DB 只存 SHA-256 哈希；Cookie 属性
  HttpOnly + SameSite=Lax（本地 HTTP 部署，secure=False，HTTPS 环境应开启）；
  TTL 由 `SESSION_TTL_HOURS` 环境变量配置（默认 24h）；登出吊销（revoked_at）。
- **接口**：`POST /api/auth/register | login | logout`、`GET /api/auth/me`；
  注册即登录；重名 409；未登录/失效统一 401。

## 三、用户身份隔离（本阶段重点）

1. `platform_user_id` 行为事件：**身份只能来自会话**，客户端传入的 user_id
   仅作一致性校验（不一致 403）；未登录 401。前端从不传/存用户 ID。
2. 兴趣查询：平台用户只能查本人（他人 403）；bx_user_id 需内部令牌。
3. `bx_user_id`（BX 历史用户）：仅限可信内部流程——请求须携带
   `X-Internal-Token` 与 `.env` 的 `INTERNAL_API_TOKEN` 匹配，否则 403
   （E2E 第 18 项验证普通用户无法伪造 BX 身份）。令牌未配置时为本地遗留模式
   （兼容 P4-5 内部测试），`.env.example` 明确生产必须配置。
4. 内部测试身份显式区分：`test_p4_5.py` / `test_p4_5_1.py` 的 HTTP 助手统一
   增加 X-Internal-Token 头（内部身份），测试逻辑零改动；`test_p4_5.py` 的
   A9 改为真实会话流程（注册→会话发事件），并新增 A9.session_register_ok。

## 四、数据库变更（独立幂等迁移）

`p4_5/migrations/004_auth_password_session.py`（复跑验证零副作用）：
- `t_platform_user` 增列 `password_hash` / `password_algo`（可空，存量 1 行不动）；
- 新表 `t_platform_session`（会话哈希主键、过期/吊销时间）。

## 五、Vue 前端（复用现有 8 页 Tab 结构，未重搭项目）

- `src/store/auth.js`：认证状态单例 + `postEvent` 助手（每次逻辑行为生成
  UUID event_id，网络重试复用同一 ID，靠后端 event_id 幂等防重复业务行为）。
- `AuthView.vue`（新）：登录/注册表单、前端校验（用户名格式/密码长度/两次
  一致）、失败提示、成功跳转。
- `App.vue`：topbar 用户名/退出登录；未登录显示「登录 / 注册」Tab；登出后
  受保护行为区隐藏并提示登录。
- `BooksView.vue`：搜索提交后上报 search 事件（徽标显示任务号）；打开详情
  上报 view 事件；行为区提供 1–10 评分提交与收藏/取消收藏（状态徽标来自
  后端 `/api/me/book-state`，不本地模拟权重）。
- `RecommendView.vue`：新增「我的动态推荐」区——排名/书名/作者/相似度/
  理由文本/**来源徽标**（`semantic_interest` 语义兴趣 vs `popular_fallback`
  热门回退，不伪装个性化）；批次/模型信息；行为触发的任务状态 4 秒轮询，
  pending/processing/merged（含最终任务追溯）/success/failed 如实展示；
  「感兴趣」按钮上报 click_recommendation。保留 BX 历史用户离线演示区。

## 六、Worker 服务化

- 新增 compose 服务 `worker`（profile web）：镜像 `bdprac-worker:1-v1`
  （`docker/worker/Dockerfile`：runtime 基础 + numpy；pymysql 基础镜像已有），
  `restart: unless-stopped`、mem 1g / cpu 1（不影响 MySQL/API 资源配额）。
- 只读挂载 `../项目代码`、`./data`、`./.env`（按仓库布局推导路径），
  日志写命名卷 `worker_logs:/wd/worker.log`，stdout 同步输出（docker logs 可查）。
- 与 API 完全独立：API 不加载模型/不引入 torch；Outbox 机制不变。
- 为让脚本在容器内连库，`p4_3_common.connect` 增加 `MYSQL_HOST/MYSQL_PORT`
  环境变量回退（缺省 127.0.0.1:13316，宿主机行为零变化；该文件不在 P1–P3
  哈希清单内）。

## 七、顺手修复的阶段 8 遗留 bug

`GET /api/books` 的 `WHERE %s='' OR ...` 写法在 kw 传值时 `''=''` 恒真，
**搜索过滤从未生效**（一直返回全库 27 万条）。改为按关键词动态拼接参数化
WHERE，kw=Harry 从 270,930 → 834 条全相关。另在图书详情响应补充
`bx_book_id`（isbn 冲突取最小 bid，与 events_api 同规则），供行为事件使用。

## 八、修改文件清单

- 迁移：`p4_5/migrations/004_auth_password_session.py`
- 后端：`app/auth_api.py`（新）、`app/events_api.py`（身份裁决 + /api/me/*）、
  `app/api.py`（auth 路由挂载、books 修复、bx_book_id）、`app/recommendations.py`（未改）
- 部署：`compose.yaml`（api 注入令牌/TTL、新增 worker 服务与卷）、
  `compose.host.yaml`（worker 镜像钉版）、`docker/worker/Dockerfile`（新）、
  `.env.example`（INTERNAL_API_TOKEN/SESSION_TTL_HOURS 说明）
- 前端：`src/store/auth.js`（新）、`src/components/AuthView.vue`（新）、
  `App.vue` / `BooksView.vue` / `RecommendView.vue`
- Worker：`p4_3/p4_3_common.py`（连接参数环境变量回退）
- 测试：`p4_6/test_p4_6_e2e.py`（新）、`web/test_p4_6_ui.cjs`（新）、
  `test_p4_5.py`（A9/A9b 会话化 + cleanup 补 t_user_book_state）、
  `test_p4_5_1.py`（仅内部令牌头）

## 九、端到端联调结果（18 项全过，两次独立复跑）

注册→登录→图书列表→搜索（+事件）→详情→view→收藏→**重复收藏不累计
（权重 1.8 不变）**→取消收藏（回到 0.3）→评分 9（1.1）→**改评 2（撤销
+0.8、应用 -0.6 → -0.3，负向生效）**→任务 pending→**Worker 容器自动处理
success**→最新批次 20 条→reason_code/reason_text 真实展示→登出后行为 401→
伪造 user_id 403→伪造 BX 身份 403。

## 十、测试数据与纪律

全部使用隔离测试账号（p46e2e/p46ui/p46dbg/p46smk 系列会话用户 + BX 测试
用户事件），联调完成后已按 FK 顺序清理（验证各表 0 残留）。真实用户历史、
P4-3 批次、旧 12 表零触碰。

## 十一、遗留问题

1. Cookie `secure=False`：本地 HTTP 部署合理，公网 HTTPS 部署需改 True（代码
   注释已标注）。
2. `INTERNAL_API_TOKEN` 未配置时为遗留模式（bx_user_id 免令牌）——保证
   P4-5/P4-5.1 内部测试无改动运行；生产/多人环境必须在 .env 配置。
3. 会话无自动续期：TTL 到期需重新登录（有意为之，简单可控）。
4. 动态语义推荐离线仍低于热门基线（P4-5.1 结论不变），线上回退/融合策略
   留待后续阶段。
