# 管理员角色与权限设计（仅设计，本阶段不实施）

## 1. 现状与结论

- 现有认证：PBKDF2 密码 + `t_platform_session` 哈希会话 + `require_session_user` 依赖，P4-6/P4-7 已验收，**不重写**。
- `t_platform_user` 无 role 列（9 列实测）。结论：**加一列即可扩展，完全复用现有会话机制**。

## 2. 管理员角色设计

### 2.1 数据库（下阶段实施，此处仅 DDL 设计）

```sql
ALTER TABLE t_platform_user
  ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'user';  -- 'user' | 'admin'
```

- 幂等迁移脚本进 `p4` 迁移序列编号顺延；存量 12 个用户默认 'user'。
- **管理员账号产生方式**：不做开放注册。由运维在容器内执行受控提升脚本（`python scripts/promote_admin.py --username X`，交互确认），或首次部署时 SQL 显式 UPDATE 指定用户。**本阶段不创建任何账号。**

### 2.2 后端权限依赖（最终安全边界）

```python
def require_admin(user = Depends(require_session_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "admin role required")
    return user
```

- 挂载方式：`app.include_router(admin_router, dependencies=[Depends(require_admin)])`——路由组级统一挂载，单端点漏挂不可能。
- `/api/auth/me` 响应增加 `role` 字段（前端导航需要；此字段本身无敏感性）。

### 2.3 管理员登录入口

- **复用同一登录接口与 Cookie**（不设独立登录端点）：登录后 `/api/auth/me` 返回 role=admin，前端据此放行 `/admin` 路由并显示管理员导航。
- 理由：单一会话体系减少攻击面；管理员与普通用户在认证层无差别，差别只在授权层。
- URL `/admin` 直接访问：未登录→重定向登录页（登录后回跳）；已登录非 admin→403 页（不暴露「管理员端存在」之外的任何信息）。

### 2.4 前端路由权限（体验层，非边界）

- vue-router `beforeEach`：进入 `/admin/*` 前检查 store.role，非 admin 跳首页。
- Tab/侧边栏按 role 条件渲染。
- **明确声明**：前端隐藏仅为体验，curl 直调 `/api/admin/*` 必须被 403 拦截——验收标准含此负向测试。

### 2.5 拒绝策略

| 场景 | 行为 |
|---|---|
| 未登录访问 admin API | 401（现有 require_session_user 语义） |
| 普通用户访问 admin API | 403 admin role required |
| 会话过期/吊销 | 401（现有 expires_at/revoked_at 逻辑） |
| 管理员访问普通用户私有接口 | 正常（admin 也是 user，不降权） |

### 2.6 管理员操作审计建议

- 首版 admin 端**纯只读**（15 个统计 GET），无写操作 → 无需新审计表；现有 t_model_registry_event 已覆盖模型状态审计。
- 未来若增加写操作（如任务重试、账号停用）：新建 `t_admin_audit_log`（admin_user_id/action/target/detail_json/created_at），写入与业务操作同事务；接口返回中携带 audit_id。此为预留设计，列入实施计划的风险外事项。

## 3. 与现有资产的关系

- 不修改 P4-6 认证逻辑的任何既有行为：require_session_user/register/login/logout 语义不变。
- events_api 的 X-Internal-Token 体系与 admin 角色是**两套独立信任域**：管理员角色**不等于**内部令牌持有人——admin 也不能通过 /api/events 伪造 bx_user_id 身份（内部身份链路保持 fail-closed）。这是有意设计：管理员看得到统计，但制造不了 BX 身份行为。
