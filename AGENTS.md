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
# 启动全部服务（必须双 compose 文件叠加 + 项目名，缺一不可）
cd bigdata-lab
docker compose -f compose.yaml -f compose.host.yaml -p bdprac-20261206 up -d

# 状态检查：7 个基础容器（namenode + datanode×3 + mysql + kafka + workspace）
# 阶段8 另有 api、frontend 两个容器（--profile web）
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

## 7. 当前状态与待办（2026-12-22）

- ✅ 阶段 1~7 全部完成（需求/采集/存储/批处理/Kafka/实时/建模）
- ✅ 阶段 8 主体完成：FastAPI 约 15 接口 + Vue3 八页面 + 推荐导出链路（当前 method=popularity 基线）
- 🔜 阶段 9 集成测试与部署：链路联调、异常处理、部署演示
- 🔜 阶段 10 文档与答辩：项目报告、操作说明
- 💬 讨论中未定案的模型升级方向：爬虫扩展（按建模书目 ISBN 定点抓简介/封面/获奖）→ sentence-transformers 编码书向量 → 内容双塔 DSSM / DeepFM；备选开源框架 RecBole（多模型统一对比）。**架构已解耦：换模型只需重跑 `export_recommendations.py` 刷新 t_recommendation，接口与前端零改动。**

## 8. 文档与代码同步约定

- 每完成一个阶段：更新 `docs/阶段N_*.md`（含验证命令和结果）+ `README.md` 进度表状态，git commit 并 push 到 `github.com/Gao-0102/BookRatingPrediction`（main 分支）。
- 数字口径以 MySQL 表和脚本代码为准，文档引用时保持与 §5 一致。
- 给老师看的正式文档放 `第一阶段_需求分析与设计/` 或 `docs/`；内部讲稿放 `汇报与演示材料/`，不入库。
