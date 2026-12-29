# P4-3 验收报告：首批推荐模型接入与推荐结果写入 MySQL

- 日期：2026-12-29（UTC+8）
- 结论：**通过**。两个真实推荐批次已成功写入 P4-2 新建的推荐表（共 1,646,520 条明细 + 1,646,520 条理由），12 项验证全部通过；旧 12 表零变化，P1/P2/P3 历史文件哈希零变化。已停止，不进入 P4-4。

## 1. 两个批次（分别验收，不混合计算）

### 批次一：Popularity（batch_id `3f031fe4-f877-41f3-b766-d9f57b8cd782`）

| 项 | 值 |
|---|---|
| model_id / version | `rec.popularity` / `v1.0.0-legacy`（t_model_registry 已登记，状态未变） |
| 输入 | 阶段五训练集正向交互 `train_positive.csv`（rating≥8，213,559 条，SHA256 `eb9f8c1f…` 与 P4-1 登记一致；**未读任何验证/测试集**） |
| 规则 | 图书正向交互计数降序，同分 bx_book_id 数值升序（确定性） |
| 覆盖 | 47,020 个训练 warm BX 用户 × Top-20 = **940,400 条明细**（target_scope=all） |
| 分数 | 真实正向交互计数（score_type=`popularity_count`），Top-3：38739(494)、71026(359)、32512(267) |
| 标记 | recommendation_type=`global_popularity`，reason_code=`popular_in_training`；**明确为全局热门、非个性化、冷启动回退来源** |
| ID 类型 | user_id_type=`bx_user_id`，book_id_type=`bx_book_id`（经 P4-1 已核验的 stage4 映射换算，未伪造任何映射） |

说明：批次保存统一全局 Top-20；"排除用户已读书籍"属服务端查询规则（P4-0 既定设计），不在批次内个性化。

### 批次二：Semantic Static（batch_id `c2c1dc74-bd4e-4983-be9d-f800b296fe0b`）

| 项 | 值 |
|---|---|
| model_id / version | `rec.semantic_p2_top20` / `v1.0.0-p2`（状态未变） |
| 输入 | P2 原始 Top-20 CSV（706,120 行，SHA256 `fd023a5d…` 导入前后一致；只读，未修改） |
| 方式 | StaticSemanticAdapter 等价读取逻辑：保留原始用户/图书/分数/rank/顺序，**未重算 cosine、未重建画像** |
| 覆盖 | 35,306 个有画像 BX 用户 × 20 = **706,120 条明细**（target_scope=user_group）；无画像用户未伪造任何数据 |
| 分数 | 原始 cosine（score_type=`semantic_cosine`，按 DECIMAL(10,6) 舍入保存，min/max 已记录于批次 model_snapshot_json） |
| 理由 | reason_code=`semantic_similarity`，reason_source=`model`，保留原始 rank（source_rank 列） |
| ID 类型 | `bx_user_id` / `bx_book_id`；BX ID 未写入任何 platform 字段 |

## 2. 验证结果（任务书 §五 12 项，全部通过）

1. **两批次均创建成功**（status=ready）✅
2. **Popularity 输入来自训练集** ✅（重算 Top-20 与 DB 抽样用户 100002 全 20 行逐位一致）
3. **Semantic 与 P2 原始文件抽样逐行一致** ✅（30 随机用户 × 20 行 = 600 行，rank/book/score mismatch=0）
4. **ID 类型正确** ✅（两批次均为 bx_user_id/bx_book_id；批次头不含具体用户 ID，BX ID 未进 platform 字段）
5. **排名连续、无重复图书、分数有限** ✅（两批次逐用户聚合检查：COUNT≠20 / rank≠1..20 / 重复书 / 非有限分 全部 0）
6. **batch_id 与 model_id 关联正确** ✅（明细 source_model_id/version 与批次不一致数=0）
7. **推荐理由正确** ✅（理由覆盖率 100%，无孤儿理由；popularity→popular_in_training 940,400 条、semantic→semantic_similarity 706,120 条）
8. **写入数量=生成数量** ✅（940,400 与 706,120，批次头 item_count 与实际行数一致）
9. **DB 读取抽样一致** ✅（由 2/3 的生成端↔DB 双向比对覆盖）
10. **重跑不覆盖旧批次** ✅（两脚本重跑均被 request_id 幂等拦截 rc=1，ready 批次仍为 2、数量不变）
11. **旧 12 表结构与数据不变** ✅（前后快照 SHA256+行数比对 diff=[]）
12. **P1/P2/P3 历史文件哈希不变** ✅（Top-20 CSV、book/user embeddings、train_positive 共 4 个关键文件复算一致）

另确认：`t_model_registry` 状态未因本次运行升级（两模型仍 validated、online_usable=0）；`t_user_interest` 未写（留 P4-4）。

## 3. 实施过程中的两次自纠（均只涉及本阶段新建数据，未触碰历史资产）

1. 首次运行因 `executemany` 后 `lastrowid` 不指向首行导致理由表 FK 失败，遗留 5,000 条半提交明细；修复为按唯一键反查 rec_id，并清理本次失败残迹（5,000 明细 + 1 条 failed 批次行，均为本会话自产数据）。
2. 首个 Popularity 批次同分排序误用字符串字典序（`145350` 误排 `23238` 前）；修正为 bx_book_id 数值升序后删除自产错误批次并重新生成（删除范围仅本会话刚生成的 940,400 明细 + 理由 + 批次头，非历史数据）。

## 4. 写入安全机制

- 幂等：request_id 唯一键（`p4_3_popularity_global_top20_v1` / `p4_3_semantic_static_p2_top20_v1`），重跑被拦截不覆盖；
- 事务：5,000 行/事务分批提交，可恢复；
- 失败处理：异常时先回滚半提交明细，批次置 failed 并记录 error_code/message，不留残缺 ready 批次；
- 输入校验：两个输入文件 SHA256 先行核验，不符即停止；
- 新 batch_id：两批次均为新生成 UUID；未覆盖旧 `t_recommendation`（33,050 行原样）；未删除任何旧批次。

## 5. 阻塞问题

无。LightGCN 全量生成、MCCLK 推理、FastAPI/Vue、行为事件、Kafka、在线推理均未实施（按任务书留后续阶段）。

## 6. 交付物清单（`stage_semantic/p4/p4_3/`）

- `generate_popularity_batch.py` — Popularity 批次生成脚本
- `import_semantic_static.py` — Semantic Static 导入脚本
- `p4_3_common.py` — 公共写入/幂等/失败处理模块
- `configs/popularity_batch.json`、`configs/semantic_static_batch.json` — 两个批次的生成配置
- `logs/popularity_batch.log`、`logs/semantic_static_import.log` — 运行日志
- `results/popularity_batch_stats.json`、`results/semantic_static_stats.json` — 输入哈希与生成统计
- `results/db_snapshot_before_p4_3.json`、`results/db_snapshot_after_p4_3.json` — 前后数据库快照
- `results/p4_3_acceptance_checks.json` — 12 项验证明细
- 本报告
