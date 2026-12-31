# AGENTS.md — Agent 快速上手说明

> 本文件写给接手本项目的 AI Agent / 新成员：5 分钟了解项目全貌、环境怎么跑、常用操作和注意事项。

## 1. 项目是什么

**《开放图书评分预测与个性化推荐系统》**——大数据综合工程实训项目（六周、120 课时、十阶段考核）。

- **业务目标**：把约 110 万条开放图书评分，经采集、清洗、建模，变成可查询、可推荐、可解释的 Web 应用。
- **工程主线**（课程统一要求）：采集 → HDFS/Spark → Kafka/Structured Streaming → PyTorch → MySQL → FastAPI → Vue3+ECharts，全部组件运行于本地 Docker Compose。
- **双模型设计**：MLP 评分预测（MAE 0.4845）+ NCF 神经协同过滤个性化推荐（Recall@10 0.5048），按用户状态三入口路由（老用户协同过滤 / 新用户兴趣引导 / 匿名热门榜兜底）。

## 2. 目录地图（整理后）

```
工程项目实习/
├── AGENTS.md                        # 本文件
├── README.md                        # 面向人的项目说明（指标表、进度总表）
├── docs/                            # 十阶段进度文档（阶段1~10，每阶段一篇，与代码同步更新）
├── 第一阶段_需求分析与设计/           # 任务书 docx、项目建议书 docx、需求分析 md、架构图/拓扑图 SVG+PNG、环境搭建说明 docx
├── 项目代码/openlibrary_collector/  # 阶段2爬虫：collect.py + output（原始留样/日志/摘要，已 gitignore）
├── bigdata-lab/                     # ★ 核心工程目录：Docker 环境 + 全部管线代码（见 §3）
├── archive/                         # 归档（gitignore）：原始 BX 数据集 CSV、参考图、其他课题建议书、老师课件
├── output/                          # 历史中间产物备份（gitignore）
└── 汇报与演示材料/                   # 内部材料（gitignore）：班级展示讲稿、演示命令速查、答辩讲稿
```

## 3. bigdata-lab 核心目录

```
bigdata-lab/
├── compose.yaml / compose.host.yaml # 双文件叠加启动（必须两个一起用，见 §4）
├── .env / .env.example              # MySQL 凭据注入（.env 绝不入库）
├── conf/                            # hdfs-site.xml（副本数2）、core-site.xml 等
├── sql/                             # 01-schema.sql、02-features.sql、03_web_tables.sql
├── p_book/spark/                    # 阶段4：clean_bookcrossing.py、clean_openlibrary.py、build_features.py
├── p_book/stream/                   # 阶段5/6：replay_ratings.py、Streaming 统计
├── p_book/model/                    # 阶段7：基准/MLP/NCF 训练评估 + export_recommendations.py（阶段8）
├── app/api.py + app/db.py           # 阶段8后端：FastAPI 约15个接口，DB 连接凭据走环境变量
├── web/                             # 阶段8前端：Vue3 + ECharts 八页面，nginx 反代 /api
├── docker/api/Dockerfile            # api 镜像（基于 bdprac-runtime:3.5.5-host3 + fastapi/uvicorn/pymysql）
├── db_connect.bat                   # 宿主机一键连 MySQL（从 .env 读凭据）
├── spark_demo.py                    # 班级演示用 Spark 一键脚本
└── scripts/                         # 老师 launcher 及辅助脚本
```

## 4. 环境启动与验证（关键命令）

```bash
# 启动全部服务（必须双 compose 文件叠加 + 项目名 + web profile，缺一不可）
# P4-6 起动态推荐闭环（api/worker/frontend）都在 web profile 下
cd bigdata-lab
docker compose -f compose.yaml -f compose.host.yaml -p bdprac-20261206 --profile web up -d

# 状态检查：10 个容器（7 基础 + api + worker + frontend）
docker ps --filter "name=bdprac" --format "table {{.Names}}\t{{.Status}}"

# 验证前端与后端
curl http://127.0.0.1:18080/api/summary     # 前端（nginx 同源反代）
curl http://127.0.0.1:18000/api/summary     # 后端 FastAPI（/docs 有接口文档）
```

- **NameNode 网页**：http://127.0.0.1:19870（Live Nodes 应为 3）
- **MySQL**：宿主机 `127.0.0.1:13316`，库 `practicum`，12 张表；凭据在 `bigdata-lab/.env`（student / root 两套，勿写入任何文件）
- **workspace 工作台**：`docker exec -it bdprac-20261206-workspace-1 bash`——所有 hdfs/spark-submit/python 操作从这里发起

## 5. 关键数据事实（答辩/写文档口径，勿改动）

| 事实 | 数值 | 证据位置 |
|---|---|---|
| BX 原始评分 | 1,149,780 | HDFS /lab/raw/bookcrossing |
| 0 分隐式评分（清洗删除） | 716,109 | MySQL etl_metrics 表 |
| 清洗后显式评分 | 383,793 | bx_ratings_clean 表（383793 行） |
| 书目 / 用户 | 270,930 / 278,189 | bx_books_clean / bx_users_clean |
| Open Library 爬虫 | 2,443 条（2443 进 0 丢弃） | ol_books_clean + etl_metrics |
| Kafka 回放 | 3 分区合计 383,793，零丢失 | bx_replay_stats |
| 特征表 | 7,312 本书（feat_books） | feat_books 表 |
| 推荐结果表 | 3,305 用户 × Top10 = 33,050 行 | t_recommendation（method 列可换模型） |

**清洗规则口径**：只保留 1~10 显式评分；ISBN 正则校验 + 内连接；按 ISBN/用户去重；非法出版年、异常年龄置空。每步数量记账在 `etl_metrics`。

## 6. 注意事项 / 已踩过的坑

1. **compose 必须双文件叠加**：`compose.host.yaml` 钉住了实际镜像（mysql:8.4.11、kafka:4.3.1、hadoop host3 镜像）和新节点的镜像覆盖，只用主文件会触发重拉大镜像。
2. **凭据安全**：所有密码走 `.env` 注入（compose 用 `${VAR:?}` 插值），绝不出现在代码/命令行参数/git 历史。曾用 filter-branch 从历史抹除过含密码日志——不要再犯。
3. **容器网络 `internal: true`**：容器不能出外网。装 Python 包必须在镜像构建时完成（或宿主机下载 wheel 离线装），运行时 `docker exec pip install` 会失败。
4. **PowerShell 5.1 拆参数 bug**：`-h127.0.0.1` 会被拆成 `-h127` + `.0.0.1`，要加引号或用 `--host=` 形式。
5. **Git Bash 路径转换**：`docker exec 容器 /lab/...` 会被 MSYS 转换路径，加前缀 `MSYS_NO_PATHCONV=1`。
6. **fsck 被老师 launcher 禁用**：验证 HDFS 用 `dfsadmin -report` 或 JMX 指标，不要用 `hdfs fsck`。
7. **HDFS 两个 /lab**：容器 Linux 的 `/lab`（挂载的 bigdata-lab，只读）≠ HDFS 的 `/lab`（分布式文件系统）。put 命令从前者读、往后者写。
8. **改动后端 api.py 后**：`docker restart bdprac-20261206-api-1` 即生效（代码是挂载的）；改前端需要宿主机 `npm run build` 后重建 frontend 容器。

## 7. 当前状态与待办（2026-12-30）

- ✅ 阶段 1~8 全部完成（需求/采集/存储/批处理/Kafka/实时/建模/FastAPI+Vue3）
- ✅ **语义推荐子系统 P1~P4-5.1 已完成（见 §9）**：MiniLM 书向量 → 用户画像 → 评估 → 模型登记/接入/动态推荐闭环 + 核心正确性定点修复
- ✅ **P4-6 已完成（Vue 前端接入、用户认证与真实行为交互），当前停在 P4-6 待人工验收**：
  - 认证：PBKDF2 口令（t_platform_user 新列，迁移 004）+ 服务端会话（新表 t_platform_session，HttpOnly Cookie，TTL=SESSION_TTL_HOURS 默认 24h）；接口 /api/auth/register|login|logout|me
  - 身份隔离：platform_user_id 行为事件身份只认会话（伪造 user_id 403、未登录 401）；bx_user_id 需 X-Internal-Token=.env 的 INTERNAL_API_TOKEN（未配置=本地遗留模式，兼容内部测试）
  - 前端：登录/注册页（AuthView）+ 图书搜索/详情/评分/收藏真实行为接入 + 「我的动态推荐」（semantic_interest/popular_fallback 徽标如实标注、任务状态轮询含 merged 追溯）；store/auth.js 统一 postEvent（UUID 幂等）
  - Worker 服务化：compose 新增 worker 服务（bdprac-worker:1-v1，restart=unless-stopped，日志卷 worker_logs，仅 numpy 不碰 torch）
  - 顺手修复：GET /api/books 搜索过滤从未生效的 %s='' 恒真 bug（kw=Harry 从 27 万→834 条）
  - 测试：API E2E 19/19（含 18 项任务书流程）+ 浏览器 UI E2E 11/11（playwright-core+Chrome）+ P4-5 回归 44/44 + P4-5.1 38/38 + 指标 10/10；历史资产零破坏（P4-3 批次/旧 12 表/P1–P3 哈希）
  - 报告：`p4/p4_6/reports/p4_6_implementation_report.md`；纪律：验收通过才进 P4-7，不得自行推进
- 🔜 待办：P4-6/P4-7 人工最终验收 → 阶段 9 集成测试与部署 → 阶段 10 文档与答辩
- ✅ **P4-7 全系统集成测试与最终验收已完成（2026-12-30），当前停在 P4-7 待人工最终验收**：
  - 正式启动命令已修正为 `docker compose ... --profile web up -d`（worker 必需，见 §4）
  - 安全收紧：INTERNAL_API_TOKEN 未配置时 BX 内部身份接口默认拒绝（fail-closed，遗留免认证需显式 INTERNAL_API_LEGACY_MODE=1）；Cookie secure 改为 COOKIE_SECURE 环境变量可配（HTTPS 部署置 true）；.env 显式 SESSION_TTL_HOURS
  - Worker 恢复收紧：processing 卡死回收阈值 900s→60s（容器重启遗留任务 60s 内自动回收重跑，实测生效）
  - 测试：P4-7 API E2E 41/41 + 真实浏览器 UI E2E 13/13 + DB 中断恢复验证 + 资产审计（P4-3 批次/旧 12 表/P1–P3 哈希/59 checkpoint 哈希全部 unchanged，dynamic online_usable=0 保持）+ 历史回归 44/38/10/19 全过；7 个 p46/p47 测试账号清理至 0 残留；合计 167 项通过
  - 执行约定：P4-5/P4-5.1 回归前需 `docker stop bdprac-20261206-worker-1`（容器 Worker 与测试 subprocess Worker 竞争任务）；P4-6/P4-7 E2E 则需 Worker 运行中
  - 交付物：`p4/p4_7/reports/p4_7_final_acceptance_report.md` + `p4_7_deployment_guide.md` + `results/p4_7_test_results.json` + `results/p4_7_asset_integrity.json`
- 💬 评估结论（2026-12-29，v2 泄漏修正后）：动态语义离线 Hit@20=0.1467 低于热门基线 0.2967（v1 口径 0.3000，泄漏小幅度抬高基线已修正；v1 报告的"平均命中 2.10"为笔误，实际 0.21），后续方向是语义分 + 热门先验融合，而非替换
- ✅ **P4-Admin-1 管理员端基础框架已完成（2026-12-30，commit e74c295），停在待人工验收**：t_platform_user 加 role 列（迁移 001 幂等）+ t_admin_audit_log；promote_admin.py 受控提升；require_admin 实时查库授权；/api/auth/me 返回 role；前端 /#/admin 独立布局 5 空页面；API 测试 18 + UI 测试 14（三阶段 anon/user/admin）
- ✅ **P4-Admin-2 管理员端 15 个只读统计 API 已完成（2026-12-31），停在待人工验收**：
  - 15 端点全实现（设计文档 admin_api_design.md v2.1 口径：成功率公式排除 merged、worker 无 alive 字段、GAP-5/6 如实标注、registry 脱敏）
  - 评估资产方案 B：`admin_dashboard/scripts/gen_eval_assets.py` 生成 `assets/eval_summaries.json`（20/20 模型，源文件 sha256 记录），API 白名单只读
  - 性能：coverage 端点 94 万行聚合实测超标 → 按设计 §4.9 采用 60s 内存缓存 + 后台预热（stale-while-revalidate），P95 0.076s；其余端点 P95 ≤1.4s
  - 测试：test_p4_admin_2.py 117/117 + 回归 Admin-1 18 + P4-5 44 + P4-5.1 38 + P4-6 19 + P4-7 41 + 资产审计 OK；测试账号 0 残留
  - 报告：`admin_dashboard/reports/p4_admin_2_implementation_report.md`；纪律：验收通过才进阶段 B（前端 12 张 P0 图表）
- ✅ **P4-Admin-3 管理员后台 12 张 P0 图表已完成（2026-12-31），停在待人工验收**：
  - 5 页面接入真实数据：C1 总览 6 卡；C2/C3 数据分析；C6/C7/C8 用户行为（C8 为 v2.1 全局聚合）；C9/C10/C11/C13 推荐模型；C14/C15 系统运行
  - 真实 API 适配两处（未改后端）：C13 无按日拆分→累计环形+批次条+回退明细；C15 无逐任务散点→P50/P95/Max 分位条+>60s 明细
  - 统一封装：`web/src/admin/{api,useAdminResource,format,chartBase}.js` + `components/{EChart,ChartCard}.vue`（401/403 走既有 refreshAuth→AdminLayout 登录引导/403 页；卸载 dispose + ResizeObserver）
  - 测试：UI 56/56（含数值对 API 逐值比对、空态/500/403/401、实例不重复、控制台零错误、刷新路由）+ 回归 18/117/14/44/38/19/41 + 资产审计 OK；账号 0 残留
  - 报告：`admin_dashboard/reports/p4_admin_3_implementation_report.md` + `reports/screenshots/`；纪律：验收通过才进 P1 图表 / P4-Admin-4
  - 口径核实：C2 与 Stage4 NCF 审计为不同阶段/口径（保留原数，仅在说明中标注来源与差异）；`reports/p4_admin_3_c2_caliber_verification.md`
- ✅ **用户端整体重构 · 阶段 B 已完成（2026-12-31），停在待人工验收**：
  - 新增 `web/src/user/`：`UserLayout` 统一布局（顶部导航 / 用户区 / 页脚 / 暖纸色主题）、`HomeView`（未登录 / 已登录两态，全部真实 API：`/api/summary`、`/api/books`、`/api/me/interest`、`/api/me/recommendations`）、`LoginView`（`/login` `/register`，复用认证与管理员分流）、`ProfileView`、`StageShell` + Library/BookDetail 框架页；共享组件 `BookCover/BookCard/SearchBox/StateBlock/SourceTag`
  - 路由：`/` 首页、`/library`、`/books/:isbn`、`/predict/reputation|personal`、`/recommend`、`/my-books`、`/profile`、`/onboarding`、`/login`、`/register`；`/admin/*` 完全不变
  - 不伪造：新用户无行为时直接展示推荐 / 兴趣空态；G2（我的书架列表）等缺口以缺口状态块如实说明；框架页明确标注阶段与能力边界
  - 测试：阶段 B UI 35/35 + Admin-3 UI 56/56 + Admin-4 UI 35/35 + Admin-1 UI 14/14；临时账号 0 残留；旧 P4-6/P4-7 用户端 UI 测试待阶段 F 重写
  - 报告：`bigdata-lab/model_datasets/user_portal/reports/stage_b_framework_report.md` + `reports/screenshots/stage_b_*.png`；未进入阶段 C
- ✅ **P4-Admin-4（阶段 C）管理员后台 5 张 P1 图表已完成（2026-12-31），停在待人工验收**：
  - 数据分析 C4 三口径稀疏度卡（不合并）、C5 语义/特征覆盖（GAP-3 标「—」）；推荐模型 C12 分组 distinct_books（GAP-6 标「—」，无 TopN 密集度字段不臆造）；系统 C16 小时/日吞吐（按 status 堆叠）、C17 失败原因（脱敏明细、空态）
  - 仅前端改动：`AdminData.vue`/`AdminModels.vue`/`AdminSystem.vue` + 新测试 `web/test_p4_admin_4_ui.cjs` 与 `tests/run_p4_admin_4_ui.py`；后端/数据库/历史资产零改动
  - 测试：P1 UI 34/34 + Admin-3 UI 56/56 + Admin-2 API 117/117 + Admin-1 API 18/18；账号 0 残留
  - 报告：`admin_dashboard/reports/p4_admin_4_implementation_report.md` + `reports/screenshots/admin_*_p1.png`；未进入 C18/P2，等待人工验收

## 8. 文档与代码同步约定

- 每完成一个阶段：更新 `docs/阶段N_*.md`（含验证命令和结果）+ `README.md` 进度表状态，git commit 并 push 到 `github.com/Gao-0102/BookRatingPrediction`（main 分支）。
- 数字口径以 MySQL 表和脚本代码为准，文档引用时保持与 §5 一致。
- 给老师看的正式文档放 `第一阶段_需求分析与设计/` 或 `docs/`；内部讲稿放 `汇报与演示材料/`，不入库。

## 9. 语义推荐子系统（`项目代码/model_datasets/stage_semantic`，接手必读）

**纪律（比代码更重要）**：分阶段推进，每阶段任务书 → 实施 → 测试 → 交付报告 → **停止等人工验收**，验收通过才进下一阶段；任何改动不得破坏历史资产（P1–P3 哈希、P4-3 批次、旧 12 表快照有基线，改动后必须复验）。

| 阶段 | 内容 | 验收报告 |
|---|---|---|
| P1 | MiniLM 编码 36,044 本书 → `embeddings/book_embeddings.npy`(384 维) | `stage_semantic/reports/p1_encoding_report.md` |
| P2 | 用户语义画像（读过的书向量加权均值）→ 全员 Top-20 | `stage_semantic/reports/p2_validation_report.md` |
| P3 | 语义推荐离线评估（E1/E2/E3，对比 popular/随机） | `stage_semantic/p3_*.md`（评估计划/指标定义/修订报告） |
| P4-0 | P4 总体设计（10 张新表、10 条 API、P4-1~P4-7 路线） | `p4/p4_0/reports/` |
| P4-1 | 模型资产登记 `t_model_registry`（19 条，含 adapters） | `p4/registry/` |
| P4-2 | 10 张新表建表 + 登记初始化 | `p4/p4_2/` |
| P4-3 | Popularity 批次 940,400 条 + Semantic Static 706,120 条入库 | `p4/p4_3/` |
| P4-4 | FastAPI 只读推荐接口 5 个（26 项测试） | `p4/p4_4/` |
| P4-5 | 行为驱动动态推荐闭环（POST /api/events → 兴趣聚合 → Outbox → 宿主机 Worker → 新批次 → API 可查，43/43 测试） | `p4/p4_5/reports/` |
| P4-5.1 | 核心正确性定点修复（状态型收藏/评分 t_user_book_state、并发 ODKU 防死锁、Outbox merged、负向兴趣 λ=0.5、评估 v2 泄漏修正；38+43+26+10 测试全过） | `p4/p4_5/reports/p4_5_1_fix_report.md` |
| P4-6 | Vue 前端接入 + 用户认证/身份隔离 + Worker 服务化（迁移 004 会话表；/api/auth/*；行为接口只认会话身份，BX 身份需内部令牌；compose worker 服务；API E2E 19 + UI E2E 11 + 回归 44/38/10 全过） | `p4/p4_6/reports/p4_6_implementation_report.md` |
| P4-7 | 全系统集成测试与最终验收（正式启动命令含 --profile web；令牌 fail-closed 收紧；Worker 恢复 900s→60s；API E2E 41 + 浏览器 UI E2E 13 + DB 中断恢复 + 资产审计全 unchanged + 测试数据清理至 0；合计 167 项通过） | `p4/p4_7/reports/p4_7_final_acceptance_report.md` |
| P4-Admin-1 | 管理员端基础框架（role 列迁移 001 + promote_admin.py 受控提升 + require_admin 实时授权 + 前端 /#/admin 5 空页面；API 18 + UI 14 测试） | `bigdata-lab/model_datasets/admin_dashboard/reports/p4_admin_1_implementation_report.md` |
| P4-Admin-2 | 管理员端 15 个只读统计 API（v2.1 口径；评估资产方案 B `assets/eval_summaries.json`；coverage 60s 缓存补救；117 项测试 + 回归 18/44/38/19/41 + 资产审计 OK） | `bigdata-lab/model_datasets/admin_dashboard/reports/p4_admin_2_implementation_report.md` |
| P4-Admin-3 | 管理员后台 12 张 P0 图表（C1/C2/C3/C6/C7/C8/C9/C10/C11/C13/C14/C15 接入真实 API；EChart+ChartCard 统一封装；UI 56 项 + 回归 18/117/14/44/38/19/41 + 资产审计 OK） | `bigdata-lab/model_datasets/admin_dashboard/reports/p4_admin_3_implementation_report.md` |
| P4-Admin-4 | 管理员后台 5 张 P1 图表（C4 三口径稀疏度 / C5 语义覆盖 / C12 分组覆盖 / C16 吞吐 / C17 失败原因；P1 UI 34 项 + 回归 56/117/18 全过；仅前端改动） | `bigdata-lab/model_datasets/admin_dashboard/reports/p4_admin_4_implementation_report.md` |
| UserPortal-A | 用户端重构阶段 A：现状盘点、新信息架构与 API 缺口清单（G1–G8），仅文档 | `bigdata-lab/model_datasets/user_portal/reports/stage_a_inventory_and_design.md` |
| UserPortal-B | 用户端重构阶段 B：UserLayout + Hash 路由 + 首页（游客/登录真实数据）+ 登录注册个人中心 + 统一组件库 + 7 页面框架壳；UI 35/35 + 管理端回归 56/35/14 全过；仅前端改动 | `bigdata-lab/model_datasets/user_portal/reports/stage_b_framework_report.md` |

- **关键事实**：动态模型 `rec.semantic_dynamic` 状态 evaluated/registered（离线 Hit@20=0.147 未过热门基线 0.300，不声称优于基线）；search 事件经书名/作者 LOCATE 匹配映射为图书兴趣（不在容器装 MiniLM）；Worker 已服务化为容器 `bdprac-worker`（`--loop 5`，仅 numpy；本地调试仍可宿主机 `python p4/p4_5/recommendation_worker.py --loop`）；MySQL 新增 10 张 `t_*` 表；P4-5 隔离测试用户 888801–888805/p45_test_platform 为设计保留数据（p46/p47 测试账号验收后已清理）。
- **需求/设计/评估三份正式文档**在 `docs/图书个性化推荐*.md`（V1.1）。
- `p4/p4_5/test_p4_5.py` 一键回归（43 项，含 P4-4 回归与历史哈希校验）；MySQL 库 `practicum`，凭据 `bigdata-lab/.env`。
