# 管理员端图表指标字典

> 每张图表 15 项说明。统计口径全部经 2026-12-30 只读查询验证。数值随系统运行增长，标注「实测」的为盘点时点值。

**通用约定（适用全部图表）**：
- 统计时间范围：实时查询，不设固定窗口（除注明）。
- 数据更新时机：前端每次进入页面拉取（无缓存），图表标注「数据生成时间 = API 响应时刻」。
- 历史离线实验数据（stage4/5/6 评估 JSON）与平台实时数据（MySQL）严格分源，图表注明来源类型。
- BX 用户（278,189 历史数据集用户）与平台用户（t_platform_user，实测 12）严格区分，图表标题与图例注明用户空间。
- 优先级：P0=首版必做，P1=次期，P2=需新增采集后再做。

---

## 页面一：数据分析总览

### C1. 系统总览指标卡（6 张数字卡）
1. **名称**：平台注册用户数 / 图书数据总量 / 用户行为事件总量 / 推荐批次数量 / 推荐任务成功率 / Worker 运行状态
2. **所属页面**：数据分析总览
3. **业务问题**：管理员 10 秒内掌握系统规模与闭环健康度。
4. **图表类型**：数字指标卡（含较昨日增量）。
5. **计算公式**：注册数=`COUNT(*) FROM t_platform_user`（实测 12）；图书数=`COUNT(*) FROM bx_books_clean`（270,930）；事件数=`COUNT(*) FROM t_behavior_event`（155）；批次数=`COUNT(*) FROM t_rec_batch`（52）；任务成功率=`success/(success+failed)` FROM t_event_outbox（48/(48+2)=96.0%，**merged 不计入分子分母**，另卡展示 merged 数 105）；Worker 状态=容器心跳（outbox 近 10 分钟 sent_at 是否推进）+ 进程存在性。
6. **数据来源**：t_platform_user / bx_books_clean / t_behavior_event / t_rec_batch / t_event_outbox / docker 状态。
7. **所需字段**：主键计数；outbox.status、sent_at。
8. **过滤条件**：事件数不区分 user_id_type 但分卡注明 BX/平台构成（73/82）。
9. **时间范围**：全量累计。
10. **筛选**：不支持（总览卡）。
11. **数据足够**：✅ 全部可算。
12. **新增采集**：Worker 心跳建议后续在 worker 轮询时 UPDATE 一张心跳表（P2，见缺口报告）；首版用「最近 sent_at 距今 < 2×轮询间隔」判定。
13. **API**：GET /api/admin/overview（一次返回 6 项，见 api_design.md）。
14. **口径风险**：成功率若把 merged 算入分母会虚低——已明确排除；图书数是 BX 清洗口径，不含 OL 2,443（OL 为增强属性非独立书目）。
15. **优先级**：P0。

---

## 页面二：数据分析

### C2. 数据来源与数据规模对比
1. **名称**：数据管线规模漏斗（BX）+ OL 采集规模卡
2. **页面**：数据分析
3. **业务问题**：原始数据经清洗各步骤的保留/丢弃规模，回答「数据从哪来、丢了多少」。
4. **类型**：BX 用漏斗/横向条形图（5 个阶段）；OL 独立卡片（2,443），**不与 BX 混在同一序列**。
5. **公式**：直接取 etl_metrics：ratings_in_raw=1,149,780 → ratings_implicit_0_dropped=716,109（标注「0 分隐式评分删除」）→ ratings_explicit_1_10=433,671 → ratings_unmatched_isbn=49,878 → ratings_joined_clean=383,793。
6. **来源**：etl_metrics 表（阶段四清洗记账，口径已验收）。
7. **字段**：metric_name/metric_value。
8. **过滤**：无。
9. **范围**：阶段四清洗批次的静态快照（数据不随运行变化）。
10. **筛选**：无。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/data/pipeline（封装 etl_metrics 分组返回）。
14. **口径风险**：不同实体（评分/书目/用户）不混为同一序列；OL 2,443 是「采集记录数」非「评分数」，独立展示；已有现成端点 /api/etl/metrics，管理员版复用其口径仅改权限。
15. **优先级**：P0。

### C3. 用户评分分布
1. **名称**：BX 显式评分分布（1–10 分直方图）
2. **页面**：数据分析
3. **业务问题**：评分偏态程度（实测集中于 7–10 分），为理解推荐基线提供背景。
4. **类型**：柱状图。
5. **公式**：`SELECT rating, COUNT(*) FROM bx_ratings_clean GROUP BY rating`（实测 1分1,480 / 5分45,354 / 8分91,785 / 10分71,217 …）。
6. **来源**：bx_ratings_clean。
7. **字段**：rating、计数。
8. **过滤**：**0 分已不在表内**（清洗阶段删除 716,109 条隐式评分），无需再过滤；图表说明注明。
9. **范围**：全量 383,793 条（静态历史数据）。
10. **筛选**：无。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/data/rating-distribution（现 /api/ratings/distribution 同口径，加权限）。
14. **口径风险**：标题必须写明「Book-Crossing 历史数据集评分，非平台用户实时评分」；平台用户实时评分见 C8。
15. **优先级**：P0。

### C4. 用户—图书交互稀疏度
1. **名称**：评分矩阵密度卡
2. **页面**：数据分析
3. **业务问题**：数据稀疏是本项目推荐难度的根源，向管理员量化呈现。
4. **类型**：指标卡组（用户数/图书数/交互数/密度/稀疏率）。
5. **公式**：平台库口径：278,189 × 270,930，交互 383,793 → 密度 = 383,793/(278,189×270,930) ≈ 5.09e-6，稀疏率 99.99949%。**并列展示历史实验口径**（NCF audit：68,160×149,734 → density 3.763e-5，因其为某实验实际建模空间），两口径并列不可混用。
6. **来源**：bx_users_clean / bx_books_clean / bx_ratings_clean；stage4_ncf/reports/metrics_summary.json。
7. **字段**：计数。
8. **过滤**：无。
9. **范围**：静态。
10. **筛选**：无。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：并入 GET /api/admin/data/pipeline。
14. **口径风险**：**最大风险点**——用户×图书的 ID 空间有三种（全清洗库 / NCF 实验空间 / LightGCN 图空间 47,020×95,591），必须逐口径标注来源，不合成单一「密度」数字。
15. **优先级**：P1（背景信息，非日常运营指标）。

### C5. 图书数据增强覆盖情况
1. **名称**：语义/特征覆盖率
2. **页面**：数据分析
3. **业务问题**：语义推荐的能力边界——多少书有向量。
4. **类型**：堆叠条形/环形图。
5. **公式**：有特征图书 = feat_books 7,312（=etl_metrics.books_with_label，即「评分≥8 阈值的高质量书」）；语义向量 36,044 本（P1 编码：36,044 = 有简介可编码的书目，含 feat_books 与 OL 增强书）。覆盖率两个口径分别展示：①向量/全书目 = 36,044/270,930 = 13.3%；②feat_books 内向量覆盖（语义召回的实际工作集）。
6. **来源**：feat_books / etl_metrics / P1 报告（reports/p1_encoding_report.md）+ embeddings 文件维度校验。
7. **字段**：计数。
8. **过滤**：无。
9. **范围**：静态。
10. **筛选**：无。
11. **足够**：⚠️ P1 编码数 36,044 来自报告与 .npy 文件，库内无对应表——首版展示报告数值并标注来源文件；精确按批校验列入 P2。
12. **新增采集**：建议 P2 建 t_semantic_asset 记账表（缺口报告 GAP-3）。
13. **API**：并入 GET /api/admin/data/pipeline。
14. **口径风险**：分母三种（全书目/有简介/feat_books）必须写死在图表说明；OL 表无 description 列（列名为 title/authors/subjects 等），「有简介」判定需按 P1 编码输入口径回溯，不得现场猜列。
15. **优先级**：P1。

---

## 页面三：用户行为分析

### C6. 用户行为类型分布
1. **名称**：行为事件类型分布
2. **页面**：用户行为分析
3. **业务问题**：平台用户实际在做什么动作。
4. **类型**：饼图/柱状图 + BX/平台双构成标注。
5. **公式**：`SELECT event_type, COUNT(*) FROM t_behavior_event GROUP BY event_type`（实测 view 31 / rating 42 / favorite 34 / unfavorite 15 / search 33；**click_recommendation 0 条**）。图内区分「事件次数」口径；如需「有效状态变化」另用 t_user_book_state 的 state_seq 计数并列。
6. **来源**：t_behavior_event（事件次数）；t_user_book_state（有效状态变化）。
7. **字段**：event_type、user_id_type、计数。
8. **过滤**：按 user_id_type 分组展示（BX 73 / 平台 82），BX 事件来自内部令牌链路（P4-5 测试），注明。
9. **范围**：全量（实测全部发生于 2026-12-30）。
10. **筛选**：用户空间（BX/平台/全部）下拉。
11. **足够**：✅（量小但真实）。
12. **新增采集**：click_recommendation 事件前端已定义（推荐页点击）但尚无流量——属运营数据积累问题非技术缺口（GAP-1）。
13. **API**：GET /api/admin/behavior/type-distribution。
14. **口径风险**：事件次数 ≠ 状态变化次数（一次 rating 事件仅在同分时 state_seq 不变）——两口径并列不混算。
15. **优先级**：P0。

### C7. 每日用户行为趋势
1. **名称**：行为趋势折线（按日×类型）
2. **页面**：用户行为分析
3. **业务问题**：行为量随时间的变化与异常日识别。
4. **类型**：多序列折线图。
5. **公式**：`SELECT DATE(event_time), event_type, COUNT(*) FROM t_behavior_event GROUP BY 1,2`。
6. **来源**：t_behavior_event。
7. **字段**：event_time、event_type。
8. **过滤**：event_type 多选；用户空间筛选。
9. **范围**：默认近 30 天，可调。**实测当前仅 2026-12-30 一天 155 条**——上线初期图形单点，页面注明「数据积累中」。
10. **筛选**：时间范围 + 类型。
11. **足够**：✅（技术可用，语义上需积累）。
12. **新增采集**：无。
13. **API**：GET /api/admin/behavior/daily-trend?from=&to=&types=。
14. **口径风险**：**event_time（客户端事件发生时间）与 received_at（服务端接收）不同**——趋势图统一用 event_time 并在说明注明；received_at 仅用于服务端负载分析（C18）。event_time 可信度依赖客户端时钟，长期看以 received_at 交叉校验漂移。
15. **优先级**：P0。

### C8. 用户兴趣构成与事件时间线（替代历史兴趣曲线）
1. **名称**：单用户兴趣构成 + 行为时间线
2. **页面**：用户行为分析
3. **业务问题**：解释「某用户的推荐为什么变成这样」。
4. **类型**：左：当前兴趣 Top-N 横向条形（兴趣权重）；右：该用户事件时间线（时间轴标记 view/rating/favorite 与 state_seq 跳变）。
5. **公式**：兴趣构成取 t_user_interest.top_interest_json（**当前态**，22 行实测全有值）；时间线取 t_behavior_event WHERE user_id=? ORDER BY event_time。
6. **来源**：t_user_interest / t_user_book_state / t_behavior_event。
7. **字段**：top_interest_json、user_id、event_type、event_time、book_id、state_seq。
8. **过滤**：仅平台用户（下拉选择，来自 t_platform_user）；BX 用户兴趣仅内部测试数据，不开放选择。
9. **范围**：当前态 + 全部历史事件。
10. **筛选**：用户选择器。
11. **足够**：✅（当前态）。
12. **新增采集**：**历史兴趣快照不存在**（t_user_interest 仅一行/用户），按任务书禁止伪造历史曲线——如需兴趣变化曲线，P2 设计 t_user_interest_snapshot（Worker 重算时落快照），见 GAP-2。
13. **API**：GET /api/admin/users/{platform_user_id}/interest-detail。
14. **口径风险**：不得把当前态画成时间序列；权重语义（语义相似度贡献聚合值）在图例说明。
15. **优先级**：P0（闭环解释能力是管理员端核心价值）。

---

## 页面四：推荐模型分析（重点模块）

### C9. 历史离线模型效果对比（评分预测 vs Top-K 分组）
1. **名称**：模型评估结果总表（按 task_type 分组，禁止跨组比较）
2. **页面**：推荐模型分析
3. **业务问题**：项目各历史模型在各自实验下的最好成绩一览。
4. **类型**：分组表格 + 组内条形图（rating_prediction 组：MAE/RMSE；topk_recommendation 组：Hit@K/NDCG@K/Recall@K；两组视觉隔离并注明「指标不可跨组比较」）。
5. **公式**：直接读取评估资产：stage4_ncf（NCF NeuMF，MAE/RMSE）、stage5_lightgcn（Hit/NDCG）、stage6_mcclk（E1/E2/E4/E5/Popularity/LightGCN 同实验对比）、p3（语义静态 vs popular）。
6. **来源**：**静态 JSON/MD 文件**（阶段四五六验收资产），非库表；model_metrics 旧表可交叉核对。
7. **字段**：模型名、指标名、值、数据集/划分/seed/K、评估时间。
8. **过滤**：task_type 组选择。
9. **范围**：各实验验收时点（静态，标注生成时间）。
10. **筛选**：任务组切换。
11. **足够**：✅（文件齐全）。
12. **新增采集**：无。评估文件路径已登记于 t_model_registry.metrics_path_json，实现时从登记表解析路径读文件（保持单一事实源）。
13. **API**：GET /api/admin/models/eval-summary。
14. **口径风险**：**只有 stage6 同实验内（同划分同候选池）的模型可画在同一对比图中**；NCF（评分预测）与 LightGCN（排序）绝不同图；p3 与 stage6 是不同协议也不同图。每个图表副标题写明数据集/划分/K。
15. **优先级**：P0。

### C10. 动态语义推荐 vs 热门基线（如实呈现差距）
1. **名称**：动态语义离线评估对比（v2 代理留出协议）
2. **页面**：推荐模型分析
3. **业务问题**：管理员必须知道当前线上动态推荐的真实现状：**Hit@20=0.1467，低于热门基线 0.2967**。
4. **类型**：双条形对比图 + 结论徽标（「未达热门基线」红色标注）。
5. **公式**：读 p4_5_dynamic_eval_v2.json：dynamic Hit@20=0.147 vs popular baseline=0.2967（修正泄漏后口径）。
6. **来源**：p4_5/reports/p4_5_dynamic_eval_report_v2.md + results/p4_5_dynamic_eval_v2.json（P4-5.1 验收资产）。
7. **字段**：model、hit@20。
8. **过滤**：无。
9. **范围**：2026-12-30 评估时点（静态）。
10. **筛选**：无。
11. **足够**：✅。
12. **新增采集**：无。线上 A/B 指标需新采集设计（P2，GAP-4：目前无曝光/点击回流闭环）。
13. **API**：GET /api/admin/models/dynamic-eval。
14. **口径风险**：**红线**——图上不得出现「优于基线」「已上线可用」字样；与 t_model_registry 中 rec.semantic_dynamic online_usable=0、model_status=registered 的登记状态互相印证展示（两处数据并列，防止管理员误读）。
15. **优先级**：P0（诚实呈现是本模块存在意义）。

### C11. 模型登记状态一览
1. **名称**：模型资产登记表（19 条）
2. **页面**：推荐模型分析
3. **业务问题**：每个模型的版本/状态/可用性/评估状态，与注册事件追溯。
4. **类型**：表格（状态徽标）+ 状态变更时间线（点开单模型显示 t_model_registry_event 流）。
5. **公式**：直接读登记表；online_usable 全 0 如实展示。
6. **来源**：t_model_registry / t_model_registry_event。
7. **字段**：model_id/version/task_type/model_status/evaluation_status/online_usable/checkpoint_sha256 前缀/event 流。
8. **过滤**：task_type 筛选。
9. **范围**：当前态 + 全部事件史。
10. **筛选**：task_type、model_status。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/models/registry（现 /api/rec/models 同源加权限，扩展返回 event 流）。
14. **口径风险**：不得将 model_status=validated 解释为「性能优秀」——validated 是资产验证状态；页脚固定说明「登记状态 ≠ 推荐效果，效果见 C9/C10」。
15. **优先级**：P0。

### C12. 推荐目录覆盖率与热门集中度
1. **名称**：推荐结果图书覆盖分析
2. **页面**：推荐模型分析
3. **业务问题**：推荐是否长尾多样，还是高度集中热门书。
4. **类型**：卡片（覆盖率）+ 帕累托图（Top 书目占比）。
5. **公式**：**按批次组分别统计，不合并**：①动态语义 50 批 1,000 条 → distinct book_id；②Popularity 全局批 940,400 条 → distinct（= 其 top_k 书目池）；③Semantic Static 706,120 条。全量合计 1,647,520 条 / distinct 32,953 仅作参考卡并注明「被 Popularity 大批次主导」。覆盖率 = distinct_books/bx_books_clean。热门集中度 = 动态批内 Top10 书目占该组条目比例。
6. **来源**：t_rec_item / t_rec_batch / bx_books_clean。
7. **字段**：book_id、batch_id、model_id。
8. **过滤**：model_id 组选择。
9. **范围**：全量批次。
10. **筛选**：批次组（dynamic/popularity/semantic_static）。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/rec/coverage。
14. **口径风险**：Popularity 批 940,400 条是「3,305 用户×Top10」的批量产物，与动态批「单用户×20」条目语义不同——覆盖率合并计算会严重失真，必须分组；批次（batch）≠任务（outbox）≠条目（item）三级对象分清。
15. **优先级**：P1。

### C13. 推荐来源构成（语义 vs 热门回退）
1. **名称**：动态推荐来源构成
2. **页面**：推荐模型分析
3. **业务问题**：个性化推荐里有多少是真语义、多少是热门兜底——防止回退伪装个性化。
4. **类型**：堆叠柱（按日）+ 环形（累计）。
5. **公式**：批次级：candidate_source ∈ dynamic_semantic(47) / popular_fallback(3)；条目级：is_fallback=1 共 60 条（fallback_reason='no_effective_semantic_interest'）按日聚合。
6. **来源**：t_rec_batch.candidate_source / t_rec_item.is_fallback。
7. **字段**：candidate_source、is_fallback、fallback_reason、created_at。
8. **过滤**：仅 recommendation_type='personalized' 批次（排除 global_popularity 与 semantic_static 全局批）。
9. **范围**：全量，默认近 7 天。
10. **筛选**：时间范围。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/rec/source-composition。
14. **口径风险**：图例必须同时给「语义个性化」与「热门回退」两个明确名称；fallback_reason 明细可展开。
15. **优先级**：P0。

---

## 页面五：系统运行分析

### C14. 推荐任务状态分布
1. **名称**：Outbox 任务状态分布
2. **页面**：系统运行分析
3. **业务问题**：闭环任务的健康构成。
4. **类型**：环形图 + 状态徽标卡。
5. **公式**：`SELECT status, COUNT(*) FROM t_event_outbox GROUP BY status`（实测 success 48 / merged 105 / failed 2 / pending 0 / processing 0）。
6. **来源**：t_event_outbox。
7. **字段**：status。
8. **过滤**：无。
9. **范围**：全量。
10. **筛选**：时间范围可选。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/system/task-status。
14. **口径风险**：merged 是「被合并进后续任务」的正常终态（占 68%），图表必须给灰色/中性色并注释，不得呈现为异常；pending/processing 应接近 0（实时消费），持续 >0 才需告警。
15. **优先级**：P0。

### C15. 任务处理耗时趋势
1. **名称**：任务耗时散点/趋势
2. **页面**：系统运行分析
3. **业务问题**：Worker 处理性能与异常耗时识别。
4. **类型**：散点图（每任务耗时）+ P50/P95 折线。
5. **公式**：耗时 = `TIMESTAMPDIFF(MICROSECOND, created_at, sent_at)/1e6`（秒）WHERE sent_at IS NOT NULL（实测 153 条，均值 3.29s）。P95 与 >60s 散点高亮为异常。
6. **来源**：t_event_outbox.created_at/sent_at。
7. **字段**：outbox_id、created_at、sent_at、status。
8. **过滤**：status IN (success, merged)（failed 的 sent_at 语义为最后尝试时间，单独标注）。
9. **范围**：默认近 7 天。
10. **筛选**：时间范围、状态。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/system/task-latency。
14. **口径风险**：耗时含「任务在队列中等待 Worker 轮询（≤5s）」+ 计算两部分，不是纯计算耗时——说明中写明定义「入队→完成」；merged 任务取其首次被合并处理的 sent_at。
15. **优先级**：P0。

### C16. Worker 处理量趋势
1. **名称**：Worker 每小时/每日处理量
2. **页面**：系统运行分析
3. **业务问题**：Worker 吞吐与负载节奏。
4. **类型**：按小时柱状图（可切按日）。
5. **公式**：`SELECT DATE_FORMAT(sent_at,'%Y-%m-%d %H:00'), COUNT(*) FROM t_event_outbox WHERE sent_at IS NOT NULL GROUP BY 1`。
6. **来源**：t_event_outbox.sent_at。
7. **字段**：sent_at。
8. **过滤**：无。
9. **范围**：默认 48 小时。
10. **筛选**：粒度（时/日）+ 范围。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：GET /api/admin/system/worker-throughput。
14. **口径风险**：merged 任务的时间戳为其被合并时刻，吞吐含义是「Worker 每轮处理事件数」而非「生成批次数」——两者数量差 ≈ merged 率，图下注说明。
15. **优先级**：P1。

### C17. 任务失败原因分布
1. **名称**：失败任务错误分类
2. **页面**：系统运行分析
3. **业务问题**：失败根因归类，辅助排障。
4. **类型**：横向条形（错误类型计数）+ 明细表（可展开 payload）。
5. **公式**：status='failed' 行 → 从 payload_json 提取 error 字段归类（实测 2 条：AttributeError / KeyError 类）。**空状态处理：失败数为 0 时显示「无失败任务」占位，不虚构数据**。
6. **来源**：t_event_outbox（payload_json.error、retry_count）。
7. **字段**：event_id、payload_json、retry_count。
8. **过滤**：status='failed'。
9. **范围**：全量。
10. **筛选**：无。
11. **足够**：✅（当前 2 条，均为 P4-5.1 测试注入，注明来源）。
12. **新增采集**：无。
13. **API**：GET /api/admin/system/task-failures。
14. **口径风险**：错误归类用前缀匹配（异常类型名），原文完整展示不截断归因；当前失败均为测试注入数据，上线后需清理口径（见缺口报告 GAP-5）。
15. **优先级**：P1。

### C18. 服务端接收负载（可选）
1. **名称**：按 received_at 的小时事件接收量
2. **页面**：系统运行分析
3. **业务问题**：API 层负载（区别于 C7 的客户端事件时间视角）。
4. **类型**：柱状图。
5. **公式**：GROUP BY DATE_FORMAT(received_at, '%Y-%m-%d %H:00')。
6. **来源**：t_behavior_event.received_at。
7. **字段**：received_at。
8. **过滤**：无。
9. **范围**：默认 48 小时。
10. **筛选**：范围。
11. **足够**：✅。
12. **新增采集**：无。
13. **API**：并入 GET /api/admin/behavior/daily-trend（?by=received_at）。
14. **口径风险**：与 C7 的区别在说明中写清（发生时间 vs 接收时间）。
15. **优先级**：P2（运维视角，首版可不做）。

---

## 汇总：候选图表清单与优先级

| 编号 | 图表 | 页面 | 数据可用性 | 优先级 |
|---|---|---|---|---|
| C1 | 总览指标卡×6 | 总览 | ✅ 全部可算 | P0 |
| C2 | 数据管线漏斗 | 数据分析 | ✅ etl_metrics | P0 |
| C3 | BX 评分分布 | 数据分析 | ✅ 383,793 条 | P0 |
| C4 | 交互稀疏度 | 数据分析 | ✅（三口径并列） | P1 |
| C5 | 语义覆盖率 | 数据分析 | ⚠️ 编码数来自报告文件 | P1 |
| C6 | 行为类型分布 | 行为 | ✅ 155 条（click=0 注明） | P0 |
| C7 | 每日行为趋势 | 行为 | ✅ 当前单日，需积累 | P0 |
| C8 | 兴趣构成+事件时间线 | 行为 | ✅ 当前态（无历史快照） | P0 |
| C9 | 历史模型评估总表 | 模型 | ✅ 评估文件齐全 | P0 |
| C10 | 动态语义 vs 热门基线 | 模型 | ✅ v2 评估资产 | P0 |
| C11 | 模型登记状态一览 | 模型 | ✅ 19 条 | P0 |
| C12 | 推荐覆盖与热门集中度 | 模型 | ✅（须分组口径） | P1 |
| C13 | 推荐来源构成 | 模型 | ✅ is_fallback 60 条 | P0 |
| C14 | 任务状态分布 | 系统 | ✅ 5 状态 | P0 |
| C15 | 任务耗时趋势 | 系统 | ✅ 153 条可算 | P0 |
| C16 | Worker 吞吐 | 系统 | ✅ sent_at 聚合 | P1 |
| C17 | 失败原因分布 | 系统 | ✅ 2 条真实样本 | P1 |
| C18 | 接收负载 | 系统 | ✅ | P2 |

**无法实现/暂不具备数据条件的图表**：兴趣历史变化曲线（无快照表→C8 替代）、线上 A/B 效果指标（无曝光点击回流→GAP-4）、逐书 OL 简介覆盖率精确统计（无库表记账→GAP-3）。详见 admin_data_gap_report.md。
