# P4-5.1 定点修复交付报告：动态推荐核心正确性

日期：2026-12-29　|　状态：**已完成，等待人工验收（不进入 P4-6）**
测试结果：**P4-5.1 专项 38/38 + P4-5 回归 43/43（含 P4-4 26 项）+ 指标单元测试 10/10，全部通过**
交付物：`reports/p4_5_1_fix_report.md`（本文件）、`results/p4_5_1_test_results.json`、
`results/p4_5_1_metrics_test_results.json`（10 项）、`results/p4_5_dynamic_eval_v2.json`、
`reports/p4_5_dynamic_eval_report_v2.md`

## 1. 修复的问题（对应任务书五项）

| # | 问题 | 根因 | 修复 |
|---|---|---|---|
| 1 | 收藏/评分按增量累计，不同 event_id 重复累计 | favorite/unfavorite/rating 直接 `weights[book] += delta`，无"当前有效状态" | 状态型更新：新增 `t_user_book_state`，重复收藏/同分评分 no-op，改评分先撤销旧贡献再应用新贡献（修复一） |
| 2 | 并发/乱序兴趣状态不一致 | 种子行用 INSERT IGNORE（持 S 锁）+ FOR UPDATE（X 锁）形成"持 S 等 X"升级死锁；无乱序防护 | 种子改 ODKU 无操作更新（直接 X 锁）；状态事件以服务端接收顺序为权威，event_time 早于最近生效状态时间的迟到旧事件忽略（修复二） |
| 3 | 被合并任务标 success 语义不准 | Worker `claim_tasks` 把旧任务置 'success' | 新增 'merged' 状态（迁移 002），仅在最新任务领取成功后合并旧任务；查询接口沿链追溯最终任务与最终 batch_id（修复三） |
| 4 | 负向兴趣只排除原书不影响排序 | `rank_candidates` 仅用 w>0 权重 | u = L2Normalize(Σ w+·v − λΣ w−·v)，λ 配置参数（--neg-lambda，默认 0.5）；先按最大绝对值缩放再归一化防 float32 溢出（修复四） |
| 5 | Precision@20 疑似 10 倍错 + 基线泄漏 | **v1 代码正确、v1 报告数字错误**（把平均命中 0.21/0.433 写成 2.10/4.33、留出均值 27.26 写成 14.3）；基线热门统计含 300 评估用户的留出目标 | 指标口径写入 JSON 并加一致性断言 + 10 项单元测试；v2 基线剔除全部评估用户的 train_positive 行后重算，结果独立落盘（修复五） |

## 2. 修改文件与数据库迁移

| 文件 | 类型 | 说明 |
|---|---|---|
| `bigdata-lab/app/events_api.py` | 修改 | 状态型兴趣更新（t_user_book_state + 行锁 + 乱序防护）；`_apply_interest` 返回 (version, note)；任务查询端点 merged 链追溯（final_request_id/final_task_status/final_batch_id） |
| `p4/p4_5/recommendation_worker.py` | 修改 | claim_tasks merged 语义（先领取后合并）；rank_candidates 正负双向 + 缩放防溢出 + popular 序可注入；`--neg-lambda` 参数；generation_config/evidence 记录 n_negative_interest_books/neg_lambda |
| `p4/p4_5/evaluate_dynamic.py` | 修改（v2） | 泄漏修正基线（剔除 300 评估用户）、新增 Recall@20、指标定义落盘 + 一致性断言、输出独立 v2 文件；不改 t_model_registry |
| `p4/p4_5/migrations/002_outbox_merged_status.py` | 新增 | t_event_outbox CHECK 枚举加入 'merged'（幂等；已有行零变化，迁移前后 status 分布一致） |
| `p4/p4_5/migrations/003_user_book_state.py` | 新增 | 新表 t_user_book_state（幂等 IF NOT EXISTS，全新增不触碰已有表） |
| `p4/p4_5/test_p4_5_1.py` + `results/p4_5_1_test_results.json` | 新增 | 38 项专项测试（S1 状态 13 / S2 并发 7 / M1 merged 6 / N1 单元 5 / N2 端到端 4 / H 历史资产 3） |
| `p4/p4_5/test_metrics_p4_5_1.py` + `results/p4_5_1_metrics_test_results.json` | 新增 | 10 项指标单元测试（M5b 专门防"平均命中数 10 倍错"复发） |
| `p4/p4_5/test_p4_5.py` | 修改（1 处断言） | C2 期望更新：同用户较早任务状态 merged（含 merged_into）——旧断言编码的是修复三废弃的"伪装 success"语义；其余 42 项未动 |
| `reports/p4_5_dynamic_eval_report_v2.md` | 新增 | v2 评估报告（v1 报告保留为历史记录） |

未修改：P1/P2/P3 全部文件、P4-3 批次数据、旧 12 表、Compose/Dockerfile/requirements、Vue、`recommendations.py` 读取逻辑。

## 3. 收藏/评分状态更新验证（修复一，S1 组 13 项全过）

| 场景 | 结果 |
|---|---|
| 首次收藏 | +1.5 ✓ |
| 不同 event_id 重复收藏 | 权重不变（1.5）✓ |
| unfavorite 撤销 → 重复 unfavorite | 撤销后权重 None；无有效收藏重复取消不产生负累计 ✓ |
| 取消后重新收藏 | 重新 +1.5 ✓ |
| 首评 9 → +0.8；同分重复提交 | 不变 ✓ |
| 评分 9→2（撤销正向）、2→10（撤销负向） | -0.6 → +1.0（旧贡献精确撤销）✓ |
| 状态表一致性 | favorite_active/current_rating 与 book_weights 完全一致 ✓ |
| 迟到旧评分（event_time 更早） | processing_note=`stale_state_ignored`，新状态不被覆盖 ✓ |

## 4. 并发/乱序/事务测试结果（修复二，S2 组 7 项全过）

- **并发重复收藏**（10 线程不同 event_id 同书）：最终权重 1.5，状态 favorite_active=1 ✓
- **并发评分修改**（5×9 与 5×2 交错）：权重与 t_user_book_state.current_rating 恒一致 ✓
- **收藏/取消收藏并发**：状态与权重一致（要么 1.5+active，要么 0+inactive）✓
- **迟到旧评分并发**：保持最新有效评分 ✓
- **重复事件并发提交**（同 event_id 10 线程）：事件表 1 行，state_version 恰 +1 ✓
- **同用户多书并发**：四本书权重全部正确累计 ✓
- **事务回滚后重试**：模拟同事务回滚（事件+兴趣零残留）后重试，恰应用一次 ✓
- **附带发现并修复死锁**：修复过程中并发测试暴露 INSERT IGNORE 种子的 S→X 锁升级死锁
  （InnoDB LATEST DETECTED DEADLOCK 证实两事务均"持 S 等 X"），改 ODKU 后 10 并发全 200。

## 5. merged 任务查询示例（修复三，M1 组 6 项全过）

两任务合并：旧任务 `status='merged'`、`merged_into=rec_p451t_m1b`（不再伪装 success）；
多层合并 m1a→m1b→m1c 链追溯通过；`GET /api/recommendation-tasks/rec_p451t_m1a` 返回：
`task_status=merged, merged_into=rec_p451t_m1b, final_request_id=rec_p451t_m1c,
final_batch_id=<m1c 批次>`。最终任务失败场景（m2a merged→m2broken，重试 3 次进 failed）：
`final_task_status=failed, final_batch_id=null` ✓。合并幂等（Worker 重跑不改写）、
Worker 重启后合并关系保持 ✓。历史 merged_into 的 success 行未做破坏性改写。

## 6. 负向兴趣实际排序对照（修复四，N1 5 项 + N2 4 项全过）

- **实际排序对照（非仅公式）**：对推荐批次中与兴趣书相似度最低的书（20676，sim 0.380）
  打 2 分后，Worker 实际产出的批次与"含负向贡献的离线重算"**逐本一致**
  （online==offline:True，证明生产链路真实使用了负向向量）；
- 相同排除集的因果对照：与被负评书相似的候选组相对无负向基线平均下降
  （受影响书跌出 Top-20，其余候选相对上升 9 位——负向影响的是全局排序而非仅排除）；
- **撤销负向**：评分 2→9 后负向证据清零（n_negative_interest_books=0），批次平均
  target 相似度 **0.159 → 0.439**，与撤销后的兴趣权重重算逐本一致 ✓；
- 取消收藏 + 新评分后向量与批次同步变化 ✓；
- 单元级：仅正向/仅负向/混合排序生效；**近负向书组平均排名下降 1.6 位（对照组 0）**；
  正负完全抵消 → popular_fallback 安全回退 ✓；
- 测试方法学说明：语义目录存在同书不同 ISBN 的近重复向量（sim≈1.0，如 99/1038/2016），
  减去近共线向量数学上不改变排序方向——专项测试选负向书时限定 sim(A1)∈[0.3,0.85]
  的非共线书，使负向信号可观测。

## 7. Precision@20 修复前后（修复五）

**核查结论：v1 评估代码正确，v1 交付报告数字错误**——JSON 实际平均命中 0.21/0.433、
留出均值 27.26，报告误写为 2.10/4.33、14.3（10 倍/口径错）。P@20=平均命中/20 在
v1 中自洽（0.21/20=0.0105 ✓）。

v2（泄漏修正，300 用户确定性可复现，`results/p4_5_dynamic_eval_v2.json`）：

| 指标 | 动态语义 | 热门基线（v2 修正） | 热门基线（v1 原值） |
|---|---|---|---|
| HitRate@20 | 0.1467 | 0.2967 | 0.3000 |
| Precision@20 | 0.0105 | 0.0215 | 0.0217 |
| Recall@20（新增） | 0.0190 | 0.0263 | — |
| MRR@20 | 0.0425 | 0.0870 | 0.0874 |
| 平均命中/用户 | 0.210 | 0.430 | 0.433 |

- **数据泄漏检查结论**：v1 基线热门统计确实包含 300 个评估用户的留出目标
  （无时间戳代理协议下目标混入 train_positive 统计）；v2 剔除全部评估用户的
  交互行后基线小幅下降（Hit 0.3000→0.2967），泄漏存在但幅度小；
  popular fill 同步用修正后热门序，两侧口径一致。
- **协议如实**：holdout_positive_v2_leak_corrected 为**代理留出协议**（ISBN 升序前 4 本
  仅为兴趣种子切分，不构成时间先后），非真实时间预测。
- **登记纪律**：动态语义在泄漏修正后仍全面低于热门基线（verdict pass=false），
  `rec.semantic_dynamic` 保持 `model_status=registered`、`online_usable=0`、
  `evaluation_status=evaluated`；v2 未改 t_model_registry，状态调整留待人工验收决定。
- 防复发：指标定义随结果落盘；保存前断言 P@20×K==平均命中；10 项单元测试
  （含 M5b 锚定"分母误用 200 → 10 倍缩小"的错误形态）。

## 8. 全量测试结果

| 套件 | 结果 |
|---|---|
| P4-5.1 专项（test_p4_5_1.py） | **38/38**（两次运行结果一致） |
| P4-5 回归（test_p4_5.py，含 C2 语义更新） | **43/43** |
| P4-4 回归（verify_p4_4_api.py） | **26/26** |
| 指标单元测试（test_metrics_p4_5_1.py） | **10/10** |

关键业务场景实测结论（非仅计数）：状态幂等、并发一致、merged 可追溯、负向排序生效、
指标自洽均逐项验证通过（证据见 results/*.json 与第 3–7 节）。

## 9. 历史资产保护检查

- P4-3 两历史批次行数/计数不变（940,400/47,020、706,120/35,306）✓（E3/H1）
- 旧 12 表结构 SHA256 + 行数快照 diff=[] ✓（E4）
- P1/P2/P3 关键哈希不变（book_embeddings bfc9fb11、user_semantic_embeddings 48e9d3b7、
  p2_top20 fd023a5d、train_positive eb9f8c1f）✓（E5/H2）
- v1 评估 JSON/报告未覆盖（v2 独立文件）；迁移前后 outbox 已有行分布一致 ✓
- 全部测试数据隔离：用户 888821–888827、event_id 前缀 p451t_/p45t_、payload test:true；
  诊断遗留（888811/888831/888832、p451d_/p451e_）已按 FK 顺序清理干净 ✓

## 10. 尚未解决的问题与边界

1. **动态语义仍未过热门基线**（泄漏修正后 Hit@20 0.1467 vs 0.2967）——与 P4-5 评估结论
   一致，"语义分 + 热门先验融合"仍是后续方向，本轮未做（超出定点修复边界）；
2. 评估仍为代理留出协议（无时间戳）；引入真实曝光-点击日志后的再评估留给 P4-6+；
3. API 容器本轮累计重启 2 次（加载 events_api.py 修复）；Worker 仅宿主机 numpy；
4. λ=0.5 为单一配置值（任务书要求不做大规模搜索）；效果对 λ 的敏感性未扫描；
5. 同书多 ISBN 的近重复向量（sim≈1.0）会使负向信号在这组书目间不可区分——这是
   P1 向量的固有属性，未在本轮处理（不属于本阶段范围）。
