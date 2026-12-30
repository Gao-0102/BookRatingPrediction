# 管理员角色与权限设计（修订版 v2 —— 补充安全边界；仅设计，本阶段不实施）

> v2 修订：按联合修订任务书补充 3.1 实时授权 / 3.2 防自提升 / 3.3 提升脚本安全 / 3.4 私有数据隔离 / 3.5 前端拒绝行为统一。所有对现有代码的描述基于 `app/auth_api.py` 实读（2026-12-30）。

## 1. 现状与结论

- 现有认证：PBKDF2 密码（210k 迭代）+ `t_platform_session`（session_id 存 SHA-256 哈希）+ `require_session_user` 依赖，P4-6/P4-7 已验收，**不重写**。
- `t_platform_user` 无 role 列（9 列实测）。结论：**加一列即可扩展，完全复用现有会话机制**。
- 关键实现事实（实测 `auth_api.py:127-151`）：**`get_session_user` 在每次请求时实时查库**——`SELECT u.platform_user_id, u.username, u.display_name, u.status FROM t_platform_session s JOIN t_platform_user u ...`，且 `status != 'active'` 即视为会话无效。这意味着角色实时化有现成实现路径（见 3.1）。

## 2. 管理员角色设计

### 2.1 数据库（下阶段实施，此处仅 DDL 设计）

```sql
ALTER TABLE t_platform_user
  ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'user';  -- 'user' | 'admin'
```

- 幂等迁移脚本进 `p4` 迁移序列编号顺延；存量 12 个用户默认 'user'。
- **管理员账号产生方式**：不做开放注册。由受控运维脚本提升（见 3.3）。**本阶段不创建管理员账号，不执行提升脚本。**

### 3.1 管理员角色实时授权（补充）

**role 数据来源：每次管理 API 请求实时读数据库当前值，不使用任何缓存。**

实现方式（依托实测的 `get_session_user` 行为）：

1. `get_session_user` 的 SELECT 列表增加 `u.role`（与现有 `u.status` 同一查询、同一 JOIN）。该函数**每次 HTTP 请求都执行**，无进程内缓存——role 的实时性由现有查询模式天然保证。
2. `require_admin` 判断的 role 即此查询返回值：

```python
def require_admin(user = Depends(require_session_user)) -> dict:
    # user["role"] 来自本次请求的实时 DB 查询（get_session_user）
    if user.get("role") != "admin":
        raise HTTPException(403, "admin role required")
    return user
```

3. **明确禁止的等效替代**：
   - ❌ 登录时把 role 写入 JWT/Cookie/前端 store 并在后续请求复用；
   - ❌ 会话表冗余 role 快照列；
   - ❌ 进程内角色缓存（如 functools.lru_cache）。
4. **生效语义（逐条对应任务书要求）**：
   - 不能仅依赖前端 store 缓存角色 → 后端每次查库，前端 role 仅用于菜单渲染；
   - 不能因登录时曾是管理员而永久保留 → 权限判断发生在每个请求，与登录时刻无关；
   - 管理员被降级（UPDATE role='user'）后，**下一次**管理 API 请求即 403——无 TTL、无缓存窗口；
   - 会话吊销/过期语义不变（现有 `revoked_at`/`expires_at` 判断先行）。
5. 现有认证代码的修改范围**仅限**：`get_session_user` 的 SELECT 增加 `u.role` 一列（行为兼容：返回 dict 多一个键）；`/api/auth/me` 响应透传 role。`require_session_user`、register/login/logout 逻辑不动。**本阶段不实施。**

### 3.2 普通用户不能自行提升权限（补充）

实测与设计约束逐条：

| 约束 | 现状事实 | 设计要求 |
|---|---|---|
| 注册接口不接受客户端 role | 实测 `register`（auth_api.py:165-173）仅读取 `username/password/display_name` 三个字段，其余 body 内容被忽略 | 加列后 INSERT 语句**显式写 role='user'**（不依赖 DEFAULT，防止未来重构引入显式列时遗漏）；代码审查项：register 的 INSERT 列清单不含任何客户端可控的 role 来源 |
| 新用户强制 'user' | 同上 | 同上 |
| 个人资料更新不得修改 role | **当前系统不存在任何个人资料更新接口**（29 个端点实测无 PATCH/PUT /me 类端点） | 未来若实现资料更新接口：其 UPDATE 语句白名单列中禁止出现 role/password_hash/password_algo/status；验收含负向测试 |
| 普通用户不能经请求参数/body/其他 API 改 role | 全部现有端点无任何写 t_platform_user 的 UPDATE 语句（除 register INSERT） | 保持；admin_api.py 全部为只读统计（无写语句），不构成提升通道 |
| 提升只能走受控运维 | — | 见 3.3；无 HTTP 提升接口 |

补充横向约束：管理员端统计 API 全部只读，本身不提供任何 UPDATE 通道；若未来管理员端增加用户管理功能（如停用账号），必须独立任务书评审，不得夹带。

### 3.3 管理员账号提升脚本安全（补充：promote_admin.py 设计约束）

| # | 约束 | 设计 |
|---|---|---|
| 1 | 只提升已存在用户 | 先 `SELECT ... WHERE username=%s`；不存在则报错退出，**不 INSERT、不自动创建账号** |
| 2 | 用户名精确匹配唯一 | 精确等值匹配（非 LIKE/模糊）；命中 0 或 >1（username 有 UNI 索引，理论不出现 >1，仍防御性检查）均拒绝执行 |
| 3 | 交互确认 | 无 `--yes`/`-y` 非交互参数；执行前打印目标信息并要求键入目标用户名原文确认（防误操作） |
| 4 | 操作前显示目标与现状 | 打印：platform_user_id、username、display_name、status、**当前 role**、账号创建时间 |
| 5 | 记录提升操作与时间 | 写入操作记录（设计选项：a) 复用 `t_model_registry_event` 模式新建 `t_admin_audit_log`（admin_action/promote_admin/target/detail_json/created_at）；b) 首版最小方案：脚本输出结构化日志行写入容器日志 + UPDATE 同事务内写 t_admin_audit_log。**推荐 a**，与 2.6 审计预留一致）。记录内容：目标用户、旧 role、新 role、执行时间、执行者（脚本运行身份），**不含任何密码字段** |
| 6 | 不泄露密码 | 脚本**不接受也不需要密码参数**（仅按 username 定位）；日志/输出/异常信息不含 password_hash；连接凭据经 `.env` 环境变量注入（与项目现有 `db_connect.bat` 模式一致），不出现于命令行参数 |
| 7 | 重复提升幂等 | 目标已是 admin 时：打印"该用户已是 admin"并正常退出（exit 0），不重复写审计记录（或写一条 no-op 记录，实现时二选一并在报告中注明）；降级操作（如有）单独子命令，同样交互确认 |
| 8 | 无 HTTP 接口 | 脚本仅限容器/宿主机运维执行；**不提供任何触发提升的 HTTP 端点**；`/api/admin/*` 15 个统计端点全部只读 |

脚本形态：`bigdata-lab/scripts/promote_admin.py`（与 db_connect.bat 同目录），在 workspace/api 容器内执行（DB 网络可达）。**本阶段不创建脚本文件、不执行。**

### 3.4 管理员与普通用户私有数据隔离（补充，修订 v1 的"管理员访问普通用户私有接口正常"表述）

**v2 明确原则：admin 角色提升的是"看统计"的权限，不是"看任何人私有数据"的权限。**

1. **管理员可使用普通用户公共功能**（图书搜索、公开推荐、公开统计——这些本就无鉴权）。
2. **管理员访问自己的私有数据**（/api/me/interest、/api/me/recommendations、自己的 book-state）：遵循与普通用户完全相同的数据权限，admin 身份不改变这些接口的返回范围。
3. **admin 不自动获得读取其他用户私有数据的权限**：现有 `/api/users/{user_id}/interest` 等按 ID 查询的接口保持其现有鉴权语义（该类接口属内部令牌/测试链路，不向 admin 开放越权读取）。
4. **管理统计 API 最小化原则**：
   - 只返回完成管理分析所需的最少聚合数据；
   - 全部 15 个端点**禁止返回**：password_hash/password_algo、session token（明文或哈希）、Cookie 内容、INTERNAL_API_TOKEN、BX 内部身份映射明细（legacy_bx_user_id 逐用户清单）；
   - `t_platform_session` 仅可聚合统计（如活跃会话数，若未来需要），不返回任何会话行内容。
5. **`/api/admin/users/{pid}/interest-detail` 最小数据范围**（对应 API 设计文档 §4.5）：
   - **返回**：兴趣构成摘要（top_interest_json 中的 book_id + 权重数值，Top-N）、state_version、profile_status、last_event_time、last_recalculated_at、t_user_book_state 有效状态计数（当前收藏数、当前有效评分数）、按 event_type 聚合的事件计数、最近 N 条事件的时间线摘要（event_time/event_type/book_id/state_seq，**不含 payload_json 原文**——payload 可能含搜索关键词等用户原始输入）；
   - **不返回**：密码相关任何字段、会话信息、interest 向量原始数组（仅 Top-N 摘要）、完整 payload_json；
   - **pid 类型与 ID 空间**：pid 必须是 `t_platform_user.platform_user_id`（varchar(64) 主键，平台用户空间）；**接口仅接受平台用户**——传入 bx_user_id 空间的值一律 404，两种身份空间禁止经参数互跨（与 events_api 的 user_id_type 显式区分模式一致）。

### 3.5 前端拒绝行为统一（补充）

| 场景 | 前端行为 |
|---|---|
| 未登录访问 `/admin/*` | vue-router `beforeEach` 重定向登录页，携带 `redirect` 回跳参数，登录成功后回跳原地址 |
| 已登录普通用户访问 `/admin/*` | 显示 403 无权限页面（不显示管理菜单、不泄露管理端功能清单） |
| 已登录管理员 | 正常进入管理员后台 |
| 会话在管理页停留期间过期 | API 返回 401 → 统一拦截器跳转登录页（回跳当前页） |

**边界声明（不变）**：以上仅为体验层。后端 `require_admin` 独立执行每次请求的权限检查（见 3.1 实时授权），curl 直调 `/api/admin/*` 必须被 401/403 拦截——验收标准含全部三个场景的负向测试。前端角色显示来自 `/api/auth/me` 的 role 字段，仅用于导航渲染。

## 4. 与现有资产的关系

- 不修改 P4-6 认证逻辑的既有行为：require_session_user/register/login/logout 语义不变（get_session_user 仅 SELECT 增列）。
- events_api 的 X-Internal-Token 体系与 admin 角色是**两套独立信任域**：管理员角色**不等于**内部令牌持有人——admin 也不能通过 /api/events 伪造 bx_user_id 身份（内部身份链路保持 fail-closed）。管理员看得到统计，但制造不了 BX 身份行为。
- 本阶段无任何代码/DB 变更；上述全部为下阶段实施设计。
