# P4-7 全系统集成测试与最终验收报告

> 阶段：P4-7（最终验收）　日期：2026-12-30　状态：**已完成，停止等待人工验收**

## 一、验收结论

全部测试 **167 项通过 / 0 失败**，历史资产零破坏，测试数据零残留。项目已从"数据处理与推荐算法实验"成为一套**可实际启动、用户可操作、行为驱动推荐更新、结果可展示**的完整图书推荐工程系统。

| 验收域 | 结果 |
|---|---|
| 正式运行环境检查与配置修正 | ✅ 完成（含 2 项安全收紧） |
| 完整系统启动验收（真实重启） | ✅ 10 容器全部正常 |
| 完整用户业务闭环（API + 真实浏览器） | ✅ API 41/41 + UI 13/13 |
| 推荐结果与模型状态核查 | ✅ dynamic 保持 online_usable=0 |
| 异常与恢复测试 | ✅ API/Worker 重启、DB 中断恢复 |
| 安全与数据一致性 | ✅ 12 项全过 |
| 性能与资源检查 | ✅ 见 §六 |
| 历史资产最终审计 | ✅ OVERALL OK |

## 二、项目整体架构与实际运行链路

```
用户（浏览器 :18080，nginx 同源反代 /api → FastAPI :18000）
  │ 注册/登录（PBKDF2-SHA256 + HttpOnly Cookie 会话）
  │ 浏览/搜索/收藏/评分/点击（行为事件）
  ▼
FastAPI（bdprac-api，不加载 torch）
  │ 身份以会话为准；bx_user_id 仅限 X-Internal-Token 可信调用
  │ t_behavior_event（事件账本）→ t_user_book_state（状态型兴趣）
  │ → t_user_interest（兴趣向量聚合, state_version 递增）
  │ → t_event_outbox（推荐任务, pending）
  ▼
Worker（bdprac-worker，独立容器，仅 numpy）
  │ 领取 pending（同用户合并 merged）→ 语义候选召回 → 负向兴趣排序
  │ → 新批次写 t_rec_batch / t_rec_item / t_rec_reason
  ▼
API 查询 /api/me/recommendations → 前端展示最新推荐 + 推荐理由
（semantic_interest / popular_fallback 来源如实标记，任务状态轮询含 merged 追溯）
```

数据底座（不变）：BX 1,149,780 原始评分 → 清洗 383,793 显式评分 → Spark 特征 7,312 书 → MiniLM 36,044 书向量（P1）→ MySQL 22 张表（旧 12 表 + P4 新 10 表）。

## 三、正式启动方式（可重复）

```bash
cd bigdata-lab
docker compose -f compose.yaml -f compose.host.yaml -p bdprac-20261206 --profile web up -d
```

- `--profile web` **必须携带**：api / worker / frontend 三个服务均在 web profile 下（本次已确认：不携带则动态推荐闭环服务不启动）。
- 或用老师 launcher：`scripts/Start.ps1 -Web`（PowerShell）。
- 访问地址：前端 `http://127.0.0.1:18080`，后端 `http://127.0.0.1:18000`（`/docs` 接口文档），NameNode `http://127.0.0.1:19870`。
- 停止：`scripts/Stop.ps1` 或 `docker compose ... --profile web down`（**绝不带 `-v`**）。

## 四、用户注册与行为驱动推荐流程（实测）

1. 前端注册（用户名 3-32 位字母数字，密码 ≥8 位）→ 自动登录 → 刷新页面会话保持（实测 UI E2E 03）。
2. 搜索/浏览/收藏/评分（9 分 +1.5 或 +0.8；改 3 分自动撤销旧贡献）→ 行为事件写 `t_behavior_event`，兴趣状态 `t_user_book_state` 状态型更新（重复收藏/同分评分不重复累计，实测 C4/C9）。
3. 每个行为自动登记推荐任务（Outbox pending）→ 容器 Worker 5 秒轮询领取（同用户短时多任务自动 merged）→ 4~6 秒内新批次 ready。
4. "我的动态推荐"页展示 Top-20 + 推荐理由 + 来源徽标：语义兴趣推荐 / 热门回退**如实分开标记**（实测 UI E2E 10：semantic=21 fallback=1），任务轮询支持 merged → 最终任务追溯。

## 五、Worker 工作机制（实测验证）

- 独立容器运行，`--loop 5` 秒轮询 `t_event_outbox`，与 API 完全解耦（API 无 torch，Worker 仅 numpy+pymysql）。
- 每轮：回收超时 processing（**P4-7 收紧：900s→60s**，实测容器重启后 60 秒内自动回收遗留任务并成功生成批次）→ 按用户分组领取最新任务、旧任务标记 merged → 语义召回 → 排序（负向兴趣 λ=0.5）→ 批次入库。
- 失败重试：最多 3 次，之后 failed 且 error 可追溯（实测 C4 场景 attempt 1→2→3→failed）。

## 六、性能与资源（实测采样，未编造）

| 项 | 实测值 |
|---|---|
| API 内存 | 34.2 MiB / 512MiB（确认未加载 torch/大模型） |
| Worker 内存 | 209.5 MiB / 1GiB |
| MySQL / 前端内存 | 315.6 / 22.3 MiB |
| 图书搜索（kw=Harry，LIKE 全表） | 2.15~2.30s |
| 书目列表 | 2.24~2.35s |
| 推荐查询（读批次） | 0.01s |
| 行为→新批次 ready 全链路 | 4.2~6.2s |

说明：搜索/列表 2 秒级为 LIKE 全表扫描所致，数据量级（27 万书）下可接受；如需优化属后续索引工程，不在本阶段范围。

## 七、历史资产保护结果（最终审计）

- **P4-3 历史批次**：Popularity 940,400 行、Semantic Static 706,120 行，行数与 item_count 全部不变。
- **旧 12 张表**：结构与行数对比 P4-3 前基线快照 `unchanged`。
- **P1/P2/P3 文件哈希**：book_embeddings.npy / user_semantic_embeddings.npy / top20.csv / train_positive.csv 全部前缀匹配。
- **模型 checkpoint**：59 个 .pt 文件；登记表 15 个带 checkpoint_sha256 的模型哈希校验全部一致。
- **模型状态**：`rec.semantic_dynamic` 保持 offline_usable=1 / **online_usable=0**，无 evaluated_best / superior 越权标记（离线 Hit@20=0.147 仍低于热门基线 0.2967，如实保持 P4-5.1 结论）。
- **测试数据清理**：p46e2e*/p47e2e*/p47ui*/p47dbout*/p46ui* 共 7 个隔离测试账号及其事件、兴趣、会话、批次按 FK 顺序清理至 **0 残留**；P4-5 隔离用户 888801-888805（设计保留）未触碰。

## 八、本阶段修复清单（均在 P4-7 范围内）

1. **令牌严格模式**（安全收紧）：`INTERNAL_API_TOKEN` 未配置时 BX 内部身份接口**默认拒绝**（fail-closed），不再自动免认证放行；仅显式 `INTERNAL_API_LEGACY_MODE=1` 才启用 P4-5 无令牌遗留测试模式。实测：无令牌/错令牌均 403，正确令牌 200。
2. **Cookie secure 可配置**：`COOKIE_SECURE` 环境变量，HTTPS 部署置 true；本地 HTTP 保持 false，不牺牲任一环境安全性。
3. **Worker 崩溃恢复收紧**：processing 卡死回收阈值 900s→60s（正常任务秒级完成，60s 足够保守）。
4. **测试脚手架修复**：test_p4_5.py / test_p4_5_1.py 的 REPEATABLE READ 快照事务 commit 修复（Worker 为独立进程，测试连接不 commit 读不到其写入）。
5. `.env` 显式 `SESSION_TTL_HOURS=24`；compose 透传新增安全变量。

## 九、当前模型状态与算法局限（如实）

- 动态语义推荐可运行、可追溯，但**离线 Hit@20=0.147 仍低于热门基线 0.2967**——BX 数据集热门效应强，当前语义分未融合热门先验。系统按诚实原则标记：online_usable=0，推荐页热门回退独立标注，不伪装个性化。
- 改进方向（后续工作，不在本阶段）：语义分 × 热门先验融合排序、语义候选扩展。

## 十、尚未解决的问题与未验证项

1. **HTTPS secure Cookie**：本地无 HTTPS 环境未实测，配置项已就绪（标注未验证）。
2. `INTERNAL_API_TOKEN` 正式值在 `.env`（不入库）；`.env.example` 无真实密钥 ✓。
3. 搜索 2 秒级响应可优化（索引），非阻塞问题。
4. AGENTS.md 中 P4-7 范围描述此前标注"待确认"，本次按任务书执行完毕，已同步更新。

## 十一、回归测试结果

| 套件 | 结果 |
|---|---|
| test_p4_5.py（含 P4-4 26 项回归 + 哈希/旧表校验） | 44/44 ✅ |
| test_p4_5_1.py（P4-5.1 五项修复回归） | 38/38 ✅ |
| test_metrics_p4_5_1.py | 10/10 ✅ |
| test_p4_6_e2e.py（P4-6 前后端联调） | 19/19 ✅ |

执行约定（本次实测发现）：P4-5/P4-5.1 回归需先 `docker stop bdprac-20261206-worker-1`——容器常驻 Worker 会与测试的 subprocess Worker 竞争 outbox 任务导致断言时序失败；P4-7 E2E 则必须在 Worker 运行时执行。

## 十二、最终停止声明

按任务书第十三部分：已停止继续开发新功能；未新增推荐算法；未重新训练模型；未调整推荐策略追求指标；系统保持运行状态（10 容器），**停止等待人工最终验收**。

交付物：
- `p4/p4_7/reports/p4_7_final_acceptance_report.md`（本文件）
- `p4/p4_7/reports/p4_7_deployment_guide.md`
- `p4/p4_7/results/p4_7_test_results.json`
- `p4/p4_7/results/p4_7_asset_integrity.json`
- 测试代码：`p4/p4_7/test_p4_7_e2e.py`、`test_p4_7_db_outage_recovery.py`、`test_p4_7_asset_audit.py`、`bigdata-lab/web/test_p4_7_ui.cjs`
