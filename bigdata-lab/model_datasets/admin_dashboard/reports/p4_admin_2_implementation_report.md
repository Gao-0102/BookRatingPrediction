# P4-Admin-2 管理员端只读统计 API 实施报告

| 项目 | 内容 |
|---|---|
| 阶段 | P4-Admin-2（管理员端实施计划阶段 A2） |
| 日期 | 2026-12-31 |
| 依据 | `admin_api_design.md` v2（含 v2.1 修订）§0–§5；实施计划阶段 A 验收标准 |
| 前置 | P4-Admin-1（role 列 + require_admin + /admin 前端框架，commit e74c295）已交付 |
| 结论 | **完成，停止等人工验收。** 15 个端点全部实现并测试通过；未进入阶段 B（前端图表） |

## 1. 交付物

| 文件 | 说明 |
|---|---|
| `bigdata-lab/app/admin_api.py` | 15 个只读统计端点（全部 SELECT，无任何写语句）+ 保留 P4-Admin-1 bootstrap 端点 |
| `bigdata-lab/model_datasets/admin_dashboard/scripts/gen_eval_assets.py` | 评估资产摘要生成脚本（§4.4 方案 B），20/20 模型提取成功、源文件 22 条路径全部命中并记录 sha256 |
| `bigdata-lab/model_datasets/admin_dashboard/assets/eval_summaries.json` | 评估资产摘要（API 唯一评估数据源；schema 1.0.0；含 static 口径：stage4_ncf_audit / stage5_lightgcn_graph） |
| `bigdata-lab/model_datasets/admin_dashboard/tests/test_p4_admin_2.py` | 117 项测试（权限 3 场景 × 15 端点 + 口径断言 + 脱敏 + 参数校验 + 性能 P95 + 只读源码审计） |
| `bigdata-lab/model_datasets/admin_dashboard/tests/smoke_p4_admin_2.py` | 冒烟脚本（临时管理员调全部端点后清理） |

## 2. 15 端点实现状态与实测性能

| 端点 | 状态 | P95（20 次实测） | 备注 |
|---|---|---|---|
| GET /api/admin/overview | ✅ | 0.574s | 五状态全展示 + 成功率公式 + worker_activity 无 alive 字段 |
| GET /api/admin/data/pipeline | ✅ | 0.836s | etl_metrics 分组 + C4 三口径并列 + C5 语义覆盖（GAP-3 引用资产） |
| GET /api/admin/data/rating-distribution | ✅ | 0.210s | 与 bx_ratings_clean 总量核对一致 |
| GET /api/admin/behavior/type-distribution | ✅ | 0.101s | 五统计对象严格区分（§4.2） |
| GET /api/admin/behavior/daily-trend | ✅ | 0.102s | event_time/received_at 可切；非法参数 400；晚到回填注明 |
| GET /api/admin/interest-overview | ✅ | 0.106s | v2.1 全局聚合版（无 PID 参数）；profile_status 全 NULL→空态注明 |
| GET /api/admin/models/eval-summary | ✅ | 0.098s | 资产摘要读入；sha256 仅前 12 位 |
| GET /api/admin/models/dynamic-eval | ✅ | 0.077s | Hit@20 0.1467 vs 热门 0.30（v2 口径），verdict.pass=false 如实 |
| GET /api/admin/models/registry | ✅ | 0.105s | 20 行；脱敏（无磁盘路径，哈希前 12 位）+ 事件流 |
| GET /api/admin/rec/coverage | ✅ | **0.076s（缓存）** | 见 §3 缓存方案；popularity 组 distinct_books=20 / users=47,020 |
| GET /api/admin/rec/source-composition | ✅ | 1.386s | 条目级 personalized 扫描（最慢端点，仍在预算内） |
| GET /api/admin/system/task-status | ✅ | 0.156s | 五状态 + other 归并 |
| GET /api/admin/system/task-latency | ✅ | 0.157s | success/merged 与 failed 分离（见 §4 实测发现） |
| GET /api/admin/system/worker-throughput | ✅ | 0.112s | hour/day 粒度；merged 计入吞吐注明 |
| GET /api/admin/system/task-failures | ✅ | 0.101s | payload_json 原文不返回；error 服务端二次截断 ≤200 |

## 3. 性能补救：coverage 端点 60s 内存缓存（§4.9 允许方案）

- **实测**：LEFT JOIN 全表聚合 14.4s（远超 P95≤2s）；改用 `idx_item_source` 前缀过滤的单组扫描后，单组仍 1.5–2.5s（popularity 940,400 行 / semantic_p2 706,120 行），三组合计仍超标。
- **实施**：设计文档 §4.9 允许的「60s 内存缓存」——进程内缓存 + 模块加载时后台预热 + 过期后 stale-while-revalidate（立即返回旧值、后台重算），响应携带 `computed_at` 与缓存说明。
- **实测结果**：预热后 P95 = 0.076s（20 连续请求）。未建新表、未加索引、未改 Worker。

## 4. 实测发现并如实修正的设计偏差

1. **failed 任务 sent_at 为 NULL**：设计 §4.7 预设「failed 的 sent_at = 最后尝试时刻」，实测 2 条 failed 行 sent_at 均为 NULL（Worker 最终失败未写该列）。实现按 payload 内 `failed_at` 兜底计算耗时，响应注明。
2. **登记路径相对根不统一**：19 条以 `项目代码/` 开头、rec.semantic_dynamic 以 `model_datasets/` 开头（§4.4 预警命中）。按方案 B 在生成脚本侧确定性双根解析（命中根写入资产文件供审计），API 层零路径拼接。
3. **payload failed_at 格式**：空格分隔（`2026-12-30 08:24:19.655942`）而非 ISO T 格式，解析器已兼容。
4. **task-failures error 文本可能含 `user_id` 字样**（Worker 错误消息提及列名）——属错误消息本身，非 payload 泄漏；脱敏断言按「不返回 payload 原文/参数键值对」口径收紧。

## 5. 测试结果汇总

| 套件 | 结果 | 条件 |
|---|---|---|
| test_p4_admin_2.py | **117/117** | 含权限 3 场景 × 15 端点、口径对照 DB 直查、脱敏、400 参数校验、P95≤2s、源码只读审计（无 INSERT/UPDATE/DELETE/CREATE/DROP/ALTER、无 commit 调用） |
| test_p4_admin_1.py | 18/18 | bootstrap 端点保留（契约兼容，statistics_implemented=true） |
| test_p4_5.py | 44/44 | 回归前 `docker stop worker-1`（执行约定） |
| test_p4_5_1.py | 38/38 | 同上；跑完已恢复 Worker |
| test_p4_6_e2e.py（API） | 19/19 | Worker 运行中 |
| test_p4_7_e2e.py（API） | 41/41 | Worker 运行中 |
| test_p4_7_asset_audit.py | OVERALL: OK | P4-3 批次 / 旧 12 表 / P1–P3 哈希 / checkpoint 哈希全部 unchanged |
| UI E2E（P4-6 11 项 / P4-7 13 项 / Admin-1 14 项） | 本阶段未重跑 | 前端零改动（本阶段纯后端），API 层回归已覆盖 |

测试隔离账号 0 残留（两个测试用户及关联会话/审计记录已按 FK 顺序清理；未提升任何真实用户）。

## 6. 口径与安全要点（与设计文档逐条对应）

- 成功率 = success/(success+failed)，merged/pending/processing 不入分母，五状态分别展示，`rate_note` 内嵌公式；
- Worker 只返回可证实事实（last_sent_at / last_success_at / 最近 5 条结果），无 alive 布尔；
- 评估资产：固定文件名 + `Path.resolve()` 白名单前缀校验，无客户端路径参数；缺失 404 / 解析失败 502，绝不解释为 0；
- GAP-6：图书覆盖率比率与 orphan_count 返回 null + 缺口说明，只给 distinct_books 绝对值（popularity=20 本身即热门集中度证据）；
- GAP-5：行为/兴趣数值标注「含验收测试流量」；
- C4 三口径并列（实时库口径 + NCF audit + LightGCN 图空间），注明不可合成单一密度；
- registry 输出无任何磁盘路径，哈希前 12 位。

## 7. 已知限制与后续

- coverage 缓存 60s：数据时点以 `computed_at` 为准；多 Worker/api 副本部署时缓存不共享（当前单实例无影响）；
- C5 feat_books 内向量覆盖不可算（GAP-3，无映射表）；profile_status 字段未被写入（空态展示）；
- 阶段 C（P1 图表 C4/C5/C12/C16/C17）与阶段 B（12 张 P0 图表前端）待新任务书启动。

## 8. 验收标准对照（实施计划阶段 A2）

| 标准 | 结果 |
|---|---|
| 15 个只读端点实现 | ✅ 15/15 |
| 负向测试 401/403/200 三场景 | ✅ 每端点全覆盖 |
| admin_api.py 无写语句 | ✅ 源码正则审计通过 |
| 历史回归（P4-5/5.1/6/7） | ✅ 44/38/19/41 全过 + 资产审计 OK |
| 性能 P95 ≤ 2s | ✅ 15 端点全过（coverage 走缓存，已记录方案） |
| 评估文件安全（§4.4） | ✅ 方案 B 资产 + 白名单校验 + 404/502/422 语义 |

**停止：等待人工验收，未进入阶段 B。**
