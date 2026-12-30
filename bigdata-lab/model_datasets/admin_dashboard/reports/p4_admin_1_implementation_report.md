# P4-Admin-1 实施报告：管理员角色权限与后台基础框架

> 日期：2026-12-30 · 状态：已完成，停止等待人工验收
> 测试总计：**32 项新增测试全过**（API 18 + 浏览器 UI 14）+ 历史回归 152 项全过（P4-6 19 / P4-7 41 / P4-5 44 / P4-5.1 38 / 指标 10），零失败。

## 一、修改文件清单

| 文件 | 变更 | 说明 |
|---|---|---|
| `bigdata-lab/model_datasets/admin_dashboard/migrations/001_add_role.py` | 新增 | 幂等迁移：role 列 + 审计表 |
| `bigdata-lab/app/auth_api.py` | 修改 | 会话查询带 role、/me 返回 role、注册显式写 `role='user'`、新增 `require_admin` 依赖 |
| `bigdata-lab/app/admin_api.py` | 新增 | `/api/admin` 路由组（组级挂 require_admin），本阶段仅 `GET /api/admin/bootstrap` 占位端点 |
| `bigdata-lab/app/api.py` | 修改 | 挂载 admin 路由（3 行） |
| `bigdata-lab/scripts/promote_admin.py` | 新增 | 受控提升运维脚本（§3.3 八条约束全落实） |
| `bigdata-lab/web/package.json` | 修改 | 新增 vue-router@4.5.0（唯一新依赖） |
| `bigdata-lab/web/src/router.js` | 新增 | hash 路由，仅注册 /admin 子树 |
| `bigdata-lab/web/src/admin/AdminLayout.vue` | 新增 | 独立布局：侧边导航 + 三态权限视图 |
| `bigdata-lab/web/src/admin/Admin{Overview,Data,Behavior,Models,System}.vue` | 新增 | 5 个空状态页面（标题 + "尚未开放"说明，无虚假图表） |
| `bigdata-lab/web/src/main.js` / `App.vue` | 修改 | 挂载 router；`/#/admin/*` 由独立布局整页接管，普通 Tab 机制零改动 |
| `bigdata-lab/model_datasets/admin_dashboard/tests/test_p4_admin_1.py` | 新增 | API 权限测试 18 项 |
| `bigdata-lab/web/test_p4_admin_1_ui.cjs` | 新增 | 真实浏览器 UI 测试 14 项（Chrome headless 三阶段） |

**未修改**：推荐/行为/Worker 全部业务代码、P4-7 验收报告、评估资产、`.env`、compose。

## 二、数据库变更及回滚方式

**变更 1**：`t_platform_user` 增加 `role VARCHAR(16) NOT NULL DEFAULT 'user'`。
- 已有 12 个用户全部自动落默认值 `user`（无人被提升）；
- 注册接口 INSERT 显式写入 `'user'`，不接受客户端 role 参数（测试验证）；
- **回滚**：`ALTER TABLE t_platform_user DROP COLUMN role;`（无数据依赖，可随时执行）。

**变更 2**：新表 `t_admin_audit_log`（审计：action/target/old_role/new_role/detail_json/executor_note/created_at）。
- **回滚**：`DROP TABLE t_admin_audit_log;`（本阶段仅测试记录，已随测试清理）。

幂等性已实测：迁移脚本连续执行两遍，第二遍输出 `already exists, skip`，role 分布保持 `('user', 12)` 不变。

## 三、管理员身份验证流程

1. 登录/会话完全复用现有 PBKDF2 + HttpOnly Cookie 服务端会话，**认证流程零改动**；
2. `get_session_user` 的 SELECT 增加 `u.role`——该函数每次请求实时查库（实测无缓存层），因此 **role 实时生效**：降级后下一次管理 API 请求立即 403（测试 8 实测通过）；
3. `require_admin` = `require_session_user`（未登录 401）+ role 校验（非 admin 403）；`/api/admin` 路由组级挂载，后续统计端点自动继承；
4. `/api/auth/me` 新增 `role` 字段，前端以此渲染（仅体验层，后端为最终边界）；
5. admin 与 `INTERNAL_API_TOKEN`（BX 内部身份信任域）完全独立：admin_api 不使用、不接受 X-Internal-Token。

**与设计文档的差异报告（任务书 §2 要求）**：
- 设计文档建议 vue-router 用 `/admin` 路径；实施采用 `createWebHashHistory`（`/#/admin/...`）——nginx SPA fallback 虽已就绪，hash 模式不依赖任何服务器行为、URL 可直达可收藏，其余设计（仅 /admin 子树挂路由、普通页面零迁移）完全按审查通过的设计执行。
- 设计文档 §3.3 预告的"提升脚本"本阶段任务书明确要求实现，已交付（设计文档原写"本阶段不创建脚本文件"已被本任务书覆盖）。

## 四、前端路由和页面结构

```
/#/admin           → 重定向 /admin/overview
├── /admin/overview  管理总览
├── /admin/data      数据分析
├── /admin/behavior  用户行为分析
├── /admin/models    推荐模型分析
└── /admin/system    系统运行分析
```

- 独立布局 `AdminLayout`：左侧边导航（5 项 active 高亮）+ 右侧内容区 + 返回用户端/退出登录；
- 三态权限视图：未登录 → "管理员后台需要登录"卡（引导去用户端登录）；已登录非 admin → "403 无权限"卡；admin → 完整后台；
- 5 个页面均为明确标题 + "本模块尚未开放，统计接口将在 P4-Admin-2+ 实施"空态，**无任何虚构数据或图表**；
- 普通用户端 8 个 Tab 完全未动（UI 测试实测 tabs≥8 正常渲染）。

## 五、权限测试结果（18 项 API + 14 项 UI，全过）

| 任务书要求 | 测试 | 结果 |
|---|---|---|
| §8.1 注册后 role=user | 注册 → /me role | PASS |
| §8.2 不能修改自己的 role | 注册体携带 role:"admin" 被忽略（DB 与 /me 双验证）；系统无资料更新接口 | PASS ×3 |
| §8.3 普通用户访问管理接口 403 | GET /api/admin/bootstrap | PASS |
| §8.4 未登录 401 | 同上 | PASS |
| §8.5 管理员能访问基础页面 | promote 后 bootstrap 200；UI 三阶段浏览器实测 | PASS |
| §8.6 降级后下一次请求立即失权 | SQL 降级 → 下一请求 403（实时查库验证） | PASS ×2 |
| 脚本约束 1/7 | 提升不存在用户拒绝；重复提升 already_admin 且审计不重复 | PASS ×2 |
| 脚本约束 5/6 | 审计记录完整（action/old/new_role）；记录中无 password/pbkdf2 字样 | PASS ×2 |
| UI 三态 | anon 登录提示 / user 403 页 / admin 布局+5 页面 | PASS ×14 |

隔离纪律：全部测试账号（`p4adm*`/`p4admui*`）按 FK 顺序清理至 0 残留；**未提升任何真实用户**；未创建默认管理员账号。

## 六、原系统回归测试结果（152 项全过）

| 套件 | 结果 |
|---|---|
| P4-6 E2E（认证/行为/推荐闭环） | 19/19 |
| P4-7 E2E（最终验收全链路） | 41/41 |
| P4-5 回归 | 44/44 |
| P4-5.1 回归（停容器 Worker 执行） | 38/38 |
| P4-5.1 指标测试 | 10/10 |

Worker 已恢复运行（日志正常）；前端/后端/全部 10 容器运行中，前端 200 / API 200。

## 七、已知限制

1. **role 校验仅认 `admin` 单值**：设计文档预留的只读审计员等角色需后续按需扩展；
2. **无管理员登录入口的视觉区分**：管理员与普通用户同入口登录，进入后台需手动访问 `/#/admin`（普通用户端顶栏未加管理入口按钮——本阶段不改普通用户端 UI，可在验收后按需加一行链接）；
3. **降级无脚本**：`promote_admin.py` 仅支持提升；降级（UPDATE role='user'）目前需直接 DBA 操作，如需受控降级子命令可在下一阶段补充；
4. `/api/admin/bootstrap` 为权限链路验证占位端点，P4-Admin-2 实施统计 API 后可移除；
5. UI 权限检查为体验层（`/api/auth/me` 的 role），直接调用 API 仍由后端 401/403 拦截（已实测）。

## 八、是否可以进入下一阶段

**可以。** 权限依赖（`require_admin` 组级挂载）、实时授权、受控提升、审计、前端框架已就绪，P4-Admin-2（15 个只读统计端点）可直接在 `/api/admin` 路由组上实现，前端 5 个空页面可直接接入图表。

按任务书 §10，本阶段到此停止，不实施统计 API、不开发 ECharts 图表，等待人工验收。
