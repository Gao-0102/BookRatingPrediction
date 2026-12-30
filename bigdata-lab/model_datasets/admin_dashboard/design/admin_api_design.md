# 管理员端统计 API 设计

> 全部为只读统计接口；统一前缀 `/api/admin/*`；全部挂 `require_admin` 依赖（设计见权限文档）。响应统一含 `generated_at` 字段（数据生成时间）。分页参数 `limit/offset` 默认 100。

## 1. 端点清单

| # | 端点 | 方法 | 服务图表 | 数据源 |
|---|---|---|---|---|
| 1 | /api/admin/overview | GET | C1 | 5 表计数 + outbox 聚合 |
| 2 | /api/admin/data/pipeline | GET | C2、C4、C5 | etl_metrics、bx_*_clean、feat_books |
| 3 | /api/admin/data/rating-distribution | GET | C3 | bx_ratings_clean |
| 4 | /api/admin/behavior/type-distribution | GET | C6 | t_behavior_event、t_user_book_state |
| 5 | /api/admin/behavior/daily-trend | GET | C7、C18 | t_behavior_event |
| 6 | /api/admin/users/{pid}/interest-detail | GET | C8 | t_user_interest、t_user_book_state、t_behavior_event |
| 7 | /api/admin/models/eval-summary | GET | C9 | t_model_registry.metrics_path_json → 评估文件 |
| 8 | /api/admin/models/dynamic-eval | GET | C10 | p4_5_dynamic_eval_v2.json（路径从登记表解析） |
| 9 | /api/admin/models/registry | GET | C11 | t_model_registry、t_model_registry_event |
| 10 | /api/admin/rec/coverage | GET | C12 | t_rec_item、t_rec_batch |
| 11 | /api/admin/rec/source-composition | GET | C13 | t_rec_batch、t_rec_item |
| 12 | /api/admin/system/task-status | GET | C14 | t_event_outbox |
| 13 | /api/admin/system/task-latency | GET | C15 | t_event_outbox |
| 14 | /api/admin/system/worker-throughput | GET | C16 | t_event_outbox |
| 15 | /api/admin/system/task-failures | GET | C17 | t_event_outbox |

## 2. 实现要点

- **新文件** `bigdata-lab/app/admin_api.py`（APIRouter(prefix="/api/admin")），api.py 中 `app.include_router(admin_router, dependencies=[Depends(require_admin)])`——权限在 include 层一次性挂，杜绝漏挂单端点。
- 全部 SQL 为聚合 SELECT；不允许任何 INSERT/UPDATE/DELETE；代码审查项加入「admin_api.py 无写语句」。
- 评估文件读取（#7/#8）路径一律来自 `t_model_registry.metrics_path_json` 或容器内固定挂载路径白名单，**不接受请求参数指定任意路径**。
- 大表聚合（t_rec_item 164 万行）：#10/#11 用 `GROUP BY` + 必要索引（batch_id 已有 MUL 索引）；首版不建缓存，若单接口 >2s 再加 60s 内存缓存（实现计划中列为风险项）。
- 与现有端点关系：/api/rec/models、/api/etl/metrics 等保持不动（公开），admin 版是带权限的增强版，不重构现有接口。

## 3. 响应示例

```json
GET /api/admin/overview
{
  "generated_at": "2026-12-30T15:30:00+08:00",
  "platform_users": 12,
  "bx_books": 270930,
  "behavior_events": {"total": 155, "by_user_type": {"platform_user_id": 82, "bx_user_id": 73}},
  "rec_batches": 52,
  "task_success_rate": 0.96,
  "task_merged_count": 105,
  "worker": {"last_sent_at": "2026-12-30T15:29:41", "alive": true}
}
```

```json
GET /api/admin/rec/source-composition
{
  "generated_at": "...",
  "by_batch": {"dynamic_semantic": 47, "popular_fallback": 3},
  "by_item": {"personalized": 1000, "fallback": 60,
              "fallback_reasons": {"no_effective_semantic_interest": 60}},
  "note": "批次范围限定 recommendation_type='personalized'；热门回退单列，不并入语义个性化"
}
```

## 4. 错误与空态约定

- 无数据聚合返回 `{"value": 0, "empty": true}` 而非 404——前端渲染「暂无数据」占位。
- 评估文件缺失返回 503 + `{"detail": "评估资产文件缺失: <路径>"}`，前端标注「暂不具备数据条件」，不虚构。
- 非管理员访问：403 `{"detail": "admin role required"}`（与现有 401/403 语义对齐）。
