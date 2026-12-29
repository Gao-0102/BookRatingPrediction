# 阶段七：系统集成实施计划（修订版 v2）

- 初版：2026-12-27（UTC+8）
- 修订：2026-12-27（UTC+8），依据《阶段七实施前置审查报告》逐项修正
- 依据：`stage7_system_audit.md`（现状与实测缺陷）、`stage7_module_matrix.md`（差距矩阵）、阶段七实施前置审查实测结果
- 状态：**规划文档（v2 修订），不是开工记录**。本次仅修改本目录三份 Markdown；未执行 P0，未修改业务代码、数据库、模型、容器、依赖、Compose 或环境变量。
- 修订原则：以实际源码、真实文件、真实数据库与运行环境为准；未验证的事项一律标注“未核实”，不写成已完成。

---

## 0. 修订摘要（相对 v1 的变化）

| # | v1 问题 | v2 修订 |
|---|---|---|
| 1 | 未把 `/api/books` 关键词过滤失效写入计划 | 列为 P2 第一项：移除 `WHERE %s='' OR ...` 恒真写法；`rows` 与 `total` 共用同一过滤条件；`page>=1`、`1<=size<=100`；四条回归用例 |
| 2 | 事件幂等依赖 `INSERT IGNORE` + `rowcount==0` | 改为捕获 `pymysql.err.IntegrityError`，仅错误码 1062 且命中 `PRIMARY`/唯一键才判重复；其他约束错误按真实错误回滚；事件、副作用、Outbox 同一事务，提交成功才返回成功 |
| 3 | 兴趣权重用增量加减（`favorite_remove -3` 下限 0） | 改为 **由事实表 + 当前状态表全量确定性重算**（策略 `interest_v1`），收藏/评分以当前状态为准，取消收藏无减法漂移；流只做触发；记录 `policy_version` |
| 4 | 分钟统计“批内计数 upsert” | 每个 `foreachBatch` 对批次涉及的 `window_start`，以 `t_behavior_event` 全量重算该 UTC 分钟窗口后 Upsert；覆盖多微批、晚到、重放、重启 |
| 5 | Outbox `next_retry_at` 无默认值且无轮询索引，pending 选不出 | `DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)`；索引 `(status,next_retry_at)`；定义退避/最大重试/死信 `dead`/人工重入/条件更新与重复投递幂等 |
| 6 | `is_current` 唯一维度只有 `(subject_type, method)` | 改为生成列 `current_key = IF(is_current=1, CONCAT(subject_type,'|',method,'|',subject_scope), NULL)` + UNIQUE；补 `activated_at`、`superseded_by`、批次状态与事务切换、失败不覆盖 current |
| 7 | 注册表验收“≥9 条”与 8 条种子不符；`role` 含 `active` 与 `status` 语义冲突；P1 想把无批次的 LightGCN 设为服务默认 | 固定 8 条种子（逐条按模型名检查，验收 ≥8）；`role` 只表用途（baseline/production_candidate/experiment/rating_model），`status` 只表生命周期（registered/active/disabled/retired）；P1 默认 Popularity，LightGCN 仅 `registered`；路径统一为仓库根相对路径、`/` 分隔 |
| 8 | 缺首个管理员初始化与登录安全要求 | 受控一次性脚本 `init_admin.py`（交互或安全环境变量传口令、已存在 admin 即拒绝、无默认口令）；补充 PBKDF2、登录轮换 session、只存 token 哈希、登出吊销、Cookie 属性、CSRF、失败锁定、用户名归一化、口令强度、可信代理判断 |
| 9 | ISBN 映射写成“覆盖全部 2,443 本” | 改为如实口径：2,443 条 OL；978 可转 2,367；979 共 76 条不转；未过滤校验位时实测命中 BX 214（做校验位过滤后以 seed 报告为准并在差异时说明）；变体 627 未确认不计入；API 如实返回未匹配 |
| 10 | OL 扩展集（5,040 本）与磁盘事实不符 | 本轮**不导入**、不改 `ol_books_clean`；登记为待单独审批的离线增强数据集；页面文案写“在线数据库尚未收录” |
| 11 | BX 覆盖范围/回退判定未定义 | LightGCN 导出 47,020 图内 warm 用户；接口按“当前批次是否有该 subject 的明细行”判断命中；不在批次内回退 Popularity（批次或统一 SQL 兜底），不返回空列表；47,020 不是平台注册用户 |
| 12 | 排除口径只说“训练交互” | 产品展示排除：用户在 `bx_ratings_clean` 的**全部**已评分图书（非仅训练正样本）+ 当前已收藏；明确不改变阶段五/六离线评估；图外图书不参与 LightGCN 排序，走兜底/新书入口 |
| 13 | 训练映射文件未哈希固定、未做加载兼容性验证 | P0 清单与 P4-A 输出断言同时覆盖 checkpoint、映射、训练 CSV、模型代码与图构建脚本 md5/sha256；P4-A 先做**只读加载兼容性检查**（宿主机 Py3.11/torch 2.11 加载阶段五 ckpt 尚未验证） |
| 14 | 未规定时区 | 全链路 UTC：`DATETIME(3)` 存 UTC；数据连接执行 `SET time_zone='+00:00'`；API 输入输出 ISO8601（输出带 `Z`）；Spark 分钟窗口按 UTC |
| 15 | 匿名事件无限流 | 进程内限流（IP / anon_id）、请求体大小上限、字段长度上限、单会话事件上限；明确“进程内限流非跨实例全局” |
| 16 | Relay / Spark 作业启动、日志、恢复未定义 | 逐项写明命令、`--once/--loop`、日志写 `/checkpoints/logs/`、退出恢复方式、checkpoint 目录唯一且不随意删除；Kafka topic 显式创建 3 分区；新 topic 端到端属 P3 验收 |
| 17 | 资源约束只写两条 | 写入 10 条硬规则（内存 0.40GB / 磁盘 26GB、三任务严格串行、不清理 Docker 缓存、不改 MySQL 配置、不触碰 cinelab、分块打分、build 后必须重建 frontend 镜像、API 改后必须重启 api 容器、重启/构建在阶段获批后执行） |
| 18 | `t_metric_cache` 与进程内缓存二选一未定 | 定为**仅进程内 TTL 30s 缓存**（`app/cache.py`，带 `generated_at`），不建 `t_metric_cache`；在文档中写明单进程局限 |
| 19 | P3 一个阶段混接收与流 | 拆为 P3-A（事件/事务/幂等/Outbox）与 P3-B（Relay/Spark/重算） |
| 20 | P4 一个阶段混导出与接口 | 拆为 P4-A（兼容性验证/导出/批次）与 P4-B（推荐接口/兜底/模型管理） |
| 21 | 前端在 P2–P5 反复改与构建，内存风险高 | 前端页面改造集中到 P5 一次构建、一次重建 frontend 镜像；P2–P4 以 curl/脚本验收后端 |
| 22 | P0 未写清只做基线 | P0 仅：建 `stage7_integration/`、SHA-256 清单（路径/大小/修改时间/哈希，覆盖范围列明）、MySQL 逻辑备份、`web/dist` 备份；不改库、不重启、不改业务码、不 `git clean` |

---

## 1. 总体原则与已核实环境事实

### 1.1 原则

1. **增量叠加**：新增表、新增路由模块、新增页面/区块、新增离线脚本；对既有 `app/api.py` 只做缺陷修复级小改；不重构、不换技术栈。
2. **只读保护**：阶段一至六产物（数据/模型/脚本/报告）只读；不重训、不覆盖 checkpoint、不写 `bx_ratings_clean`、不删除/覆盖 `t_recommendation` 与 `model_metrics`。
3. **诚实数据**：页面与接口只输出真实表聚合或标注来源的值；空即 0/暂无；历史回放与平台行为物理分离；不把验证集指标写成测试指标；不把 MCCLK 适配版写成原版。
4. **两套用户隔离**：平台账号（新表自增 ID）与 BX 用户（`bx_*` / `t_user_profile` / `t_recommendation` 中的 `user_id`）永不混用、不按数值比较；`t_recommendation` 仅作 BX 历史演示保留。
5. **模型定位**：Popularity = 基线与冷启动兜底（P1 初始默认）；LightGCN = 主要生产候选（P4 批次就绪并通过管理校验后才激活）；MCCLK E1/E2/E4/E5 = 实验登记、禁止设默认；NCF = 实验、不默认；MLP = 评分预测模型、不参与推荐排序；E3 不实施。
6. **零新依赖**：Python 只用标准库 + 镜像/宿主机已有包（容器 `fastapi/uvicorn/pymysql/kafka-python/pyspark`；宿主机 Python 3.11 已有 `torch/numpy/pandas/pymysql`）；前端只用已有 `vue/echarts/vite`；默认不改 Compose 服务定义。

### 1.2 已核实事实（前置审查实测摘要，详见前置审查报告）

| 项 | 实测 |
|---|---|
| 宿主内存 / 磁盘 | 物理 15.75GB，可用约 **0.40GB**；C 盘可用约 **26GB**（94% 已用）；Docker 镜像+卷+构建缓存约 13GB（不清理） |
| GPU | RTX 4050 Laptop 6GB，空闲约 5.8GB（未加载 checkpoint 验证） |
| API 容器 | Python 3.10.22；`fastapi 0.162.5`、`uvicorn 0.54.0`、`PyMySQL 1.1.1`、`kafka-python 2.0.2`、`pyspark 3.5.5`；**无 torch/numpy/pandas**；512MiB/0.5 核；`/lab:ro`；启动无 `--reload` |
| workspace 容器 | Python 3.10.22；`kafka-python 2.0.2`、`PyMySQL 1.1.1`、`pyspark 3.5.5`；无 torch；3GiB/2 核；`/lab:ro`、`/checkpoints:rw`（现 30MB）；`/opt/spark/bin/spark-submit`、`/opt/hadoop/bin/hdfs`（不在 PATH） |
| Spark / Kafka | Spark 3.5.5（Scala 2.12.18），`spark-sql-kafka-0-10_2.12-3.5.5.jar` 与 `spark-token-provider-kafka-0-10_2.12-3.5.5.jar` 已存在；Broker `apache/kafka:4.3.1`（compose.host.yaml 覆盖）；现有 2 个 topic；`KAFKA_AUTO_CREATE_TOPICS_ENABLE=false`；无活跃 consumer group；单 broker、RF1 |
| MySQL | 8.4.11，库 `practicum`，12 张表，全部 InnoDB/utf8mb4；`student@%` 有 `practicum.*` ALL；`innodb_buffer_pool_size=128MB`、`max_connections=151`、`time_zone=SYSTEM`（**不得改配置**） |
| 宿主机 Python | `C:\Users\高静雯\AppData\Local\Programs\Python\Python311\python.exe` 3.11.3；`torch 2.11.0+cu126`、`numpy 2.2.6`、`pandas 2.2.2`、`pymysql 1.1.1`（因此导出可直接 PyMySQL 写库，CSV+LOAD DATA 仅作退路） |
| 宿主机 Node | v22.23.4 / npm 10.9.9；`web/node_modules` 已有 vue 3.5.13、echarts 5.6.0、vite 6.0.7、@vitejs/plugin-vue 5.2.1 |
| 阶段五 LightGCN | `项目代码/model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt`，36,510,057 B；md5 `d292a1fd0af4a2a35a31b767bf7cf2da`；sha256 `787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea`；训练正样本 213,559（md5 `8ff573052adbcd4f898dc54d7042f083`）；图 47,020 用户 × 95,591 图书；`models/lightgcn.py` md5 `c18ad0654d5f0c98b7362f03b39381c9`；`graph_builder.py` md5 `545d445c7da5e44f3089a65601d1d7cf`；`data_loader.py` md5 `4771d6337dca415ab8cf883362b39b71`；映射在 `stage4_ncf/mappings/`：`user_id_map.json`（68,160 条，md5 `e75b98e9216a42f40571bc7ba500895a`）、`book_id_map.json`（149,734 条，md5 `4848f985b02adca28b4c628f037fba43`）。**checkpoint 内部 state_dict 结构未加载（未核实）** |
| 阶段六 MCCLK | 四组 `best_checkpoint.pt` 存在且 md5 与 `final_test_v2_1/checkpoint_manifest.json` 一致（E1 `b551a1f0…` 49,562,992 B、E2 `2e552f5e…` 49,546,608 B、E4 `33ec31e8…` 49,565,168 B、E5 `c6843034…` 48,199,280 B）；test E1 0.487349/0.333341、E2 0.520825/0.324188、E4 0.487738/0.333740、E5 0.541650/0.363113；val 见各 `summary.json`（E5 0.5476/0.3744）；E3 无目录 |
| OL / ISBN | `ol_books_clean` 2,443 行全 13 位（978：2,367；979：76）；`average_rating` 全 NULL；无 description/cover 列；直接等值 JOIN `bx_books_clean` 命中 0；标准 13→10 换算实测命中 **214**；`feat_books` 7,312 行、`ol_enriched=1` 仅 26 行；`etl_metrics` 的 `ol_enriched_books=627` 为变体口径（**未确认**，不计入映射） |
| OL 扩展集（磁盘） | `项目代码/openlibrary_collector/expanded_dataset/`：约 5,040 本去重、2,803 条简介、含 cover_url；**未入 MySQL**（本轮不导入） |
| 现有 12 表精确行数 | `bx_books_clean` 270,930；`bx_ratings_clean` 383,793；`bx_users_clean` 278,189；`ol_books_clean` 2,443；`feat_books` 7,312；`etl_metrics` 27；`model_metrics` 10（无 LightGCN/MCCLK）；`t_user_profile` 68,089（≥20：3,305；≥50：1,180）；`t_recommendation` 33,050（仅 popularity，3,305×10）；`bx_replay_stats` 39；`batch_stats` 3；`stream_stats` 3 |
| 前端部署 | `web/Dockerfile` 为 `COPY dist`；frontend 容器无源码挂载；`npm run build` 后**必须重建 frontend 镜像并重建容器**才生效 |
| API 部署 | `api` 以 `/lab:ro` 挂载宿主机 `bigdata-lab/`；改宿主机代码后**必须重启 api 容器**才加载 |

### 1.3 时间与时区约定（强制）

- 所有平台时间列用 `DATETIME(3)`，**一律存 UTC**；禁止存本地时间。
- `event_time`：客户端事件发生时间，接收时转换为 UTC 存储；`received_at`：服务端接收时刻（UTC）；`clock_skew_ms = received_at − event_time`，明显超前（>5 分钟）拒绝（400），回退偏差记录但不丢弃。
- 数据连接初始化执行 `SET time_zone='+00:00'`（`app/db.py` 的连接辅助函数与所有离线脚本统一），保证 `CURRENT_TIMESTAMP(3)`/`NOW(3)`/`UTC_TIMESTAMP(3)` 语义一致；时间值优先由 Python 生成 UTC 传入。
- API 输入接受 ISO8601（带偏移或 `Z`），输出统一 UTC 且带 `Z`（如 `2026-12-27T12:00:00.000Z`）。
- Spark 分钟窗口 `window_start = date_trunc('minute', event_time)`（UTC），统计写入 `t_behavior_stats_minute` 的 `window_start` 不带时区、按 UTC 解释。
- 历史回放 `bx_replay_stats` 的模拟时间口径保持原样，不与平台事件混算。

### 1.4 资源约束（写入执行纪律，10 条）

1. 每个高资源任务（P4-A 导出、P3-B Spark、P5 `npm run build`/镜像构建）开始前检查可用内存与 C 盘余量并记录输出；任一不足即暂停并报告。
2. LightGCN 导出、Spark 流任务、npm build/镜像构建 **三者严格串行**，禁止并行。
3. 不清理 Docker 镜像/容器/卷/构建缓存来腾空间。
4. 不调整共享 MySQL 配置（buffer pool、max_connections 等保持原样）。
5. 不触碰 `cinelab` 容器、文件、数据、日志。
6. P4-A 导出必须分块打分（user chunk ≤512；建议 256），不得一次性构造全量用户×图书矩阵；单块 512×95,591 float32 ≈196MB，仅作估算，按实测内存调整。
7. P5 构建成功后必须重建 frontend 镜像并重建容器部署，不能只 `npm run build`；`web/dist` 已在 P0 备份。
8. 修改宿主机 `bigdata-lab/app/**` 后必须重启 `bdprac-20261206-api-1` 才生效；修改前端源码后按第 7 条部署。
9. 所有容器重启、镜像构建、容器重建操作，仅在该阶段正式启动并获准范围内执行，并在阶段报告中记录命令与时间。
10. Kafka 在 `streaming` profile、api/frontend 在 `web` profile；若需重启 Compose，必须带 `--profile streaming --profile web`（且仅在该阶段获批后）。

### 1.5 本阶段明确不做

1. 不重训任何模型、不调参、不重选 checkpoint、不启动 E3。
2. 不修改阶段一至六脚本/数据/模型/报告；不覆盖阶段五/六 checkpoint。
3. 不向 `bx_ratings_clean`、`bx_books_clean`、`bx_users_clean`、`ol_books_clean`、`t_user_profile`、`t_recommendation`、`model_metrics` 写入或修改。
4. 不安装/升级 Python 或 npm 依赖；不修改现有 `compose.yaml`、`compose.host.yaml`、`.env`（若后续确需环境变量，单独提出最小改动审批，不在本计划默认动作内）。
5. 不导入磁盘上的 Open Library 扩展集（5,040 本）；不新增 description/cover 列。
6. 不伪造封面、简介、评论或任何业务统计数字；不把图外图书说成模型排序结果。

---

## 2. 目标架构

```
[Vue3 前端（同源 /api，nginx 反代）]
   │
   ▼
[FastAPI api 容器 512MiB：只查表 / 写业务表，不加载 torch]
   ├─ 既有只读接口（保留，P2 修缺陷）
   ├─ 新增：auth / me / events / recommend(bx|me|popular) / models / stats / admin
   ├─ 写路径（同一事务）：业务状态表（评分/收藏） + t_behavior_event + t_event_outbox
   ├─ 读路径：t_rec_batch(current, 按 subject_type+method+subject_scope 隔离) + t_rec_item
   └─ 兜底/规则：统一口径 Popularity SQL（无批次/图外/冷启动时使用）
        ▲
        │ 离线写入（不在 API 容器推理）
[离线脚本（宿主机 Python 3.11 只读 checkpoint）]
   ├─ export_lightgcn.py：md5/sha256 断言 → 复现 graph_builder 局部索引 → 分块打分 → 排除全部已评分 → Top-20
   │      → 写 t_rec_batch(building) + t_rec_item → 校验 → ready；独立 activate 步骤切 current
   └─ export_popularity.py：统一口径批次（与 API 兜底同定义）
        ▲
[MySQL practicum（12 旧表只读 + 16 新表）]
        ▲ 轮询 outbox（workspace，kafka-python）
        │
[Kafka: platform-behavior-events-v1（显式创建，3 分区，RF1）]
        │
[Spark Structured Streaming（workspace，foreachBatch 在 driver 用 pymysql）]
   └─ 每个批次：① 按事件表全量重算受影响 UTC 分钟窗口 → Upsert 分钟统计
                ② 对受影响平台用户全量重算 t_user_interest（interest_v1）
                ③ 标记 t_rec_dirty_user
   └─ 独立重算脚本：recompute_behavior_stats.py / recompute_user_interest.py（对账/修复）
```

- 说明 1：Spark driver 侧 `foreachBatch` 通过 **pymysql**（workspace 已有）访问 MySQL，不依赖 MySQL JDBC 驱动（本次未核实 Spark jars 中是否有 MySQL JDBC，因此不采用 JDBC 方案）。Spark 只负责 Kafka offset/checkpoint 与批次触发；业务正确性由“从事实表全量重算”的幂等逻辑保证。
- 说明 2：`t_metric_cache` **不建**；API 用进程内 TTL 30s 缓存（`app/cache.py`），响应带 `generated_at`。单进程有效，非跨实例缓存，文档中如实说明。

---

## 3. 分阶段实施计划

> 修订后顺序：P0 → P1 → P2 → P3-A → P3-B → P4-A → P4-B → P5 → P6。每个阶段结束提交验收材料并**停下等待人工验收**，不得自动进入下一阶段。P3-B/P4-A/P5 涉及高资源任务，按 1.4 执行。

### P0 基线固化（只做基线，不动业务）

**目标**：在动任何代码前锁定不可变基线与回滚材料。

- **做**：
  1. 新建 `项目代码/stage7_integration/`（含 `baseline/`、`audit/`、`sql_seed/`、`serving_export/`、`tests/`、`reports/` 子目录骨架；P0 只建目录与基线文件）。
  2. 生成 `stage7_integration/baseline/pre_change_manifest.json`：逐文件记录 `path`（相对 `工程项目实习/`，`/` 分隔）、`size_bytes`、`mtime`、`sha256`（同时可选 md5）。**覆盖范围**：
     - 平台代码与配置：`bigdata-lab/app/**`、`bigdata-lab/sql/**`、`bigdata-lab/p_book/**`、`bigdata-lab/web/src/**`、`bigdata-lab/web/dist/**`、`bigdata-lab/web/package.json`、`bigdata-lab/web/package-lock.json`、`bigdata-lab/docker/**`、`bigdata-lab/requirements*.txt`、`bigdata-lab/compose.yaml`、`bigdata-lab/compose.host.yaml`、`bigdata-lab/.env.example`（**不记录 `.env` 内容**）；**排除 `web/node_modules/**`**。
     - 阶段五（`项目代码/model_datasets/stage5_lightgcn/**`，含 `checkpoints/lightgcn_final.pt`、`models/lightgcn.py`、`graph_builder.py`、`data_loader.py`、`data/train_positive.csv`、`data/validation_positive.csv`、`data/test_positive.csv`、`data/eval_candidates_*.pkl`、`reports/**`、`stage5_lightgcn.py`）。
     - 阶段六（`项目代码/model_datasets/stage6_mcclk/**` 关键文件：四组 `best_checkpoint.pt`、`config_used.json`、`summary.json`、`grid_summary.json`、`formal_training_manifest.json`、`final_test_v2_1/**`、模型代码与采样器）。
     - 阶段四映射（`项目代码/model_datasets/stage4_ncf/mappings/user_id_map.json`、`book_id_map.json`；以及 `stage4_ncf/models/**`、`reports/**`）。
     - 阶段三评分模型关键产物索引（`stage3_text/models/**`、`model_experiments/rating_prediction/**` 中登记所需文件；只登记路径/哈希，不改动）。
  3. MySQL 逻辑备份：`mysqldump`（容器内执行，凭据由容器环境变量提供，不打印、不落盘到日志）导出 `practicum` 全库到 `stage7_integration/baseline/mysql_dump_practicum_before.sql`，并记录文件 sha256。只读操作，不改库。
  4. 备份当前 `bigdata-lab/web/dist` 到 `stage7_integration/baseline/web_dist_before/`。
  5. `stage7_integration/audit/check_protected.py`：读取 manifest 复核 sha256，输出新增/缺失/变更差异（退出码非 0 表示有变更）。
- **明确不做**：不改数据库；不重启/不重建容器；不改任何业务代码；不清理 Git 未跟踪文件；不执行 `git clean`；不假定未跟踪文件无用；不改 Compose/`.env`。
- **验收标准**：
  1. `pre_change_manifest.json` 存在且覆盖上列范围，条目数 > 0，抽查 `lightgcn_final.pt`、四组 MCCLK checkpoint、两个映射 JSON、`train_positive.csv` 的 sha256 与前置审查实测一致（不匹配即停止并报告）。
  2. `mysql_dump_practicum_before.sql` 存在且非空，sha256 已记录；`web_dist_before/` 文件数与 `dist` 一致。
  3. `check_protected.py` 立即运行结果为 0 差异。
  4. 现有 12 表行数与 P0 前一致（只读 `COUNT` 记录进验收 JSON）。
- **依赖**：无。

---

### P1 平台表、模型注册表、系统配置、ISBN 映射（纯新增）

**目标**：用纯新增表承载阶段七全部新实体；现有 12 张表结构与数据零改动。

#### 3.1 新增 DDL：`bigdata-lab/sql/04_platform_tables.sql`（新文件；`01/03` 不改；`CREATE TABLE IF NOT EXISTS`；InnoDB / utf8mb4 / `utf8mb4_0900_ai_ci`）

> 所有 `DATETIME(3)` 按 UTC 解释；以下时间默认值依赖连接 `time_zone='+00:00'`（P2 在 `db.py` 统一设置；离线脚本同样设置）。

| 表 | 关键字段与约束 | 说明 |
|---|---|---|
| `t_platform_user` | `id BIGINT AI PK`；`username VARCHAR(32) NOT NULL`；`username_norm VARCHAR(32) NOT NULL UNIQUE`；`password_hash VARCHAR(255) NOT NULL`；`display_name VARCHAR(64) NULL`；`role ENUM('user','admin') NOT NULL DEFAULT 'user'`；`status ENUM('active','disabled') NOT NULL DEFAULT 'active'`；`failed_login_count INT NOT NULL DEFAULT 0`；`locked_until DATETIME(3) NULL`；`created_at DATETIME(3) NOT NULL`；`last_login_at DATETIME(3) NULL`；`password_changed_at DATETIME(3) NULL` | 平台账号主表，独立 ID 空间；`username_norm` 归一化唯一键（trim + 小写） |
| `t_platform_session` | `token_hash CHAR(64) PK`（token 的 SHA-256 hex）；`user_id BIGINT NOT NULL`；`created_at DATETIME(3) NOT NULL`；`expires_at DATETIME(3) NOT NULL`；`revoked_at DATETIME(3) NULL`；`client_ip VARCHAR(45) NULL`；`INDEX(user_id, expires_at)` | 只存 token 哈希，不存明文；TTL 默认 168h（配置） |
| `t_platform_profile` | `user_id BIGINT PK`；`display_name VARCHAR(64) NULL`；`bio VARCHAR(255) NULL`；`preferred_tags JSON NULL`；`updated_at DATETIME(3) NOT NULL` | 用户基本信息/偏好；`preferred_tags` 为 `[{"type":"author|publisher|subject","value":"..."}]`，服务端校验数量与长度 |
| `t_platform_rating` | `user_id BIGINT`、`isbn VARCHAR(20)`、`rating TINYINT NOT NULL`（CHECK 1..10）、`created_at`、`updated_at`、`PK(user_id, isbn)`、`INDEX(isbn)` | 平台评分，独立于 `bx_ratings_clean` |
| `t_user_favorite` | `user_id BIGINT`、`isbn VARCHAR(20)`、`created_at DATETIME(3)`、`PK(user_id, isbn)`、`INDEX(isbn)` | 当前收藏状态（历史以事件表为准） |
| `t_behavior_event` | `event_id CHAR(36) PK`；`event_type VARCHAR(32) NOT NULL`（应用白名单：`search`,`book_view`,`favorite_add`,`favorite_remove`,`rate`,`rec_click`，不用 ENUM 以便扩展且避免 ALTER）；`actor_type ENUM('platform_user','anonymous') NOT NULL`；`actor_id BIGINT NULL`；`anon_id CHAR(36) NULL`；`session_key VARCHAR(64) NULL`；`book_isbn VARCHAR(20) NULL`；`query_text VARCHAR(200) NULL`；`rating TINYINT NULL`；`payload JSON NULL`；`event_time DATETIME(3) NOT NULL`；`received_at DATETIME(3) NOT NULL`；`clock_skew_ms INT NULL`；`source VARCHAR(16) NOT NULL DEFAULT 'web'`；`INDEX(actor_type, actor_id, received_at)`、`INDEX(actor_type, anon_id, received_at)`、`INDEX(event_type, received_at)`、`INDEX(book_isbn, event_type)`、`INDEX(received_at)` | 平台行为唯一事实源；主键保证幂等；约束在应用层校验（`platform_user` 必带 `actor_id`，`anonymous` 必带 `anon_id`） |
| `t_event_outbox` | `id BIGINT AI PK`；`event_id CHAR(36) NOT NULL`；`topic VARCHAR(64) NOT NULL`；`payload JSON NOT NULL`；`status ENUM('pending','published','dead') NOT NULL DEFAULT 'pending'`；`attempts INT NOT NULL DEFAULT 0`；`next_retry_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)`；`published_at DATETIME(3) NULL`；`last_error VARCHAR(255) NULL`；`created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)`；`UNIQUE(event_id)`；`INDEX(status, next_retry_at)` | 与事件同事务写入；见 §4.4 状态机 |
| `t_behavior_stats_minute` | `window_start DATETIME(3) NOT NULL`（UTC 分钟整点）；`event_type VARCHAR(32) NOT NULL`；`n INT NOT NULL`；`updated_at DATETIME(3) NOT NULL`；`PK(window_start, event_type)` | 由流/批以事实表全量重算维护，见 §4.3 |
| `t_user_interest` | `user_id BIGINT NOT NULL`；`tag_type ENUM('author','publisher','subject') NOT NULL`；`tag_value VARCHAR(191) NOT NULL`；`weight DECIMAL(12,4) NOT NULL`；`policy_version VARCHAR(16) NOT NULL`；`updated_at DATETIME(3) NOT NULL`；`PK(user_id, tag_type, tag_value)` | 确定性重算状态，见 §4.2；非增量累加 |
| `t_rec_dirty_user` | `user_id BIGINT PK`；`reason VARCHAR(64) NOT NULL`；`marked_at DATETIME(3) NOT NULL`；`processed_at DATETIME(3) NULL`；`INDEX(processed_at, marked_at)` | 行为触发刷新/重算队列 |
| `t_rec_batch` | `batch_id BIGINT AI PK`；`subject_type ENUM('bx_user','platform_user') NOT NULL`；`subject_scope VARCHAR(64) NOT NULL`；`model_key VARCHAR(64) NOT NULL`；`model_version VARCHAR(64) NOT NULL`；`method VARCHAR(40) NOT NULL`；`status ENUM('building','ready','failed','superseded') NOT NULL DEFAULT 'building'`；`config_json JSON NULL`；`n_subjects INT NOT NULL DEFAULT 0`；`n_items INT NOT NULL DEFAULT 0`；`item_space_note VARCHAR(255) NULL`；`artifact_path VARCHAR(512) NULL`；`artifact_md5 CHAR(32) NULL`；`artifact_sha256 CHAR(64) NULL`；`is_current TINYINT NOT NULL DEFAULT 0`；`current_key VARCHAR(255) GENERATED ALWAYS AS (IF(is_current=1, CONCAT(subject_type,'\|',method,'\|',subject_scope), NULL)) STORED`；`started_at DATETIME(3)`；`finished_at DATETIME(3) NULL`；`activated_at DATETIME(3) NULL`；`superseded_by BIGINT NULL`；`error_message TEXT NULL`；`UNIQUE KEY uk_rec_current (current_key)`；`INDEX(subject_type, method, subject_scope, status)` | current 按 `subject_type+method+subject_scope` 隔离；见 §4.5 |
| `t_rec_item` | `batch_id BIGINT NOT NULL`；`subject_type ENUM('bx_user','platform_user') NOT NULL`；`subject_id BIGINT NOT NULL`；`rank_no SMALLINT NOT NULL`；`isbn VARCHAR(20) NOT NULL`；`score DECIMAL(12,6) NULL`；`reason_code VARCHAR(32) NOT NULL`；`reason_text VARCHAR(255) NULL`；`PK(batch_id, subject_type, subject_id, rank_no)`；`INDEX(subject_type, subject_id, batch_id, rank_no)` | 批次明细；不覆盖旧批次 |
| `t_rec_request_log` | `id BIGINT AI PK`；`subject_type ENUM('bx_user','platform_user','anonymous') NOT NULL`；`subject_id BIGINT NULL`；`endpoint VARCHAR(64) NOT NULL`；`model_key VARCHAR(64) NULL`；`model_version VARCHAR(64) NULL`；`batch_id BIGINT NULL`；`fallback_used TINYINT NOT NULL DEFAULT 0`；`fallback_reason VARCHAR(64) NULL`；`n_items INT NOT NULL DEFAULT 0`；`latency_ms INT NULL`；`requested_at DATETIME(3) NOT NULL`；`INDEX(requested_at)`、`INDEX(model_key, requested_at)` | 请求量/模型使用/兜底占比统计来源 |
| `t_model_registry` | `id BIGINT AI PK`；`model_key VARCHAR(64) NOT NULL`；`version VARCHAR(64) NOT NULL`；`display_name VARCHAR(128) NOT NULL`；`family VARCHAR(32) NOT NULL`；`role ENUM('baseline','production_candidate','experiment','rating_model') NOT NULL`；`status ENUM('registered','active','disabled','retired') NOT NULL DEFAULT 'registered'`；`framework VARCHAR(32) NULL`；`artifact_path VARCHAR(512) NULL`（仓库根相对路径、`/` 分隔）；`artifact_md5 CHAR(32) NULL`；`artifact_sha256 CHAR(64) NULL`；`artifact_size_bytes BIGINT NULL`；`artifact_meta JSON NULL`（映射/训练数据/配置哈希）；`training_scope VARCHAR(255) NULL`；`eval_protocol VARCHAR(255) NULL`；`val_metrics JSON NULL`；`test_metrics JSON NULL`；`caveats TEXT NULL`；`registered_at DATETIME(3)`；`updated_at DATETIME(3)`；`UNIQUE(model_key, version)` | 语义见 §4.6；8 条种子 |
| `t_system_config` | `config_key VARCHAR(64) PK`；`config_value VARCHAR(1024) NOT NULL`；`note VARCHAR(255) NULL`；`updated_at DATETIME(3)` | 默认模型、兜底、topN、限流、鉴权、outbox、兴趣策略版本等 |
| `t_book_isbn_link` | `isbn13 CHAR(13) PK`；`isbn10 CHAR(10) NULL`；`method VARCHAR(24) NOT NULL`（`std_978_to_10` / `unconvertible_979` / `invalid`）；`checksum_ok TINYINT NOT NULL DEFAULT 0`；`bx_hit TINYINT NOT NULL DEFAULT 0`；`created_at DATETIME(3)`；`INDEX(isbn10)` | 只存映射与派生标记，不改原表；见 §4.8 |

> `t_metric_cache` 不建（见 §2 说明 2）。

#### 3.2 种子脚本（`项目代码/stage7_integration/sql_seed/`，只读源数据/产物，只写新表）

1. `seed_isbn_link.py`：从 `ol_books_clean` 读取全部 2,443 条 `isbn`（只读）；标准 ISBN-13→ISBN-10 换算并校验原 13 位与换算后 10 位校验位（含末位 `X` 处理）；979 前缀不换算、`isbn10=NULL`、`method='unconvertible_979'`；非法记录 `method='invalid'`；对每个有效 `isbn10` 检查 `bx_books_clean` 是否存在（`bx_hit`）。重复/非法处理规则见 §4.8。输出统计报告 `stage7_integration/reports/p1_isbn_link_report.json`：总数、978、979、合法换算数、非法数、命中数，并断言与前置审查实测口径的差异说明（前置审查 214 未做校验位过滤，若本脚本过滤后命中低于 214 须列出被过滤的明细数量）。
2. `seed_model_registry.py`：按 §4.6 固定 8 条清单登记；全部指标从既有报告/JSON/`model_metrics` **读取**（不手抄）；artifact 哈希按 P0 算法现场计算并与既有 manifest/审查值断言；路径规范化为相对仓库根的 `/` 路径；写入 `artifact_meta`（映射文件与训练数据哈希）。
3. `seed_config.py`：写入 §4.6/§4.9 所列初始配置：`serving.default_model_key=popularity`、`serving.default_model_version=v1`、`serving.fallback_method=popularity`、`rec.top_n_default=10`、`rec.top_n_max=50`、`interest.policy_version=interest_v1`、`outbox.max_attempts=10`、`event.max_payload_bytes=8192`、`rate_limit.events_per_min_ip=30`、`rate_limit.events_per_min_anon=60`、`auth.session_ttl_hours=168`、`auth.login_max_failures=5`、`auth.lock_minutes=15`、`auth.cookie_secure=false`。**不写任何密码/口令**。
4. `init_admin.py` 放 P2 实现（受控一次性脚本），P1 不创建管理员。

- **API/前端变更**：无。
- **验收标准**：
  1. 旧 12 表结构与行数不变（与 P0 记录一致）；16 张新表存在且 DDL 可重复执行（`IF NOT EXISTS`）；`SHOW INDEX` 核对 `uk_rec_current`、`idx_outbox_poll` 等存在。
  2. `t_model_registry` 恰好 8 条，按 `model_key` 逐条检查为 `popularity`、`lightgcn`、`mcclk_e1`、`mcclk_e2`、`mcclk_e4`、`mcclk_e5`、`mlp_rating_predictor`、`ncf_neumf`（验收 ≥8）；`lightgcn.status='registered'`（非 active）；四条 MCCLK `role='experiment'`；无任何记录指向 Windows 绝对路径或含 `\`。
  3. 初始 `serving.default_model_key='popularity'`；`t_system_config` 无密码类键。
  4. `t_book_isbn_link` 统计与报告一致（2,443 总数；978=2,367；979=76；`bx_hit` 数与报告一致且若 ≠214 有差异说明）；`ol_books_clean`、`bx_books_clean` 未改。
  5. 所有新增文件位于 `stage7_integration/` 或 `bigdata-lab/sql/04_platform_tables.sql`；前者为规划新增文件，后者在 P1 获批后才写入。
- **依赖**：P0。

---

### P2 修复现有 API、用户认证、权限与基础平台接口

**目标**：先修缺陷（含关键词检索），再建账号/会话/CSRF/限流与平台基础接口；本阶段不改前端页面。

#### 3.3 缺陷修复（`bigdata-lab/app/api.py` 小改）

**P2 第一项：`/api/books` 关键词与分页修复**
1. 删除 `WHERE %s='' OR ...` 恒真写法；按参数动态拼 WHERE（仅当 `kw.strip()` 非空时加入 `b.title LIKE %s OR b.author LIKE %s`（沿用现有设计范围：书名/作者；如需 ISBN 精确匹配可单独加等值条件并写进验收）），`%`/`_` 不转义或按需转义并记录。
2. `rows` 查询与 `total` 查询使用**完全一致的过滤条件与参数**。
3. `page: int = Query(1, ge=1)`、`size: int = Query(20, ge=1, le=100)`，消除 `page=0` 导致的 HTTP 500。
4. 增加 `author`、`publisher`、`year_from`、`year_to`、`min_ratings`、`sort`（白名单 `rating_cnt_desc`/`avg_rating_desc`/`pub_year_desc`/`title_asc`，非法值 422）筛选与排序。
5. 回归测试（`stage7_integration/tests/test_books_query.py`，标准库 HTTP + SQL 对账）：① `kw=harry` 命中数 > 0 且 `< total` 全库，结果标题含 harry 或作者含 harry；② `kw=zzzzqqq` 返回 `total=0, rows=[]`；③ `kw=`（空）返回全库首屏且与无 `kw` 一致；④ `page=0`、`page=-1` 返回 422（非 500）；⑤ `size=101` 返回 422；⑥ `total` 与同条件 `SELECT COUNT(*)` 一致。

**其余缺陷**：
- B1：把 `/api/recommend/popular` 定义移到 `/api/recommend/{user_id}` 之前（或对 `user_id` 显式校验 `popular` 字样）并加回归：`GET /api/recommend/popular?limit=3` 返回 200 非空。
- B2：`/api/books/{isbn}` 的 OL 富化改为经 `t_book_isbn_link` 与 `feat_books` 双路径（入口 ISBN 可为 10 位或 13 位：10 位→查 `t_book_isbn_link.isbn10`→取 `isbn13`；13 位直接查）；命中返回 OL 字段与 `ol_enriched_source`（`feat_books` / `ol_books_clean`）；未命中保持 `null` 并返回 `ol_enriched_reason='not_covered'`（不伪造）。验收：通过映射命中的样本 200 且非 null；979 或未命中样本仍为 null（修 B2）。
- B3：页面文案修正留给 P5；本阶段不改页面。
- `_popular_fallback` 与批次口径的最终统一在 P4-B 完成；P2 暂时保留旧兜底但加 `subject_type` 标识与注释，P4-B 切换为统一函数。
- `/api/summary`：用 `app/cache.py` 进程内 TTL 30s 缓存（键含参数），响应带 `generated_at`；`/api/users/{id}` 保留 `recent_ratings` 兼容并新增 `rating_history`（说明按 rating 降序）。
- 统一错误处理：`app/deps.py` 提供 JSON 错误格式 `{detail, code}`；数据库不可用/超时返回 503，业务/参数错误 4xx，未知异常 500 且不回显 SQL/连接串。

#### 3.4 认证、会话与安全（新增 `app/security.py`、`app/deps.py`、`app/routers/auth.py`、`app/routers/me.py`）

- 密码：`hashlib.pbkdf2_hmac('sha256', pwd, salt16B, 200_000)`，存储格式 `pbkdf2_sha256$200000$<salt_b64>$<hash_b64>`；校验用常量时间比较。
- 用户名归一化：`username_norm = username.strip().lower()`；合法 `^[a-z0-9_]{3,32}$`；唯一冲突返回 409；显示名可另存。
- 口令强度：长度 8–72，至少包含字母和数字（服务端校验，不依赖前端）；注册后不自动提权。
- 会话：登录成功生成新 token（`secrets.token_urlsafe(32)`），DB 存 `SHA-256(token)`；若请求携带旧 `sid` 则吊销旧会话（登录轮换）；TTL 默认 168h（`t_system_config`，会话表存绝对 `expires_at`）；过期或 `revoked_at` 非空即拒绝；登出把当前 `token_hash` 置 `revoked_at`。
- Cookie：`sid` 设 `HttpOnly`、`SameSite=Lax`、`Path=/`、`Secure` 由配置 `auth.cookie_secure` 控制（本地 http 默认 false，置 true 时须 HTTPS）；不设跨站 `Domain`。另外下发非 HttpOnly 的 `csrf_token` Cookie。
- CSRF：所有写接口（POST/PUT/PATCH/DELETE）必须带 `X-CSRF-Token` 头且值等于 `csrf_token` Cookie（双提交）；同时校验 `Origin`（若存在须同源）；`/api/events` 匿名写入同样要求 CSRF 头（前端在页面初始化时获取）。不带/不匹配返回 403。
- 登录失败限制：同一 `username_norm` 连续失败 5 次锁定 15 分钟（`failed_login_count`/`locked_until`），锁定期内返回统一 401；成功登录清零；错误信息不区分“用户不存在/密码错误”。另加进程内按 IP 的登录/注册限流（如 20 次/5 分钟/IP）。
- 可信代理：仅当直连对端属于可信代理网段（环境变量 `TRUSTED_PROXY_CIDRS`，默认 Docker Compose 网段/本机网关，代码常量可配置）时才读取 `X-Forwarded-For` 首个地址作为 `client_ip`；否则使用直连对端地址；可信代理外传入的 `X-Forwarded-For` 忽略。
- 首个管理员：`stage7_integration/sql_seed/init_admin.py`（进程内直接连库，不依赖 HTTP）：
  - 交互 `getpass` 输入密码；或环境变量 `S7_ADMIN_USERNAME`/`S7_ADMIN_PASSWORD`（不写入日志/文件）；
  - 校验用户名与口令强度；若库中已存在 `role='admin'` 记录则**拒绝执行**并退出码非 0；
  - 不提供默认口令、不接受空密码；脚本源代码不含任何口令字面量；
  - 公开 `POST /api/auth/register` 只允许 `role='user'`（忽略/拒绝请求体中的 role 字段，出现即 422）；普通用户无任何提权接口。
- 路由（`/api` 前缀）：
  - `POST /api/auth/register`（公开，限流）→ 建用户 + 会话 Cookie + CSRF Cookie；
  - `POST /api/auth/login`（公开，失败锁定/限流）→ 轮换新会话；
  - `POST /api/auth/logout`（登录 + CSRF）→ 吊销；
  - `GET /api/auth/me`（登录）→ 用户信息；
  - `GET /api/me`、`PATCH /api/me/profile`、`GET /api/me/ratings`、`GET /api/me/favorites`、`GET /api/me/events?limit=50`（登录，读表）。
- 数据库时间：`db.connect()` 及新连接统一执行 `SET time_zone='+00:00'`；写请求校验 `Content-Type: application/json` 与请求体大小上限（默认 8KB，来自配置）。
- **验收标准**：
  1. 关键词检索回归 6 条全过；`/api/recommend/popular` 200（修 B1）；映射样本 OL 富化非 null、未覆盖样本 null（修 B2）；`page=0` 返回 422。
  2. 注册→登录→me→登出→再访问 me 401 全链路通过；登录二次调用后旧会话失效（轮换）；登出后 `t_platform_session.revoked_at` 非空；库中无明文密码；Cookie 头含 `HttpOnly`、`SameSite=Lax`、`Path=/`。
  3. 无 CSRF 头的写请求返回 403；带错 `X-CSRF-Token` 403；带对通过。
  4. 连续 5 次错密码后正确密码在锁定期内也 401；到期后可登录（用可配置缩短的锁定时长做测试）；错误信息一致。
  5. `init_admin.py` 首次创建成功；再次执行被拒绝；`register` 传 `role=admin` 返回 422 且库中无 admin 新增；普通用户访问 `/api/models` 管理接口 403。
  6. 平台用户 ID 与 `bx_users_clean` 不做任何数值比较（代码走查 + 隔离测试）。
  7. `t_metric_cache` 不存在；`/api/summary` 二次请求命中缓存（耗时显著下降）且带 `generated_at`；`/api/books?kw=harry` 不再全表恒真（与 P2 前耗时对比记录）。
  8. 修改后重启 api 容器（本阶段获批动作），旧接口路径与既有响应字段保持兼容。
- **依赖**：P1。

---

### P3-A 事件接收、事务一致性、幂等、Outbox

**目标**：建立平台行为唯一事实源与可靠事件出口；只做写入侧，不做流处理。

- **新增文件**：`bigdata-lab/app/behavior.py`（校验/事务/幂等/outbox 纯逻辑）、`bigdata-lab/app/routers/events.py`。
- **`POST /api/events`**（匿名与登录均可，需 CSRF 头；登录态优先）：
  - 请求体：`{event_id, event_type, book_isbn?, query_text?, rating?, payload?, event_time, session_key?, anon_id?}`。
  - 校验：`event_id` 为 UUID 字符串；`event_type` 白名单 6 类；`rate` 需 `1<=rating<=10` 且 `book_isbn` 非空；`favorite_add/favorite_remove/book_view` 需 `book_isbn`；`search` 需非空 `query_text`（≤200）；`rec_click` 需 `payload.batch_id/model_key/rank_no`；`event_time` 可解析 ISO8601；超出字段长度或 payload 超 8KB 返回 413/422；校验 `book_isbn` 在 `bx_books_clean` 存在（不存在返回 422，避免脏关联）。
  - 时间：`received_at = 服务端 UTC now`；`event_time` 转 UTC；`clock_skew_ms = received_at − event_time`；若 `event_time − received_at > 5min` 返回 422（明显超前）；回退偏差记录但不拒绝。
  - 身份：登录→`actor_type='platform_user'`, `actor_id=当前用户`（忽略请求里的 actor 字段）；匿名→`actor_type='anonymous'`, 必须带 `anon_id` UUID。
  - **幂等事务（核心）**：
    1. 单连接 `autocommit=False`，开启事务（必要时 `SET TRANSACTION ISOLATION LEVEL READ COMMITTED`，避免间隙锁；记录选择）。
    2. `INSERT INTO t_behavior_event (...) VALUES (...)`；捕获 `pymysql.err.IntegrityError`：仅当 `e.args[0] == 1062` 且错误信息指向 `t_behavior_event` 的 `PRIMARY`（或唯一键）时，判定重复：回滚当前事务，读取既有 `event_id` 行（不核对则至少返回 `duplicate:true`），返回 `200 {accepted:true, duplicate:true, event_id}`，**不执行任何副作用、不写 outbox**。其他 `IntegrityError`（例如 1048 非空、1452 外键）或 `DataError`（1406 截断等）一律视为真实错误：回滚，返回 4xx/5xx 并记录 `code`，绝不返回 `duplicate:true`。
    3. 首次插入成功后，在同一事务执行副作用：`rate`→`INSERT ... ON DUPLICATE KEY UPDATE rating=VALUES(rating), updated_at=...` 到 `t_platform_rating`；`favorite_add`→`INSERT INTO t_user_favorite ... ON DUPLICATE KEY UPDATE created_at=created_at`（幂等）；`favorite_remove`→`DELETE FROM t_user_favorite WHERE user_id=? AND isbn=?`；`book_view/search/rec_click` 无状态副作用；随后 `INSERT INTO t_event_outbox(event_id, topic, payload, status, attempts, next_retry_at) VALUES (?, 'platform-behavior-events-v1', ?, 'pending', 0, UTC_TIMESTAMP(3))`（或由 DEFAULT 填当前 UTC；连接时区已设 +00:00）。
    4. 提交事务；**仅提交成功后才返回** `200 {accepted:true, duplicate:false, event_id, received_at}`；提交异常（含死锁 1213/超时 1205）则回滚，可对死锁最多重试 2 次（新事务，因 `event_id` 幂等，重试安全）。
  - 并发同 `event_id`：由主键冲突判定重复，唯一键兜底，不出现双副作用。
- **便捷接口（内部复用同一事务函数）**：`PUT /api/books/{isbn}/favorite`（登录 + CSRF，生成 `favorite_add` 事件，`event_id` 服务端 UUID 或请求头 `Idempotency-Key`）、`DELETE /api/books/{isbn}/favorite`（`favorite_remove`）、`PUT /api/books/{isbn}/rating` body `{rating}`（`rate`）、`DELETE /api/books/{isbn}/rating`（新增 `rate_remove` 事件？本计划不新增事件类型：仅允许改分或置空？为控制范围，P3-A 仅提供 `PUT /api/books/{isbn}/rating` 覆盖评分；不支持删除评分，页面不提供该按钮）。所有便捷接口也写事件 + outbox + 同事务副作用。
- **匿名与滥用限制（进程内）**：
  - 按 IP 令牌桶：默认 30 次/分钟（配置 `rate_limit.events_per_min_ip`）；按 `anon_id`：60 次/分钟；登录用户按 `user_id`：120 次/分钟；超限返回 429 + `Retry-After`。
  - 请求体大小上限 8KB（中间件或依赖读取限制），`payload` 仅允许白名单键（`rec_click` 需含 `batch_id/model_key/rank_no`；`search` 可含 `n_results` 等标量）；`query_text` ≤200，`session_key` ≤64，字符串字段统一截断拒绝而非静默截断。
  - 文档明确：限流为 API 单进程内存桶，重启清零、非跨实例全局限流（当前单 api 容器部署下有效）。
- **验收标准**：
  1. 同一 `event_id` 连续 POST 两次：事件表 1 行；`t_platform_rating`/`t_user_favorite`/`t_event_outbox` 无二次副作用；第二次 `duplicate:true`；并发 8 个同 `event_id` 请求仅 1 个 `duplicate:false`。
  2. 构造数据库层真实错误（例如向事件表写入超长字段/故意触发非 1062 约束错误）时返回错误且不是 `duplicate:true`，事务回滚后事件表无残留行（用测试专用校验或注入可控错误方式验证，测试不修改表结构）。
  3. 6 类事件各有成功样例落库，`event_time`/`received_at` 均为 UTC 且 `clock_skew_ms` 可算；超前 >5 分钟被拒。
  4. 未登录调用 `favorite/rate` 便捷接口返回 401；匿名 `book_view/search/rec_click` 成功；缺 CSRF 头返回 403；超限返回 429。
  5. 提交失败场景（可通过在事务内制造异常的单测验证）不返回 accepted；`t_event_outbox` 行数与事件数一致且均为 `pending`、`next_retry_at` 非 NULL。
  6. 事件写入不触碰 `bx_ratings_clean`/`t_recommendation`/`model_metrics` 等旧表。
- **依赖**：P1、P2。

---

### P3-B Kafka Relay、Spark 流处理、分钟统计与兴趣重算

**目标**：把 Outbox 可靠送达 Kafka，并以事实表为源完成分钟统计与兴趣状态的幂等重算；历史回放链路完全不动。

- **前置（P3-B 获批后执行）**：显式创建 topic（禁止依赖自动创建）：
  ```
  docker exec bdprac-20261206-kafka-1 /opt/kafka/bin/kafka-topics.sh \
    --bootstrap-server kafka:9092 --create --if-not-exists \
    --topic platform-behavior-events-v1 --partitions 3 --replication-factor 1 \
    --config retention.ms=604800000
  ```
  （新 topic 仅新增，不改既有 2 个 topic；3 分区、RF1 因单 broker；`retention` 7 天，事实数据以 MySQL 为准。）
- **新增文件**：
  1. `bigdata-lab/p_book/stream/relay_outbox.py`（workspace 容器运行，已有 `kafka-python` + `pymysql`）：
     - 每轮 `SELECT id,event_id,payload FROM t_event_outbox WHERE status='pending' AND next_retry_at<=UTC_TIMESTAMP(3) ORDER BY id LIMIT 100`；连接 `SET time_zone='+00:00'`。
     - 发布 `topic=payload.topic`（默认 `platform-behavior-events-v1`），key=`actor_id` 或 `anon_id` 或 `event_id`，`acks='all'`，`enable_idempotence=True`（kafka-python 支持则启用，若不可用则记录说明）；`payload` 为 UTF-8 JSON（含 `schema_version=1`、事件字段，**不含密码/token**）。
     - 成功：`UPDATE t_event_outbox SET status='published', published_at=UTC_TIMESTAMP(3), last_error=NULL WHERE id=? AND status='pending'`（条件更新；若影响 0 行说明被并发处理，忽略）。
     - 失败（Kafka 不可达/超时）：`attempts=attempts+1`，`last_error=截断到 255`，`next_retry_at = UTC_TIMESTAMP(3) + INTERVAL min(2^attempts, 300) SECOND`（退避 2s→4s→…→上限 300s）；若 `attempts >= outbox.max_attempts(10)` 置 `status='dead'`（死信，不再自动轮询）。
     - 参数：`--once`（单轮，用于验收）、`--loop --interval 2`（常驻）；`--bootstrap kafka:9092 --topic ...`。日志同时输出 stdout 与（若指定 `--log-file`）`/checkpoints/logs/relay_outbox.log`。
     - 恢复：进程退出后重新执行启动命令即可；`published` 不重发、`pending` 按 `next_retry_at` 继续；无内存状态。
     - 重复投递语义：若 Kafka 发送成功但 DB 条件更新失败/进程崩溃，该行仍 `pending` 会被再次发布；下游以 `event_id`/事实表重算保持幂等，不产生重复业务副作用（见 P3-B 消费者设计）。
  2. `bigdata-lab/p_book/stream/behavior_recompute.py`（共享库，供流作业与独立脚本复用）：实现 §4.2 兴趣重算与 §4.3 分钟统计重算的纯 SQL/函数；连接 `SET time_zone='+00:00'`。
  3. `bigdata-lab/p_book/stream/platform_behavior_stream.py`（Spark Structured Streaming）：
     - 读取 Kafka `platform-behavior-events-v1`（`spark.readStream.format("kafka")`，`kafka.bootstrap.servers=kafka:9092`，`subscribe=topic`，`startingOffsets=earliest`，显式 JSON schema 解析 `value`，坏消息写入日志并跳过不中断）；`checkpointLocation=/checkpoints/platform-behavior-stream-v1`（独立目录；与既有历史回放 checkpoint 无关）；`trigger(processingTime='10 seconds')`；支持 `--once`（`availableNow=True`）用于验收。
     - `foreachBatch(batch_df, batch_id)`（driver 侧 PySpark Python，函数内用 **pymysql**）：
       a. 将本微批解析出的 `event_id`、`event_time`（UTC）、`actor_type`、`actor_id` 收集到 driver（合理批次体积小；若超大（>5000 行）按 1000 行分片处理，避免 driver 内存峰值；内存上限按 1.4 执行）。
       b. **分钟统计**：从批次得到受影响的 `window_start` 集合（`event_time` 截断到 UTC 分钟）。对每个受影响 `window_start`，在 MySQL 上以 `t_behavior_event` 按 `DATE_FORMAT(DATE_SUB(event_time, INTERVAL SECOND(event_time) SECOND), ...)` 或 `event_time >= w AND event_time < w+1min` 统计该窗口各 `event_type` 的 `COUNT(*)`（**完整窗口全量重算**，不是批内计数）；在事务中对该窗口 `DELETE FROM t_behavior_stats_minute WHERE window_start=?` 后插入重算结果（或对存在的 event_type `INSERT ... ON DUPLICATE KEY UPDATE n=VALUES(n), updated_at=...` 并删除已为 0 的类型——采用“先删窗口再插”的最简确定性方案）。
       c. **兴趣重算**：从批次得到受影响的 `actor_id`（仅 `actor_type='platform_user'` 且 `actor_id` 非空）；对每个受影响用户调用 `behavior_recompute.recompute_user_interest(conn, user_id)`（§4.2，事务内 DELETE + INSERT 派生结果）。
       d. **脏用户/刷新标记**：`INSERT INTO t_rec_dirty_user(user_id, reason, marked_at, processed_at) VALUES (?, 'behavior_event', UTC_TIMESTAMP(3), NULL) ON DUPLICATE KEY UPDATE reason=VALUES(reason), marked_at=VALUES(marked_at), processed_at=NULL`（仅平台用户）。
       e. 幂等性：Spark 作业重启、批次重试、Kafka 重复消息、同一窗口跨微批，都只是重复执行同一“从事实表全量重算”函数，结果一致；`t_behavior_event` 主键保证事实不重复。
     - 启动命令示例（需在 P3-B 获批后执行；先 `--once` 验收再常驻）：
       ```
       docker exec -d bdprac-20261206-workspace-1 sh -lc 'cd /lab && \
         /opt/spark/bin/spark-submit --master local[2] --driver-memory 768m \
         --conf spark.sql.shuffle.partitions=4 \
         p_book/stream/platform_behavior_stream.py --bootstrap kafka:9092 \
         --topic platform-behavior-events-v1 \
         --checkpoint /checkpoints/platform-behavior-stream-v1 --trigger 10 seconds \
         >> /checkpoints/logs/platform_stream.log 2>&1'
       ```
       日志：stdout 重定向到 `/checkpoints/logs/platform_stream.log`（`/checkpoints` 为 workspace 唯一可写卷，宿主机对应卷）；`--once` 前台运行便于看输出。
     - 停止/恢复：停止用 `docker exec ... pkill -f platform_behavior_stream.py`（或记录 PID），checkpoint 保留用于续跑；异常退出后直接重新执行启动命令，从 checkpoint 的 Kafka offset 继续；`foreachBatch` 失败会按 Spark 语义重试同一批。
     - Checkpoint 保留/清理：`/checkpoints/platform-behavior-stream-v1` 在项目验收前保留；如需清理必须停止作业并获批后手工删除（不自动清理，不影响历史回放目录）。
  4. `bigdata-lab/p_book/stream/recompute_behavior_stats.py`：独立脚本（workspace 运行），`--all` 或 `--since/--until` 从 `t_behavior_event` 全量重算 `t_behavior_stats_minute`（全量重建或按窗口 Upsert），用于对账与修复；`--verify` 仅比对不写入。
  5. `bigdata-lab/p_book/stream/recompute_user_interest.py`：独立脚本，`--all` / `--users 1,2` / `--dirty` 重算 `t_user_interest`（同一 `behavior_recompute` 逻辑）；`--verify` 比对重算结果与表内值（用于幂等验收）。
  6. Relay 常驻启动命令（`--loop`）与日志同 §中说明；启动/停止写入 `stage7_integration/reports/p3b_runbook.md`（操作手册，含上述命令与排障）。
- **不改**：`p_book/stream/replay_ratings.py`、`replay_stats.py`、`bx_replay_stats` 与旧 topic。
- **验收标准**：
  1. `kafka-topics.sh --describe` 显示 `platform-behavior-events-v1` 3 分区、RF1、topic 存在（创建命令记录在报告）；不依赖自动建 topic（创建前在 broker 配置中确认禁止自动创建）。
  2. Relay `--once`：构造 N 条事件→outbox 全部 `published`，`kafka-console-consumer` 计数 N 且 `event_id` 集合一致；Kafka 停止时（或在发布前关闭）事件保留 `pending`，重启 relay 后补发；模拟发送失败（错误 bootstrap）→ `attempts` 递增、退避时间递增，超过上限转 `dead`；`dead` 行可用 SQL 重置为 `pending` 后重发（记录操作）。
  3. 分钟统计：同一分钟内分两个微批写入事件后，`t_behavior_stats_minute` 该窗口 `n` 等于 `t_behavior_event` 该分钟 `COUNT(*)`；`recompute_behavior_stats.py --verify` 全表 0 差异。
  4. 兴趣：测试用户依次执行 收藏→取消收藏→再收藏→评分→浏览，重复跑 `foreachBatch`/重放同一 Kafka 消息/重复执行 `recompute_user_interest.py` 后 `t_user_interest` 与理论值一致（重点：收藏→取消后 +3 完全消失而非残留/截断异常；重复重放权重不变）；`policy_version='interest_v1'` 落库。
  5. 脏用户：行为提交后 `t_rec_dirty_user` 出现待处理记录；`processed_at` 可由 worker 置位（P4-B 接入）。
  6. 新 topic 端到端（事件→outbox→Kafka→流→统计/兴趣）跑通属于**本阶段验收项**（前置审查尚未验证，不提前宣称完成）。
  7. 历史回放表 `bx_replay_stats` 39 行与旧 topic 未被修改。
- **依赖**：P1、P2、P3-A。

---

### P4-A LightGCN 兼容性验证、推荐导出、批次生成

**目标**：在不动 API 的前提下，验证宿主机可加载阶段五 checkpoint，并生成版本化的 LightGCN 与 Popularity 批次（写入 `t_rec_batch/t_rec_item`），做好失败不覆盖 current。

> 注意：任务书中的 `lightgcnh_final.pt` 为笔误；实际路径为 `项目代码/model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt`，以实测为准。

#### 3.5 步骤 0：只读加载兼容性检查（必须先做，未通过不得进入导出）

- 新增 `stage7_integration/serving_export/check_lightgcn_load.py`：宿主机 Python 3.11 / torch 2.11.0+cu126（`weights_only` 参数按需设置，若默认安全加载失败则尝试 `weights_only=True/False` 并记录；不修改 checkpoint）；读取 `stage5_lightgcn/models/lightgcn.py` 的模型定义、按 `stage5_lightgcn/reports/metrics_summary.json` 的超参实例化模型，`load_state_dict`（`strict=True`）；打印键名/形状匹配、参数量、设备（CPU 即可），不写任何文件（除报告 JSON）。若出现 torch 版本/序列化不兼容或键名不匹配，**停止并报告**，不擅自重写 checkpoint、不重训。结果写入 `reports/p4a_ckpt_compat.json`（本次尚未运行，状态为未核实）。

#### 3.6 `export_lightgcn.py`（宿主机运行，只读产物）

- **导出前断言（任一失败即中止，不写库）**：
  - `stage5_lightgcn/checkpoints/lightgcn_final.pt`：md5 `d292a1fd0af4a2a35a31b767bf7cf2da`、sha256 `787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea`、大小 36,510,057；
  - `stage5_lightgcn/data/train_positive.csv` md5 `8ff573052adbcd4f898dc54d7042f083`，数据行数 213,559；
  - `stage4_ncf/mappings/user_id_map.json` md5 `e75b98e9216a42f40571bc7ba500895a`（68,160 条）、`book_id_map.json` md5 `4848f985b02adca28b4c628f037fba43`（149,734 条）；
  - `models/lightgcn.py` md5 `c18ad0654d5f0c98b7362f03b39381c9`、`graph_builder.py` md5 `545d445c7da5e44f3089a65601d1d7cf`、`data_loader.py` md5 `4771d6337dca415ab8cf883362b39b71`；
  - 构图结果断言：warm 用户 47,020、图书 95,591、边 213,559，与 `reports/metrics_summary.json` 一致；
  - 上述哈希值以 P0 manifest 复核；任何不一致中止并输出差异报告。
- **映射与索引（关键）**：直接调用/逐行复刻 `graph_builder.py` 的构图与局部索引生成顺序（用户/图书排序规则），得到 `local_user_idx ↔ bx user_id`、`local_item_idx ↔ isbn` 两张内存映射并**导出为批次内辅助文件（只读参考）或记录哈希**，禁止直接用阶段四全局 model index 查询 LightGCN embedding（阶段四映射索引 ≠ 阶段五图内局部索引）。脚本中对 `len(user_map)==47,020`、`len(item_map)==95,591`、`len(train_pairs)==213,559` 做硬断言。
- **打分**：加载模型到 GPU（若可用）或 CPU；`torch.no_grad()`；用户分块 `chunk=256`（可配置，≤512）；每块：`E_user[chunk] @ E_item.T` → 仅保留该用户图内全量分数 → 令该用户**在 `bx_ratings_clean` 中全部已评分的图书**分数为 `-inf` → 取 Top-20（排序确定性：score desc, isbn asc）。BX 用户不使用 `t_user_favorite`/`t_platform_rating`（两套用户体系隔离，导出脚本不查询这两张平台表）。
  - 说明：若排除后不足 20 本（理论罕见），用统一 Popularity 候选补足并标 `reason_code='popular_fill'`；所有条目 `reason_code='lightgcn_topk'`（主模型）；`reason_text` 由模板生成（如“LightGCN 图内排序，已排除你已评分的图书”），不虚构语义理由。
  - 输出：每个图内 warm BX 用户 20 条 → 预计 47,020×20 = 940,400 行 `t_rec_item`（以实际为准）。
- **写库**：宿主机 PyMySQL（已核实存在）直连 MySQL（连接串来自环境变量，不落盘），批量写（每批 2,000 行）`t_rec_batch`（先 `status='building'`）与 `t_rec_item`；若宿主机无法直连，退路为写 UTF-8 CSV 到 `stage7_integration/serving_export/out/` 并用 `LOAD DATA LOCAL INFILE` 导入（不安装依赖）。写入过程设置 `SET time_zone='+00:00'`。
- **批次参数**：`subject_type='bx_user'`、`subject_scope='bx_warm_47020'`、`model_key='lightgcn'`、`model_version='emb64_L2_lr1e-3_reg1e-3'`、`method='lightgcn'`、`artifact_path`=仓库根相对路径、`artifact_md5/sha256`、`n_subjects=47020`、`n_items=940400`（实际值）、`item_space_note='阶段五图内 95,591 本；图外图书不参与 LightGCN 排序，走兜底/新书入口'`、`config_json` 记录 chunk、K 值、排除口径与种子。
- **完成与切换**：导出完成后做自检（行数 = n_subjects×20；随机抽 50 用户核验无任何 `bx_ratings_clean` 已评图书；抽 20 用户核验 `t_rec_item` 的 isbn 均在图内 95,591 集内），全部通过后将批次置 `ready` 并写 `finished_at`；自检失败置 `failed` 写 `error_message`，不修改既有 current。**P4-A 不激活任何批次**；current 切换统一在 P4-B 由 `activate_batch`/管理接口完成（§4.5），不在导出脚本内隐式自动切换。
- **资源**：运行前检查宿主内存与 GPU；导出期间不与 Spark/npm 并行；不使用全量矩阵；完成后记录峰值内存到报告。

#### 3.7 `export_popularity.py`（统一口径）

- **统一候选定义**（唯一函数，API 兜底与批次共用）：候选 = `bx_ratings_clean` 按 isbn 聚合，**评分人数 ≥ 25**（阈值来自配置 `rec.popularity_min_cnt=25`，写入批次 `config_json` 与文档），排序 `(cnt DESC, avg_rating DESC, isbn ASC)` 取前 **300**（`rec.popularity_pool=300`；不再出现“300 vs 全量”两套）。这 300 本即统一 Popularity 候选池。
- 批次：`subject_type='bx_user'`、`subject_scope='bx_warm_47020'`、`method='popularity'`、`model_key='popularity'`、`model_version='v1'`、用户范围同 LightGCN 47,020；对每个用户排除其在 `bx_ratings_clean` 中全部已评分图书后取 Top-20（不足不补空行，API 兜底补齐），`reason_code='popular_baseline'`，`item_space_note='统一 Popularity 候选池 300 本；仅 BX 演示口径'`。
- 旧 `t_recommendation` 33,050 行**不删除、不修改**（保留为历史）。
- 批次完成后置 `building → ready`，**P4-A 不激活任何批次**；P4-B 先激活 popularity 批次作为 `bx_warm_47020` scope 的 current（baseline 兜底），再在 LightGCN 批次校验通过后激活 LightGCN 并把 `serving.default_model_key` 从 `popularity` 切到 `lightgcn`、把 lightgcn 注册表状态置 `active`（见 §4.6、§4.5）。
- **验收标准（P4-A）**：
  1. `reports/p4a_ckpt_compat.json` 显示加载兼容性结果（通过或明确失败原因）；未通过则停止后续；
  2. 导出前断言全部通过（哈希与行数/映射规模一致，报告记录）；导出只在既有 `stage7_integration/` 下产生脚本与报告，不写 `model_datasets/`；
  3. `t_rec_batch` 出现 `building/ready` 批次（实际行数、n_subjects、n_items 一致）；LightGCN 批次 0 条用户已评图书（抽样或全量 SQL 核验 `NOT EXISTS (SELECT 1 FROM bx_ratings_clean r WHERE r.user_id=i.subject_id AND r.isbn=i.isbn)` 为 0 违规）；图内范围声明在 `item_space_note`；
  4. 统一 Popularity 批次 `ready`，其候选池定义、阈值、排序与 `config_json` 记录一致；`t_recommendation` 行数与内容未变；
  5. 批次生成失败演练（例如注入错误）不会覆盖任何已有数据：失败时仅 `t_rec_batch.status='failed'` + `error_message`，若 `t_rec_item` 有部分写入则不得置 `ready` 且不产生 current；现行方案为 `building` 阶段写入并在失败时将该批次标记 `failed`（保留行供审计，不激活）；P4-A 阶段尚无 current，激活在 P4-B 验收。
  6. 未重训/未修改任何阶段五/六文件，P0 保护清单复核 0 差异。
- **依赖**：P0、P1。可早于 P2 进行，但高资源任务需单独获批（且不得与 P3-B/P5 并行）。

---

### P4-B 推荐接口、Popularity 兜底、平台用户推荐与模型管理

**目标**：对外提供隔离、可追溯、可回退的推荐查询与模型/批次管理；不在线推理。

- **新增 `app/routers/recommend.py`、`app/routers/admin_models.py`、`app/routers/stats.py`（stats 可 P5 建，但接口在 P4-B 至少提供 overview 基础版）；`app/api.py` 末尾 include_router。**
- **统一 Popularity 兜底函数**（`app/recommend_common.py`）：与 3.7 同一候选定义；按 SQL 随机/排序取前 N，排除用户全部 `bx_ratings_clean` 已评分（BX 用户）或 `t_platform_rating ∪ t_user_favorite`（平台用户）。用于：无批次、用户不在批次、图外、冷启动。
- **接口清单**：

| 方法与路径 | 请求 | 返回 | 鉴权/规则 |
|---|---|---|---|
| `GET /api/recommend/bx/{bx_user_id}` | `limit<=50` | `{subject_type:'bx_user', subject_id, model:{key,version,method}, batch_id, fallback_used, fallback_reason, item_space_note, items:[{rank_no,isbn,title,author,score,reason_code,reason_text}]}` | 公开；显式 BX 命名空间；**命中判定 = 该用户在当前批次（`is_current=1` 的当前默认模型批次；初始化时 popularity，切默认后 lightgcn）中是否存在 `t_rec_item` 行**；不存在则回退：先当前 popularity 批次（若有该用户行），再无则统一 SQL 兜底（`fallback_used=true`, `fallback_reason` ∈ `not_in_batch`,`no_batch`,`no_interaction`），**绝不返回空列表**；`limit` 超出实际行数时用兜底候选补足或截断（以不返回重复 isbn 为准，记录规则）。 |
| `GET /api/recommend/popular?limit=10` | `limit<=50` | `{model:{key:'popularity',version:'v1',method:'popularity'}, batch_id?, items:[...]}` | 公开、非个性化；修复后的路由顺序；不读取平台用户身份 |
| `GET /api/me/recommendations?limit=10` | 登录 | `{subject_type:'platform_user', subject_id, model:{key,version,method}, batch_id?, fallback_used, items:[...]}` | 登录 + CSRF（GET 不需要 CSRF）；**规则实时计算**：候选=统一 Popularity 池（前 300）→ 排除该平台用户 `t_platform_rating` 全部评分与 `t_user_favorite` 收藏 → 若 `t_user_interest` 有正权重且 `preferred_tags` 非空，则按标签命中重排（标签来源 author/publisher/subject 与图书匹配，匹配得分 = Σ 命中标签权重）→ 无兴趣或全无命中时返回 Popularity 排序并 `fallback_used=true`，`reason_code` ∈ `interest_match` / `popular_fallback` / `cold_start_popularity`；`model_key='rule_interest_popularity'`（规则，不是协同过滤模型）；不生成 `t_rec_batch`（规则实时计算，仅写请求日志，`batch_id` 记录所用 popularity current 批次 id 或 NULL）。 |
| `GET /api/recommend/{user_id}`（旧） | `limit` | 旧结构字段保留 + `subject_type:'bx_user'`, `deprecated:true`, 新字段附加 | 兼容；内部转调 BX 逻辑；P2 已修路由顺序 |
| `GET /api/books/new-releases` | `limit` | OL 无评分新书规则榜（按 `ol_books_clean` 真实字段排序，标注“规则排序·未接入模型”） | 公开；仅真实字段，无封面/简介返回 null |
| `GET /api/models` | — | 注册表全量（按 family/role 排序），含 val/test 双列、caveats、artifact 元信息 | 公开只读 |
| `GET /api/models/{model_key}/versions` | — | 该 key 所有版本 | 公开只读 |
| `POST /api/admin/serving/default` | `{model_key, version}` | 新默认配置 | admin + CSRF；校验：注册表存在、`role != 'experiment'`、`role` 为 `production_candidate` 或 `baseline`、`status='active'`；若为 `production_candidate` 还须存在 `subject_type='bx_user'`、`status='ready'`、`is_current=1` 且 `model_key/model_version` 匹配的当前批次；MCCLK/NCF/MLP 返回 409；只影响新请求读取配置，不重导出 |
| `GET /api/admin/rec-batches` | 分页 | 批次列表/状态/current | admin |
| `POST /api/admin/rec-batches/{id}/activate` | — | 结果 | admin + CSRF；仅 `status='ready'` 且模型非 experiment、同 `(subject_type,method,subject_scope)` 事务切换 current（§4.5） |
| `GET /api/admin/rec-batches/{id}/items?subject_id=&limit=` | — | 明细只读（含旧批次） | admin |
| `POST /api/admin/models/{id}/status` | `{status}` | 更新生命周期 | admin；`active` 仅允许 `production_candidate` 且存在 ready/current 批次；不可将 experiment 置 active；`disabled/retired` 前校验不是默认模型 |
| `POST /api/admin/outbox/{id}/requeue` | — | 将 `dead` 重置 `pending`、attempts=0 | admin + CSRF |
| `GET /api/stats/*`（P5 扩展） | — | 真实聚合 + `generated_at` | 见 P5 |

- **请求日志**：每次推荐接口（bx/me/popular/旧路径）写 `t_rec_request_log`（`requested_at` UTC，`latency_ms`，`model_key`，`batch_id`，`fallback_used`，`fallback_reason`）；写日志失败只记服务日志、不影响响应（独立短事务 try/except）。`subject_type='anonymous'` 可用于 popular。
- **推荐刷新 worker**（`p_book/stream/rec_refresh_worker.py` 或 `app` 内脚本；P4-B 交付最小版本）：读 `t_rec_dirty_user WHERE processed_at IS NULL`，对每个用户执行 `recompute_user_interest`（若尚未由 P3-B 完成）并置 `processed_at`；平台推荐为实时计算，无需生成批次。脚本可 `--once`/`--loop`，记录运行说明。
- **旧 `/api/predict/baseline`**：保留 SQL 规则并标注；MLP 仅注册展示，**不**在本阶段接入推理（明确限制，不宣称已接入）。
- **验收标准**：
  1. `/api/recommend/bx/11676` 返回 200，`model.key` 为当前默认（P4-A 激活后为 `lightgcn`），条目 20 条内（按 limit），不含其已评分图书；切换/激活不同批次后响应变化且旧批次可在 admin 查。
  2. 构造一个不在当前 LightGCN 批次 `t_rec_item` 中的 BX 用户（如无交互/非 warm 用户），接口回退 Popularity 且 `fallback_used=true`、`fallback_reason` 正确、列表非空；无批次时同样有兜底。
  3. `/api/me/recommendations`：未登录 401；新注册用户返回 `cold_start_popularity`/热门且 `subject_type='platform_user'`；仅返回平台用户表数据；评分/收藏后对应 isbn 不再出现；有正兴趣标签时出现 `interest_match` 且重排可复算；不产生 `t_rec_batch` 平台批次（或若实现批次需文档一致——本计划不生成）。
  4. 旧 `/api/recommend/{id}` 仍 200 带 `deprecated/subject_type`；`/api/recommend/popular` 200 非空且口径与 3.7 一致（前 300 池、≥25、排除已评分）。
  5. 模型管理：注册表 8 条可见含 MCCLK val/test 与 caveats；`POST /api/admin/serving/default` 对 MCCLK/NCF/MLP 返回 409；P1 初始默认 popularity；LightGCN 在批次 ready + current + status active 后才能设为默认；普通用户调用返回 403。
  6. 批次激活：非法（非 ready、跨 scope、模型 experiment）被拒；事务失败（模拟）后原 current 不变；`SELECT * FROM t_rec_batch WHERE is_current=1` 对每个 `(subject_type,method,subject_scope)` 至多 1 行。
  7. 请求日志行数 = 调用次数（抽样），字段含 latency/fallback/model/batch；`outbox dead` 重入接口可用。
- **依赖**：P1、P3-A（行为/平台评分收藏）、P3-B（兴趣与脏用户）、P4-A（批次）。

---

### P5 前端改造、页面展示、构建与 frontend 镜像部署

**目标**：一次性完成前端改造与页面文案纠正，构建并通过重建 frontend 镜像上线；全部指标来自真实接口。

- **新增前端文件**：`web/src/api.js`（fetch 封装：JSON、检查 `r.ok`、401 触发未登录态、403/422/5xx 错误消息统一、自动携带 `X-CSRF-Token`）、`web/src/store.js`（轻量 reactive：当前用户、登录态；不引入 Pinia）、`web/src/components/AuthPanel.vue`、`web/src/components/AdminView.vue`（admin 可见）。
- **修改页面**：
  - `BooksView.vue`：修 B4（每次打开详情先 `dispose` 旧图表并重新 `init`，`onBeforeUnmount` 正确解绑 resize）；关键词/作者/年份/最低评分/排序筛选；详情展示 `ol_enriched` 与来源，未覆盖显示“在线数据库尚未收录”；封面/简介缺省占位文案“在线数据库尚未收录”（不得伪造）；登录后可评分（1–10）与收藏/取消收藏（调用便捷接口/事件接口）；打开详情上报 `book_view`，搜索防抖后上报 `search`。
  - `ProfileView.vue`：改为“我的画像 / 兴趣偏好”；删除“满 5 条并入协同过滤”的未实现文案；展示平台用户 `t_user_interest`（真实权重与 policy_version）、`preferred_tags` 编辑（PATCH profile）、评分/收藏列表；BX 用户画像仅作为“BX 数据集演示”分组保留并明确标注。
  - `RecommendView.vue`：顶部切换“我的推荐（平台账号，需登录）”与“BX 数据集用户演示”；显示 `subject_type` 徽章、模型 key/version、批次号、`fallback_used`、`reason_code/reason_text`、封面占位；点击推荐项上报 `rec_click`（携带 batch/model/rank）；登录用户可收藏/评分；提示图外图书不参与 LightGCN 排序。
  - `ModelsView.vue`：数据来自 `/api/models`，分“评分预测（MAE/RMSE）”与“推荐排序（Recall/NDCG@20）”两类展示；去掉硬编码文案；展示 role/status/caveats/artifact 哈希；val/test 分列标注数据集与协议。
  - `DashboardView.vue`：保留现有卡片/评分分布/清洗账目；新增“平台运营（真实行为）”卡片（平台用户数、行为事件按类型、收藏、平台评分、今日推荐请求、批次数）；“推荐服务”图（模型使用占比、兜底占比，来自 request log）；“事件链路”图（outbox pending/dead 与分钟事件趋势）；与“历史回放”区块视觉分隔并各自标注数据来源；无数据 0/暂无。
  - `ReplayView.vue`：保持历史回放；修 `:key` 增加 run_id/`window_start` 唯一性与 resize 注册；标注“历史事件回放·模拟时间”。
  - `App.vue`：顶部显示登录状态/用户名/退出/登录入口；admin 显示“模型与批次管理”Tab；保留 8 页并新增 Auth/Admin 必要 Tab；无 vue-router。
  - `AboutView.vue` / 系统说明：按实际（Phase 7 后）更新模型定位文案（Popularity 基线/兜底、LightGCN 服务候选、MCCLK 实验、MLP 仅注册展示、数据来源说明）。
- **构建与部署（高资源，获批后串行执行）**：
  1. 构建前检查内存/磁盘并记录；`cd bigdata-lab/web && npm run build`（不新增 npm 包；若失败查看输出，不在计划内修改依赖）；构建产物核对 `dist`。
  2. `docker compose -f compose.yaml -f compose.host.yaml --profile web build frontend` 重建镜像；`docker ... up -d frontend`（或 recreate）重建容器；验证 `http://127.0.0.1:18080/` 返回新页面与 `/api/` 反代正常。此步骤仅重建 frontend；api 仅在 P2–P4 代码改动后按需重启（记录）。
  3. 保留 P0 `web_dist_before` 作回滚。
- **验收标准**：
  1. 构建成功、无控制台错误（抽查登录、搜索、详情、评分/收藏、推荐、模型页、管理页、回放页）；8 个旧页面仍可访问；
  2. 所有页面展示数字与对应接口/SQL 抽样对账一致；无预填假数据；空/未登录状态诚实显示登录提示或“暂无”；
  3. 文案纠正落地：无“满 5 条并入协同过滤”表述；OL 未收录显示“在线数据库尚未收录”；MCCLK 不出现“默认/主模型”表述；历史回放与平台实时分区标注清晰；
  4. B4/B11 复测通过；推荐与图书页点击/收藏/评分产生真实事件（在 P6 全链路再核）。
- **依赖**：P2、P3-A、P3-B、P4-B。

---

### P6 集成测试、数据口径审计与文档

- **新增（均在 `项目代码/stage7_integration/`）**：
  - `tests/api_smoke.py`：标准库 HTTP 端到端（注册→登录→me→搜索/详情→事件/评分/收藏→推荐（bx/me/popular）→模型/管理（admin）→退出→401），输出 `test_results.json`；
  - `tests/test_idempotency.py`：重复 `event_id`（串行/并发）、重复收藏/取消、重复重放（重发 Kafka 同事件→重算后统计/兴趣不变）、`recompute_user_interest --verify`；
  - `tests/test_isolation.py`：平台用户与 BX 用户同数值 ID 不串数据；`t_recommendation`/旧表行数与内容哈希不变；旧接口兼容；
  - `tests/test_event_pipeline.py`：outbox→Kafka→Spark/批重算对账（`t_behavior_stats_minute`、`t_user_interest`、`t_rec_dirty_user`），Kafka 停/恢复或 relay 失败重试；
  - `tests/test_rec_batches.py`：批次 current 唯一、激活失败不覆盖、回退 Popularity、排除规则（全部已评分 + 收藏）、图外/未在批次用户非空；
  - `tests/test_protected_artifacts.py`：复核 P0 manifest（阶段一至六产物与旧平台文件哈希）、旧 12 表行数不变；
  - `audit/fake_data_scan.md/json`：扫描新增前端/API，确认无硬编码业务数字、无假封面假简介、无“未实现却宣称实现”文案；
  - `reports/stage7_acceptance_report.md`：实施结果、命令、指标、已知限制、回滚步骤（前端回退 `web_dist_before`、停止新进程、新表保留不影响旧功能、旧接口兼容）。
- **测试数据纪律**：测试账号/事件使用唯一前缀 `s7test_`（或测试运行 id），测试后按记录的 ID 精确清理新增表中的测试行；不删除/修改旧表数据；不在日志中打印密码/token。
- **文档同步**：阶段七实施完成后按获批范围更新 `docs/` 与 `README.md`（本轮修订不改这些文件）；本目录三份文档保持与实际一致。
- **验收标准**：
  1. 所有测试通过并留档 JSON；受保护文件 0 变更；旧 12 表行数不变；
  2. 端到端演示路径可复现：注册/登录→浏览/搜索→评分/收藏→「我的推荐」变化→点击→大屏平台行为/请求统计变化；BX 演示用户返回 LightGCN 批次并带来源；
  3. 假数据扫描无违规项；
  4. 回滚预案演练记录完成；已知限制（限流单进程、OL 覆盖 214、无封面/简介/OL 扩展集未入库、MCCLK 实验、图外图书兜底、MLP 未接推理）写入报告。
- **依赖**：P5。

---

## 4. 关键设计契约（供实施与验收对照）

### 4.1 事件幂等与事务（P3-A 核心）

- 事实表主键 `event_id`；重复判定仅：`IntegrityError` 错误码 `1062` 且冲突对象为 `t_behavior_event.PRIMARY`/唯一键 → `duplicate:true`，无副作用。
- 其他数据库错误（1048 NOT NULL、1406 截断、1366 类型、1452 等）→ 回滚 + 真实错误响应，**不**当重复。
- 同一事务：`t_behavior_event` + 副作用（`t_platform_rating` / `t_user_favorite`）+ `t_event_outbox`；`commit` 成功才返回 `accepted`。

### 4.2 兴趣状态重算（`interest_v1`）

- 来源：`t_behavior_event`（仅 `actor_type='platform_user'`，按 `event_id` 唯一）+ 当前状态表 `t_user_favorite`、`t_platform_rating`。
- 单本图书交互分 `s(user, book)`（确定性）：
  - 当前在 `t_user_favorite`：`+3.0`（状态制，取消即无此项，无减法、无 0 截断）；
  - 当前在 `t_platform_rating`：`(rating - 5.5)`（范围 −4.5..+4.5，负值表示负反馈，保留符号）；
  - `book_view` 事件：`1.0 × LEAST(该用户对该书视图事件数, 3)`；
  - `rec_click` 事件：`1.5 × LEAST(该用户对该书点击事件数, 3)`；
  - `search`：不产生兴趣权重（仅记录统计，避免关键词→标签模糊映射；`rate`/`favorite_add`/`favorite_remove` 事件不另行计分，只通过当前状态生效，避免重复计数）。
- 标签展开：图书标签 = `bx_books_clean.author`、`bx_books_clean.publisher`、以及当 `feat_books.ol_subjects` 实际存在且非空时的 subject（按分隔符拆分、去空白、去重；没有真实数据不生成）。
- 汇总：`weight(user, tag) = Σ_{book 含该 tag} s(user, book)`；存储保留符号（评级用正值或 `max(weight,0)` 由读取逻辑决定，需在实现中固定并文档化——本计划规定：**表内存原始带符号权重**，展示与重排时仅使用正权重）。
- 重算：对用户事务内 `DELETE FROM t_user_interest WHERE user_id=?` 后由 SQL/计算重新插入并写 `policy_version='interest_v1'`、`updated_at=UTC now`；重复执行结果一致；流（P3-B）仅在批次内触发同一重算函数，独立脚本 `recompute_user_interest.py` 可 `--all/--users/--dirty/--verify`。
- 变更策略必须升版本号（如 `interest_v2`）并在文档记录差异，不原地改规则。

### 4.3 分钟统计重算

- 维度 `(window_start, event_type)`，`window_start` 为 `event_time`（UTC）截断到分钟。
- 任一微批/重算只确定“受影响窗口集合”，随后从 `t_behavior_event` 对该窗口做全量 `COUNT(*)` 重算并覆盖（先删后插或等价幂等 Upsert）；晚到事件按其 `event_time` 落入对应窗口重算；多微批同分钟、重放、重启均结果一致。

### 4.4 Outbox 状态机

```
pending ──发送成功 + 条件更新成功──► published
   │
   ├─失败: attempts+1; next_retry_at=now+min(2^attempts,300)s;（attempts<max）仍 pending
   └─失败: attempts>=max(10) ──► dead ──admin requeue──► pending(attempts=0, next_retry_at=now)
```
- 轮询：`status='pending' AND next_retry_at<=UTC_TIMESTAMP(3) ORDER BY id LIMIT 100`，索引 `(status,next_retry_at)`。
- 重复投递：Kafka 发送成功但 `published` 更新失败→仍 pending→再发；下游不依赖“恰好一次”，通过事件主键与全量重算保证无重复副作用。

### 4.5 推荐批次 current 与切换

- 唯一：`current_key = IF(is_current=1, CONCAT(subject_type,'|',method,'|',subject_scope), NULL)`，`UNIQUE`；不同 scope/主体/方法互不干扰。
- 生成：`building` → 校验（行数、内容、排除规则）→ `ready` 或 `failed`；失败不触碰任何 current。
- 切换（`activate_batch`，事务）：`SELECT ... FOR UPDATE` 锁定目标批次与当前同分组批次；校验目标 `status='ready'`、`model_key` 对应注册表非 experiment、`n_subjects>0` 且明细数= `n_subjects×rank 上限`；旧 current 置 `is_current=0, status='superseded', superseded_by=新id`；新批次置 `is_current=1, activated_at=UTC now`；提交；任一步失败回滚，current 不变。`t_system_config` 默认模型切换另行校验（§3.6/§4.6）。

### 4.6 模型注册 role/status 与 8 条种子

- `role`（用途）：`baseline`（规则基线/兜底）、`production_candidate`（离线评估通过、可作推荐服务候选）、`experiment`（实验模型，禁设默认）、`rating_model`（评分预测，不参与推荐排序）。
- `status`（生命周期）：`registered`（已登记产物的静态记录）→ `active`（被允许作为推荐服务默认：仅 `baseline`/`production_candidate`，且 `production_candidate` 还须存在 ready 且 current 的批次）→ `disabled`/`retired`。
- P1 种子（恰好 8 条；指标由脚本从既有报告读取，这里列来源）：

| # | model_key | version | role | P1 status | 产物/指标来源（只读） |
|---|---|---|---|---|---|
| 1 | `popularity` | `v1` | baseline | `active`（初始默认） | 规则；test 指标取自 6.3-C `final_test_v2_1/baseline_comparison.csv`（R@20 0.6088 / N@20 0.3799）；val 未单列则 null 并注明 |
| 2 | `lightgcn` | `emb64_L2_lr1e-3_reg1e-3` | production_candidate | `registered` | `stage5_lightgcn/checkpoints/lightgcn_final.pt`（36,510,057 B，md5 d292a1fd…、sha256 787b35f2…），val 0.5902/0.4096、test 0.5942/0.4053 取自 `metrics_summary.json`；`artifact_meta` 记映射与训练数据哈希 |
| 3 | `mcclk_e1` | `v2.1` | experiment | `registered` | `.../E1_MCCLK_BCE/grid/lr0.001_reg0.001/best_checkpoint.pt`；val/test 从 `summary.json`/`test_results.csv` 读取 |
| 4 | `mcclk_e2` | `v2.1` | experiment | `registered` | E2 同上 |
| 5 | `mcclk_e4` | `v2.1` | experiment | `registered` | E4 同上 |
| 6 | `mcclk_e5` | `v2.1` | experiment | `registered` | E5 同上 |
| 7 | `mlp_rating_predictor` | 由 `model_metrics`/阶段三报告确定（脚本读取，如 `full`） | rating_model | `registered` | `model_metrics` 当前行（MAE 0.4845 / RMSE 0.6225）与 `stage3_text/models/mlp_*.pt`（脚本核对实际文件）；caveats：评分预测用途、阶段七仅登记展示、未接推理 |
| 8 | `ncf_neumf` | 由 `model_metrics` 确定（如 `full`） | experiment | `registered` | `stage4_ncf/models/ncf_best.pt`；`model_metrics`（0.5048/0.3445）；caveat：低于 Popularity 基线（0.5120/0.3507），不设默认 |

- 四条 MCCLK 的 `caveats`：项目适配版 v2.1、kNN top-10k 子集评估、KG 仅作者关系、E2 best_epoch=80 达上限、E3 未实施、四组均未超过 LightGCN/Popularity、不得设为默认。
- 所有 `artifact_path` 用仓库根相对路径（`项目代码/model_datasets/...`，`/` 分隔）；`artifact_meta` 记录映射文件/训练数据/模型代码哈希。验收逐条按 `model_key` 检查 8 条；不补虚构条目。

### 4.7 认证安全（P2）

- PBKDF2-SHA256 200,000 次 + 16B 随机盐；常量时间比较；无明文口令入库/入日志。
- 会话 token 32B 随机，库中仅 SHA-256 十六进制（`token_hash`）；登录成功新建并轮换（携带旧 sid 时吊销旧会话）；登出吊销；过期/吊销即拒。
- Cookie：`HttpOnly`、`SameSite=Lax`、`Path=/`、`Secure` 可配置（`auth.cookie_secure`）；默认 TTL 168h。
- CSRF：双提交（`csrf_token` 非 HttpOnly Cookie + `X-CSRF-Token` 头），写接口全部校验，并校验同源 `Origin`；失败 403。
- 登录失败：同用户名连续 5 次锁 15 分钟（`failed_login_count`/`locked_until`）+ 进程内 IP 限流（20 次/5 分钟）；错误信息统一。用户名归一化 `trim+lower`；`^[a-z0-9_]{3,32}$`；冲突 409。口令 8–72、字母+数字。
- 可信代理：仅当直连对端属于可信代理地址集合时才接受 `X-Forwarded-For` 首地址，否则使用直连地址。
- 首个管理员：`init_admin.py` 交互/环境变量传口令；存在任何 admin 即拒绝；公开注册不能设 role；无提权接口。

### 4.8 ISBN 映射、OL 扩展集、覆盖范围与排除规则

- **ISBN 映射口径**：`ol_books_clean` 2,443 条；978 前缀 2,367 条；979 前缀 76 条（**不转 ISBN-10**，`isbn10=NULL`，`method='unconvertible_979'`）；标准 13→10 换算须做原 13 位与结果 10 位校验位验证（含末位 `X`），非法记 `method='invalid'`；有效换算后检查 `bx_books_clean` 是否含该 10 位（`bx_hit`）。前置审查在未过滤原 ISBN 校验位时实测命中 **214**；本脚本过滤后的命中数以 seed 报告为准，若 <214 须列出被过滤条数并在文档说明，不用估算替代。变体匹配 627 条**未确认**，不写入映射表、不对外宣称。重复/冲突规则：`t_book_isbn_link.isbn13` 为主键（OL 的 `isbn` 也是主键，理论上无重复；若出现同一 isbn10 对应多条 isbn13，以校验位正确的 978 记录优先并记 `method` 说明，冲突不静默覆盖）。API 经映射查询 OL：命中显示字段并标来源，未命中（含 979/无效/不在 OL）返回 `null` + `not_covered`，页面显示“在线数据库尚未收录”。
- **OL 扩展集（磁盘 5,040 本 / 2,803 简介 / cover_url）**：**本轮不导入、不修改 `ol_books_clean`、不新增列、不把它描述成在线数据**；在 `stage7_system_audit`/计划/页面注记为“待单独审批的离线增强数据集”；页面文案只能用“在线数据库尚未收录”。
- **适用覆盖范围**：LightGCN 导出与 Popularity 统一批次均覆盖 47,020 图内 warm BX 用户（`subject_scope='bx_warm_47020'`）；阶段四映射的 68,160 用户不等于 47,020，**47,020 是数据集图内用户，不是平台注册用户**；平台用户仅用平台表 ID。接口以“当前批次中是否存在该 BX 用户的明细行”判断命中；不在当前批次（无行/非 warm）一律回退 Popularity（批次有行优先，否则统一 SQL 兜底），不返回空列表。
- **排除规则（产品展示过滤，不改变离线评估）**：推荐返回前排除：BX 用户在 `bx_ratings_clean` 中**全部**已评分图书（不仅训练正样本；导出时即排除，SQL 兜底同样排除）；平台用户排除 `t_platform_rating` 全部评分 + `t_user_favorite` 当前收藏。阶段五/六离线评估口径（候选集、排除 train 等）保持原样不受此影响；图外（95,591 之外）图书不参与 LightGCN 模型排序，只能由 Popularity 兜底批次/SQL 兜底或 `/api/books/new-releases` 新书入口提供，并在 `item_space_note`/返回字段说明。

### 4.9 限流与匿名（P3-A）

- 进程内令牌桶（带锁、单调时钟）：IP `30/min`、`anon_id` `60/min`、登录用户 `120/min`（配置见 `t_system_config`）；超限 429 + `Retry-After`；请求体 ≤8KB（超限 413）；字段长度上限（`query_text` 200、`session_key` 64、`payload` 仅白名单键）。
- 匿名 `anon_id` 由前端 `crypto.randomUUID()` 生成存 localStorage；明确“匿名事件只用于统计与冷启动规则，不做个性化，不参与兴趣重算”；不提供匿名转登录合并。
- 文档明确：单 api 容器进程内限流；重启清零、多实例不共享——当前部署为单实例，如扩容需外部共享限流（不在本阶段范围）。

### 4.10 离线/服务运行操作约定（P3-B、P4-A、P5 共用）

- 所有离线脚本位于 `项目代码/stage7_integration/` 或 `bigdata-lab/p_book/stream/`（新增文件）；不修改既有阶段一至六脚本。
- 容器内运行的脚本：workspace 挂 `/lab:ro`，工作目录 `/lab`，只写 `/checkpoints`；日志路径 `/checkpoints/logs/`（`--log-file` 或 shell 重定向）；日志不打印密码/token/完整连接串。
- 宿主机运行的导出脚本：连接信息从环境变量（`S7_MYSQL_HOST/PORT/USER/PASSWORD/DATABASE`；不落盘、不写进报告）；执行前打印内存/磁盘检查；退出码非 0 表示失败。
- 所有常驻/一次性任务命令、启动时间、停止方式写入对应阶段报告与 `reports/p3b_runbook.md`；容器重启/镜像构建操作仅在对应阶段获批后执行并在报告记录。

---

## 5. 阶段依赖与执行顺序

```
P0 基线固化
  └─► P1 平台表 + 8 条模型种子 + ISBN 映射（默认 Popularity，LightGCN 仅 registered）
        ├─► P2 修复 API（关键词/分页/B1/B2）+ 认证/权限/基础接口
        │     └─► P3-A 事件接入/事务/幂等/Outbox
        │           └─► P3-B Kafka 中继 + Spark 重算（分钟统计/兴趣/脏用户）
        │                 └─► P4-B 推荐接口/兜底/平台规则推荐/模型管理
        └─► P4-A 兼容性验证 + LightGCN/Popularity 导出 + 批次（可早于 P2，但需单独获批并避开其他高资源任务）
P4-B + P5 ─► P6 集成测试/审计/文档 ─► 人工验收
```

- **资源调度硬规则**：P4-A 导出、P3-B Spark 作业、P5 npm build/镜像构建**不得并行**；每次执行前检查宿主内存与磁盘并记录；宿主可用内存约 0.40GB，任何一步若不足即停止并提供释放建议（不由本计划自动清理内存/删文件/停进程）。
- 风险提示：
  - Spark local 模式 JVM+driver 本身约需 1GB；workspace 上限 3GiB、宿主可用 0.40GB，启动流作业可能触发换页/OOM：先 `--once` 小批量验证，必要时先验收已录制批次或暂以 P3-A/P3-B 独立重算脚本保证链路（流作业仍按计划交付，运行方式可降到按窗口批处理触发，记录实际选择）。
  - MySQL buffer pool 128MB：新表查询均带主键/覆盖索引；`/api/summary` 用进程内缓存；不修改 MySQL 配置。
  - `/lab` 只读：新生成物写 `项目代码/stage7_integration/`（宿主机）或 `/checkpoints`（容器）；SQL 文件通过宿主机 stdin 导入。
  - Kafka 单 broker RF1：无副本冗余，broker 不可用时 outbox 保持 pending 并在恢复后补发（验收覆盖）；不在计划内改 Kafka 配置。
  - `git` 未跟踪文件多：P0 以 SHA-256 清单为准；不执行 `git clean`，不把未跟踪文件当垃圾。

---

## 6. 阶段验收总清单（实施完成后逐项核对）

- [ ] P0：`pre_change_manifest.json`（路径/大小/修改时间/SHA-256）覆盖代码/SQL/Compose/前端/src+dist/阶段四映射/阶段五/六产物；`mysql_dump_practicum_before.sql` 与 `web_dist_before/` 存在；`check_protected.py` 0 差异
- [ ] P1：16 张新表 DDL 可重复执行、旧 12 表不变；注册表恰好 8 条且逐条核对；初始默认 Popularity，LightGCN 为 `registered`；`t_book_isbn_link` 统计=2,443/2,367/76/实际命中并含差异说明；无 Windows 绝对路径
- [ ] P2：关键词过滤/`total` 一致/空关键词/`page>=1` 回归通过；B1/B2 修复；注册/登录/登出/轮换/CSRF/锁定/admin 初始化/限流按 §4.7 通过；`t_metric_cache` 不存在
- [ ] P3-A：`event_id` 幂等（串行+并发）；非 1062 不判重复；事件+副作用+outbox 同事务且提交后才返回 accepted；匿名限流/载荷限制
- [ ] P3-B：topic `platform-behavior-events-v1` 显式创建 3 分区；relay `--once/--loop`、退避/死信/重入；分钟统计按事实表全量重算与对账；`interest_v1` 重算幂等、收藏取消无漂移；新 topic 端到端验收
- [ ] P4-A：只读加载兼容性检查已做且有结论；导出前哈希/映射/行数断言通过；LightGCN 批次 47,020×Top-20、0 条用户已评分、图内范围声明；统一 Popularity 批次与 SQL 兜底同定义；失败不覆盖 current
- [ ] P4-B：`subject_type` 隔离；BX 命中判定与不在批次回退非空；平台规则推荐排除评分收藏、来源/理由/兜底字段；`current_key` 唯一；MCCLK/NCF/MLP 不可设默认；请求日志与调用一致；旧接口兼容
- [ ] P5：一次构建 + 重建 frontend 镜像上线；文案纠正（兴趣引导、在线未收录、MCCLK 定位、历史回放分离）；B4/B11 复测；页面数字与接口对账
- [ ] P6：全测试通过留档；受保护文件 0 变更；假数据扫描无违规；旧表行数不变；验收报告含限制与回滚步骤；测试数据清理
- [ ] 全程：未新增依赖、未改 Compose/`.env`、未触碰 cinelab、未改 MySQL 配置/未清理 Docker、未重训模型

---

## 7. 审查问题 → 修订位置对照

| 审查报告编号 | 问题 | 本计划修订位置 |
|---|---|---|
| P0-1 | `/api/books` 关键词 `''=''` 恒真；`total` 同条件；`page>=1`；回归测试 | §0#1、§3.3 P2 第一项、P2 验收 1 |
| P0-2 | `INSERT IGNORE` 掩盖非重复键错误；事件/副作用/outbox 同事务；提交后才返回成功 | §0#2、§4.1、P3-A 节、P3-A 验收 1/2 |
| P0-3 | 兴趣状态确定性重算；取消收藏不减法截断；记录策略版本 | §0#3、§4.2、P3-B 验收 4 |
| P0-4 | 分钟统计按事实表完整窗口重算 | §0#4、§4.3、P3-B 节 foreachBatch 步骤 b |
| P0-5 | Outbox 初始时间/索引/退避/死信/重复投递 | §0#5、§4.4、P1 `t_event_outbox`、P3-B 验收 2 |
| P0-6 | current 唯一维度；`activated_at/superseded_by`；失败不覆盖 | §0#6、§4.5、P1 `t_rec_batch`、P4-A/P4-B 验收 |
| P0-7 | 注册表 8 条；role/status 语义；P1 默认 Popularity、LightGCN 不 active；路径规范化 | §0#7、§4.6、P1 验收 2/3 |
| P0-8 | 管理员初始化；认证安全全套 | §0#8、§3.4、§4.7、P2 验收 2–5 |
| P1-9 | ISBN 口径 2,443/2,367/76/214；校验位/X/非法/重复/979；如实返回未匹配 | §0#9、§4.8、P1 seed_isbn_link |
| P1-10 | OL 扩展集不导入、不描述成在线数据、文案 | §0#10、§4.8、P5 文案、§1.5 |
| P1-11 | LightGCN 覆盖 47,020 图内用户；按批次明细判定；回退 Popularity | §0#11、§4.8、P4-A/P4-B |
| P1-12 | 排除全部已评分 + 收藏；不改离线评估；图外走兜底 | §0#12、§4.8、P4-A 断言、P4-B |
| P1-13 | 映射/训练数据/模型代码哈希纳入 P0 与 P4-A；只读加载兼容性先做 | §0#13、§3.5 P4-A 步骤 0、§3.6 断言、P0 验收 |
| P1-14 | UTC 统一、ISO8601 Z、Spark 窗口 UTC | §0#14、§1.3 |
| P1-15 | 匿名限流/载荷/字段长度/进程内局限 | §0#15、§4.9、P3-A |
| P1-16 | Relay/Spark 启动、日志、恢复、checkpoint、topic 显式创建、端到端属 P3 验收 | §0#16、P3-B 节、§4.10 |
| P1-17 | 事件表小结构（source 非空、version 字段、索引） | P1 表定义、§4.4 |
| P2-18 | 缓存二选一 | §0#18、§2 说明 2 |
| P2-19 | 推荐查询索引 | P1 `t_rec_item` 索引、P4-B |
| P2-20 | 构建后重建 frontend 镜像 | §0#21、§1.4、P5 构建部署 |
| P2-21 | 前端 `r.ok`/401 处理 | P5 `api.js` |
| P2-22 | 测试数据清理 | P6 测试数据纪律 |
| P2-23 | `sql/02-features.sql` 缺失；`check.py/verify_runtime.py` 只读 | 不做（不在本阶段范围） |
| P2-24 | 页面文案纠正 | P5 各页面 |

---

## 8. 尚未解决/未核实事项（不猜测，进入对应阶段验证）

1. **LightGCN checkpoint 在宿主机 Py3.11/torch 2.11 下的加载兼容性未验证**（按约束未加载）→ P4-A 步骤 0 首项。
2. **checkpoint 内部 state_dict 键名/形状未核实**（同上）；`torch.load` 的安全序列化参数需实测。
3. **新 topic `platform-behavior-events-v1` 端到端（outbox→Kafka→Spark→MySQL）未验证**；现有证据仅为 connector jar 存在 + 历史回放曾成功 → P3-B 验收。
4. **Spark 流作业实际内存峰值未测**（宿主可用 0.40GB、workspace 3GiB 上限）→ P3-B 前检查，必要时先批处理重算。
5. **OL 校验位过滤后的 ISBN 命中数**（可能 ≤214）→ P1 seed 实测并在报告说明差异。
6. **MySQL 服务端 `time_zone=SYSTEM` 的实际值**未核实 → 以连接级 `SET time_zone='+00:00'` 规避，不在依赖服务器默认值。
7. **4,000+ 用户未在 LightGCN 批次时的兜底列表长度与排序细节**（如排除后不足 10 条）需实现时固定规则并加测试（本计划规定补足/截断策略以 P4-B 实现为准，验收要求非空、无重复）。
8. 阶段三 `mlp_*.pt` 具体文件与 `model_metrics` 版本字段的精确取值由 `seed_model_registry.py` 运行时读取并记录（本计划不手抄指标）。
9. 既有 `sql/02-features.sql` 缺失不影响本阶段（不重建库）；`README`/`docs` 更新在 P6 实施后执行。
10. 平台用户推荐为请求时规则计算（不落 `t_rec_batch`），若后续要求“平台批次化”需另立设计；当前按本计划实现并在验收说明。

---

## 9. 本轮只读安全声明

本轮仅修改 `项目代码/stage7_system_audit/` 下三份规划 Markdown；**未执行 P0，未创建数据库备份，未执行 SQL，未修改业务代码，未创建任何表，未启动 Kafka/Spark，未训练/导出模型，未重启/重建容器，未安装依赖，未修改 Compose/`.env`，未触碰 cinelab**。当前执行停在规划修订验收点，等待人工审阅确认后再启动 P0。
