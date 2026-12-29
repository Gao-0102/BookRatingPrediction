# P4-5 实施报告：用户行为驱动的动态推荐闭环

日期：2026-12-29　|　状态：已完成，等待人工验收（不进入 P4-6）
测试结果：**43/43 通过**（行为 15 + 兴趣 6 + 任务 5 + 动态 8 + 回归 8；含修复项新增 4 项）

## 0. 修复项（2026-12-29 补充，针对初版报告第 11 节限制 1、2）

1. **search 文本映射为图书兴趣（修复限制 1）**：`events_api.py` 新增
   `_match_books_for_search`——search 事件在 `bx_books_clean` 书名/作者上做
   确定性 `LOCATE/LOWER` 匹配（规避 `ESCAPE '\\'` 与 sql_mode
   NO_BACKSLASH_ESCAPES 冲突），isbn 经 `book_id_isbn_map.csv` 反查
   bx_book_id；权重：全题名相等 0.6 > 题名包含 0.5 > 词元包含 0.3 >
   作者包含 0.2，每书取最高、最多 5 本；匹配结果写入 `book_weights`
   并在 `top_interest.last_search` 留存证据；无匹配仅计数。容器内不装
   MiniLM，纯 SQL 实现。新增测试 A12/A13/A14/D8（真实搜索 → 兴趣权重 →
   Worker 产出 20/20 semantic_interest，无匹配 → 仍热门回退）。
2. **动态模型正式离线评估（修复限制 2）**：新增
   `p4/p4_5/evaluate_dynamic.py`（留出正反馈协议，300 用户，复用 Worker
   同一排序实现 `rank_candidates`）。结论：动态语义 Hit@20=0.1467 /
   P@20=0.0105，**低于全局热门基线**（0.3000 / 0.0217；BX 热门效应强）；
   登记按纪律如实更新为 `evaluation_status=evaluated`、`model_status`
   **保持 registered**，并写入登记事件证据。详见
   `reports/p4_5_dynamic_eval_report.md` 与 `results/p4_5_dynamic_eval.json`。
   顺带把 Worker 排序核心重构为纯函数 `rank_candidates`（行为不变，评估与
   线上共用同一实现）。


## 1. 新增和修改的文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `bigdata-lab/app/events_api.py` | **新增** | `POST /api/events`（幂等采集+兴趣更新+Outbox 触发，同一事务）、`GET /api/users/{user_id}/interest`、`GET /api/recommendation-tasks/{request_id}`；修复项：search 文本→图书映射 |
| `bigdata-lab/app/api.py` | 修改（2 行） | 挂载 events 路由 |
| `bigdata-lab/app/recommendations.py` | 修改 | ① 批次选择规则升级：优先"包含该用户"的最新 ready 批次（`generated_at` 降序，非 batch_id 字符串序）；② 明细响应补 `is_fallback`/`candidate_source` |
| `p4/p4_5/register_dynamic_model.py` | 新增 | 登记 `rec.semantic_dynamic`（registered，未评估，online_usable=0） |
| `p4/p4_5/recommendation_worker.py` | **新增** | 独立推荐 Worker（宿主机进程，仅 numpy，不加载 torch/transformers）；修复项：排序核心抽取为纯函数 `rank_candidates` |
| `p4/p4_5/evaluate_dynamic.py` + `reports/p4_5_dynamic_eval_report.md` + `results/p4_5_dynamic_eval*.json` | 新增（修复项） | 留出正反馈离线评估：300 用户、热门基线对比、登记状态落库 |
| `p4/p4_5/migrations/001_extend_outbox_status.py` | 新增 | **唯一数据库变更**：`t_event_outbox.status` CHECK 枚举加入 `processing/success`（保留原 4 值向后兼容，幂等，已执行 2 次验证，已有行零变化） |
| `p4/p4_5/test_p4_5.py` + `results/` | 新增 | 39 项验收测试与结果 JSON |

未修改：P1/P2/P3 任何文件、P4-3 批次数据、旧 12 表、Compose、Dockerfile、requirements、Vue。

## 2. 新增 API

- `POST /api/events`——支持 view/rating/favorite/unfavorite/search/click_recommendation；`event_id` 主键幂等（重复提交 `duplicate:true` 不重复生效）；event_time 与 received_at 分别保存；评分校验 1–10；图书事件强制 `book_id_type=bx_book_id` 并校验图书存在；平台用户必须已注册且 active；bx_user_id 仅接受数字（BX User-ID 为数字）。**认证边界**：项目尚无登录认证，接口为预留认证接入位的内部接口（P4-6 接入）。
- `GET /api/users/{user_id}/interest?user_id_type=`——兴趣聚合状态（版本号、权重、来源事件）。
- `GET /api/recommendation-tasks/{request_id}`——任务状态/批次 ID/错误信息/合并信息。
- `GET /api/recommendations`（复用 P4-4）——可直接查询动态批次（含该用户优先的明确选择规则）。

## 3. 行为事件与兴趣更新机制

事件写入 `t_behavior_event`（received → 同事务应用兴趣后置 processed，处理注记保存）；兴趣为**每用户一行聚合状态**（`t_user_interest`，interest_source='behavior_events'，与 P2 静态画像空间区分）：`top_interest_json` 保存书级权重（favorite +1.5、rating 8–10 正向 +(r−5)/5、rating ≤4 负向、view +0.3、click +0.2、unfavorite 等量撤销、归零清理、**search 按书名/作者匹配映射为图书兴趣（修复项，见第 0 节）**）；`state_version` 每应用一次事件 +1（B6：view+rating+favorite+unfavorite → 版本 4），重复事件零累积（B5）。

## 4. Worker 与任务触发机制

**选择数据库 Outbox + 独立 Worker，不引入 Kafka 消费者**。理由：Kafka 已部署但仅用于历史回放；事件与任务本就在同一 MySQL 事务内写入，Outbox 给出事务一致性、简单重试与崩溃恢复，无需新增消费组/偏移管理/幂等消费等复杂度（P4-0 表设计本就预留 `t_event_outbox`）。

Worker（宿主机进程）：领取 pending（同用户多任务**合并**——只处理最新、较早任务标记 success 并记 merged_into）→ 读兴趣状态 → 生成推荐 → 新 batch_id 写三表 → 回写任务。状态机 pending→processing→success/failed(终态)；重试 ≤3 次（next_retry_at 退避）；崩溃恢复：启动时回收超 15 分钟的 processing 任务（C5 实测通过）；request_id 唯一约束幂等，failed 批次不改写、重试换 `rec_{event}_r{n}` 请求号。

## 5. 实际使用的动态推荐方法

`rec.semantic_dynamic`：兴趣向量 u = L2Normalize(Σ w_b·v_b)（真实行为权重，正向信号；已交互图书仍参与兴趣向量构建——与 P2 口径一致，否则单次浏览用户会丢失全部语义信号）；候选 = 36,044 本语义图书 − 已交互（bx_ratings_clean 已评分 + 行为事件 book_id + 负向兴趣）；余弦降序、同分 bx_book_id 数值升序（确定性，复用 P4-1 验证规则）；不加载任何模型权重（仅 numpy 读 P1 已保存向量）。回退：无有效语义兴趣或候选不足 Top-K 时，用全局热门（P4-3 同源 train_positive 统计，确定性顺序）补足，理由 `popular_fallback`、is_fallback=1，**不伪装语义个性化**。理由类型：`semantic_interest`（evidence 含兴趣状态版本、贡献书 Top3）/ `popular_fallback`。

## 6. 两个不同兴趣状态的推荐对比

- 用户 A（888801，对映射书 99/67442 强正向）：Top-1 = `1038`，**20/20 全部 semantic_interest**；
- 用户 B（888802，对 86047 rating9、170590 rating2）：Top-20 与 A **重叠 0/20**；
- 冷用户 C（888803，仅 search）：整批 popular_fallback（Top-1 = 全局最热 38739）；
- 两用户独立批次、已交互图书（A1/A2/B1/B2）均不在结果中。

## 7. 新批次写入与 API 查询

动态批次写入 `t_rec_batch`（target_scope=single_user、user_id 回填、source_data_version=兴趣状态版本、generation_config 记录触发事件/模式/同分规则）→ Worker 标记 ready（明细+理由写齐且计数核对后）→ P4-4 `GET /api/recommendations?user_id=…` 直接返回动态批次（D7：任务端点与 API 查询均通过）。

## 8. 测试通过情况

**43/43 全部通过**（明细见 `results/p4_5_test_results.json`）：行为采集 15（含非法评分/非法用户类型拒绝、平台用户隔离、search 映射 A12–A14）、兴趣更新 6、异步任务 5（合并/重试→failed/崩溃恢复）、动态推荐 8（含搜索驱动 D8）、回归 8（**P4-4 26 项全部通过**、旧 API、P4-3 批次 940,400+706,120 不变、旧 12 表快照 diff=[]、P1/P2/P3 关键哈希不变、容器正常、Worker 独立启停 6 轮）。测试数据全部隔离标记（p45t_ 前缀 + payload test:true + 专用用户 888801–888805/p45_test_platform，不触碰真实业务用户历史）。

## 9. Docker、依赖、数据库变更情况

- 重启 api 容器四次（初版两次 + 修复项两次，/lab:ro 挂载代码生效；无镜像重建、无依赖变更、未动 Compose）；
- Worker 为宿主机独立进程（未容器化，符合"优先使用宿主机运行模型任务"）；
- 数据库唯一变更：001 迁移扩展 outbox 状态枚举（幂等、向后兼容、已有行零变化）。

## 10. 历史资产保护

P1/P2/P3 关键文件哈希复算一致（book_embeddings/user_semantic_embeddings/P2 Top-20/train_positive）；P4-3 两批次 batch_id/item_count/user_count 不变；旧 12 表结构+行数快照零变化；P4-4 26 项回归通过；`t_model_registry` 既有 19 行未动（新增第 20 行 rec.semantic_dynamic，registered，修复任务评估后 evaluation_status=evaluated、model_status 仍为 registered）。

## 11. 当前仍存在的限制（2026-12-29 修复后更新）

1. ~~search 事件仅计数~~ **已修复**（第 0 节）：search 文本现按书名/作者匹配映射为图书兴趣；匹配图书本身会作为候选参与推荐（对"搜到并推荐同书"的行为是可解释的发现推荐，worker 证据可追溯），如需排除可在后续阶段调整；
2. ~~未评估~~ **已补评估**（第 0 节）：`rec.semantic_dynamic` 现为 evaluated/registered——离线评估（代理协议）Hit@20=0.1467 低于热门基线 0.3000，**不声称优于既有模型**；真实行为日志到位后可再评估；
3. 接口无认证（项目现状），为 P4-6 预留接入位；bx_user_id 事件依赖调用方自律；
4. Worker 为 `--once`/`--loop` 手动启动，未容器化、未注册系统服务；
5. 兴趣权重为固定设计值（未调参），批次按事件逐个生成（合并机制缓解），高并发下批次量需在后续阶段评估。

已停止，不进入 P4-6。
