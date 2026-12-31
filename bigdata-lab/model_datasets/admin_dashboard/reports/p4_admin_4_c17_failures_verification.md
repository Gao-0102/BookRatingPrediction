# P4-Admin-4 定向核实报告：C17 两条失败记录

- 核实时点：2026-12-31
- 核实对象：`GET /api/admin/system/task-failures`（C17）返回的 `p45t_fail1`、`p451t_m2broken` 两条 `t_event_outbox.status='failed'` 记录
- 结论：**两条均为 P4-5 / P4-5.1 测试脚本为验证「失败重试」而直接注入的合成失败数据，无业务价值、非有意保留的演示样本；已按测试数据清理规范删除，C17 现为「无失败任务（空结果）」空态。与 P4-7「测试数据零残留」结论不矛盾——P4-7 清理范围明确限定为 7 个 P4-6/P4-7 隔离 E2E 账号，未覆盖 P4-5/P4-5.1 回归测试的 outbox 注入行。**

## 1. 两条记录的事实核实

数据库时区为 UTC；下表同时给出 UTC 与本地（+08）时间。

| 项 | `p45t_fail1` | `p451t_m2broken` |
|---|---|---|
| outbox_id | 1459 | 1514 |
| 创建时间（UTC / 本地） | 2026-12-31 01:01:35.637462 / 09:01:35 | 2026-12-31 01:02:30.328324 / 09:02:30 |
| 来源测试 | `test_p4_5.py` C4「失败重试」（注入缺 `user_id/user_id_type` 的任务） | `test_p4_5_1.py` M1.4「最终任务失败可追溯」（临时把测试用户 `book_weights` 写成非字典类型） |
| 关联行为事件 | `t_behavior_event`：`p45t_fail1`，`user_id=888804`（`bx_user_id`），`event_type=search`，`payload={}`，`processed_status=received` | `t_behavior_event`：`p451t_m2broken`，`user_id=888824`（`bx_user_id`），`event_type=search`，`payload={}`，`processed_status=received` |
| 状态 / 重试 | `failed` / `retry_count=3`，`sent_at=NULL`，`failed_at=01:01:50` | `failed` / `retry_count=3`，`sent_at=NULL`，`failed_at=01:02:35` |
| payload 错误 | `KeyError: 'payload missing user_id/user_id_type'` | `AttributeError: 'str' object has no attribute 'items'` |
| 关联批次 | 无（`rec_p45t_fail1` 在 `t_rec_batch` 0 行，失败任务不产批次） | 无（`rec_p451t_m2broken` 0 行） |
| 清理前 outbox 总量 | 233（success 68 / merged 163 / failed 2） | 同左 |

两条用户号 888804 / 888824 属于 P4-5 / P4-5.1 隔离测试用户（测试脚本固定池 888821–888827 等），事件 payload 为空对象，非真实用户、非真实图书行为。

## 2. 为什么当前仍能被管理员失败任务接口查到

1. **测试数据生命周期**：`test_p4_5.py` 与 `test_p4_5_1.py` 的 `cleanup(cur)` **只在测试 main() 开始时执行**，用于清理上一次运行残留；测试结束时不再清理。因此最后一次回归运行注入的两条 failed 行会留在库中，直到下一次运行同一测试才被清掉。
2. **最后一次运行来源**：结果文件 `p4_5_test_results.json` / `p4_5_1_test_results.json` 的 `generated_at=2026-12-31T00:43Z` 对应 Admin-2 阶段回归（08:43 本地）；当前两条记录的创建时间 01:01–01:02Z（09:01–09:02 本地）对应 **P4-Admin-3 阶段的历史回归**（报告载 `test_p4_5.py` 44/44、`test_p4_5_1.py` 38/38），即 C4 与 M1.4 在本次回归末尾重新注入并遗留。
3. **接口口径**：`admin_api.py` 的 `/system/task-failures` 查询为 `SELECT ... FROM t_event_outbox WHERE status='failed' ORDER BY sent_at DESC LIMIT 100`，按 `status='failed'` 全量统计，没有按 `event_id` 前缀、测试标记或时间范围排除测试数据，因此这两条必然出现在 C17 错误分类与明细中（`AttributeError: 1`、`KeyError: 1`）。

## 3. 与 P4-7「测试数据零残留」结论的关系

- P4-7 最终验收报告 §七原文：清理的是 `p46e2e*/p47e2e*/p47ui*/p47dbout*/p46ui*` **共 7 个隔离测试账号及其事件、兴趣、会话、批次**至 0 残留，并明确写明「**P4-5 隔离用户 888801-888805（设计保留）未触碰**」。
- 因此就 P4-7 自身声明范围而言**不存在矛盾**：它从未宣称清理 P4-5/P4-5.1 回归脚本产生的测试事件与 outbox；且当前两条记录的创建时间在 P4-7 最终验收（2026-12-30）之后，是后续阶段回归重跑再次产生的。
- 但从「管理员端只应展示真实业务数据」的实质口径看，这两条测试注入确实是残留：P4-7 的「零残留」不能等同于「库内无任何测试注入行」。管理员端数据缺口报告 GAP-5 此前已记录该 2 条 failed 为 P4-5.1 测试注入、当时按「保留审计痕迹」未删；本次核实确认其无演示用途，故按测试清理规范删除，使现状与 P4-7 的零残留精神一致。

## 4. 处置与验证

- **判定**：两条记录均为测试脚本构造的非法/异常输入（空 payload、人为破坏 `top_interest_json` 类型），只为触发 Worker 重试 3 次后进入 `failed`；不代表任何真实故障，也没有设计文档要求将其作为演示样本保留。
- **清理**：事务内按 FK 顺序删除 `t_event_outbox` 中 `p45t_fail1`、`p451t_m2broken`（2 行）→ 删除 `t_behavior_event` 中对应父事件（2 行）；与测试脚本 `cleanup` 按 `event_id` 前缀清理的口径一致，仅针对本次核实对象。未改动管理员 API、数据库结构、Worker、推荐算法与历史实验资产；其余 71 条已处理（processed）P4-5/P4-5.1 测试事件/outbox 与 16 个测试批次不在本次核实对象内，未触碰。
- **清理后数据库**：`t_event_outbox` 共 231 行（success 68 / merged 163 / **failed 0**）；目标两条在 outbox 与 behavior_event 均 0 行。
- **C17 接口与页面**：`/system/task-failures` 返回 `failed_total=0`、`error_type_counts=null`、`items=[]`、`empty=true`；管理员「系统运行分析」页 C17 显示「无失败任务（空结果）」，系统页图表数量 4→3（C14/C15/C16），不再渲染 C17 图表。
- **测试适配与结果**（未重跑全系统回归）：
  - `bigdata-lab/web/test_p4_admin_4_ui.cjs`：C17 段改为按实时数据分支——`failed_total=0` 时断言接口空结构与页面空态文案/3 个图表；并用路由拦截的固定响应（仅测试内 mock，不写库）验证 C17 横条数值、明细行数与测试注入说明渲染。另将系统页图表等待数/实例数/失败重试恢复断言改为随 `expectedSystemCharts`（3 或 4）适配。
  - `run_p4_admin_4_ui.py`：**35/35 通过**，临时管理员清理后 `residual=0`、`admin_rows_left=0`。
  - `run_p4_admin_3_ui.py`：**56/56 通过**（C1/C14/C15 等按实时 API 对照，失败数归零后仍一致），临时账号残留 `admin_rows_left=0`。

## 5. 结论与遗留说明

- `p45t_fail1` / `p451t_m2broken` 是测试脚本注入的残留数据，已清理；C17 空态验证通过，相关管理员 UI 测试通过。
- 遗留（不在本次范围）：`test_p4_5.py` / `test_p4_5_1.py` 结束时不自清理，未来回归重跑仍会再次留下这两类 failed 行；已处理测试事件 71 条、测试批次 16 个仍在库中（GAP-5 已记录）。若需根治，应在测试结束时调用 cleanup 或为统计接口增加测试数据过滤，需另立项评审。
