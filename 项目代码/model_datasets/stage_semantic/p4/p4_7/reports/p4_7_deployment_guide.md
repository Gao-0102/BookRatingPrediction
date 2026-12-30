# P4-7 部署指南（图书评分预测与个性化推荐系统）

> 本指南描述在单机 Docker 环境下将项目完整启动、配置与验收的可重复步骤。

## 1. 前置条件

- Docker Desktop（Windows / macOS / Linux），已分配 ≥6GB 内存。
- 项目仓库完整（含 `bigdata-lab/` 与 `项目代码/`）。
- 镜像（首次构建）：`bdprac-runtime`、`bdprac-api:1-v1`、`bdprac-worker:1-v1`、`bdprac-web:1-v1`、`mysql:8.4.11`、`apache/hadoop:3.4.1`、`apache/kafka:4.3.1`。

## 2. 环境变量（bigdata-lab/.env，绝不入库）

```ini
MYSQL_PASSWORD=<学生口令>            # 必填
MYSQL_ROOT_PASSWORD=<root 口令>      # 必填
HDFS_UI_PORT=19870
MYSQL_PORT=13316
API_PORT=18000
WEB_PORT=18080
INTERNAL_API_TOKEN=<随机长令牌>      # 正式运行必须配置（openssl rand -base64 24）
SESSION_TTL_HOURS=24                 # 会话时长
COOKIE_SECURE=                       # 仅 HTTPS 部署置 true；本地 HTTP 留空
INTERNAL_API_LEGACY_MODE=            # 正式运行必须留空（=1 仅限 P4-5 无令牌本地测试）
```

安全规则（P4-7 收紧后）：
- `INTERNAL_API_TOKEN` 未配置时，BX 内部身份接口**默认拒绝**（fail-closed），不会自动放行。
- `.env.example` 不含真实密钥；`.env` 已 gitignore。
- Cookie 属性：HttpOnly + SameSite=Lax；HTTPS 部署时设 `COOKIE_SECURE=true`。

## 3. 启动（必须双 compose 文件叠加 + web profile）

```bash
cd bigdata-lab
docker compose -f compose.yaml -f compose.host.yaml -p bdprac-20261206 --profile web up -d
```

要点：
- `compose.host.yaml` 钉住本机缓存镜像（缺它会重拉大镜像）；**必须与 compose.yaml 一起用**。
- `--profile web` 启动 api / worker / frontend（动态推荐闭环必需）。
- 不带 `-v`（保护 MySQL/HDFS 数据卷）；首次建表自动执行 `sql/01~03`。

或使用 launcher：`powershell scripts/Start.ps1 -Web`；停止用 `scripts/Stop.ps1`。

## 4. 启动后验证清单

```bash
docker ps --filter "name=bdprac" --format "table {{.Names}}\t{{.Status}}"
# 期望 10 容器：namenode/datanode×3/mysql/kafka/workspace/api/worker/frontend
# mysql、kafka、hadoop 节点应显示 (healthy)

curl http://127.0.0.1:18000/api/summary   # {"books":270930,"ratings":383793,...}
curl -I http://127.0.0.1:18080/           # 前端 HTTP 200
curl http://127.0.0.1:18080/api/summary   # nginx 同源反代验证
docker logs bdprac-20261206-worker-1 --tail 5   # "assets loaded ... worker loop"
```

NameNode UI：http://127.0.0.1:19870（Live Nodes 应为 3）。
MySQL（宿主机）：`127.0.0.1:13316`，库 `practicum`，凭据见 `.env`。

## 5. 用户使用流程

1. 打开 http://127.0.0.1:18080 → 注册（用户名 3-32 位字母数字/下划线/连字符，密码 ≥8 位）→ 自动登录。
2. 「书目检索与画像」：按书名/作者/ISBN 搜索 → 打开图书画像 → 提交评分、收藏。
3. 「个性化推荐」：查看"我的动态推荐（行为驱动）"——每次行为后 Worker 约 5~10 秒生成新批次，页面轮询任务状态（pending/processing/merged/success/failed 均可追溯）。
4. 推荐来源如实标记：语义兴趣推荐 / 热门回退。

## 6. Worker 工作机制

- 独立容器 `bdprac-worker`，命令 `recommendation_worker.py --loop 5`，仅依赖 numpy+pymysql。
- 每轮：回收 >60s 的卡死 processing 任务 → 按 (用户, ID 类型) 分组领取最新 pending（旧任务标 merged）→ 语义候选召回 → 排序（负向兴趣 λ=0.5）→ 批次写 `t_rec_batch/t_rec_item/t_rec_reason`。
- 失败重试 ≤3 次后 failed，错误信息写入 payload 可追溯。

## 7. 测试与回归

```bash
# 历史回归（先停容器 Worker 避免任务竞争）
docker stop bdprac-20261206-worker-1
python 项目代码/model_datasets/stage_semantic/p4/p4_5/test_p4_5.py        # 44 项
python 项目代码/model_datasets/stage_semantic/p4/p4_5/test_p4_5_1.py      # 38 项
python 项目代码/model_datasets/stage_semantic/p4/p4_5/test_metrics_p4_5_1.py  # 10 项
docker start bdprac-20261206-worker-1

# P4-6 API 联调（Worker 运行时）
python 项目代码/model_datasets/stage_semantic/p4/p4_6/test_p4_6_e2e.py    # 19 项

# P4-7 全系统验收（Worker 运行时）
python 项目代码/model_datasets/stage_semantic/p4/p4_7/test_p4_7_e2e.py    # 41 项
node   bigdata-lab/web/test_p4_7_ui.cjs                                   # 13 项（需本机 Chrome）
python 项目代码/model_datasets/stage_semantic/p4/p4_7/test_p4_7_asset_audit.py --cleanup

# 资产审计（dry-run 去掉 --cleanup）
```

## 8. 常见问题

| 问题 | 处理 |
|---|---|
| 启动提示缺 MYSQL_PASSWORD | `.env` 未配置或不在 bigdata-lab/ 下 |
| api/frontend/worker 没起来 | 启动命令漏了 `--profile web` |
| bx_user_id 接口 403 | 请求缺 `X-Internal-Token` 或与 `.env` 令牌不一致 |
| 容器内 pip install 失败 | 网络隔离（internal），包须在镜像构建时安装 |
| Git Bash 路径被转换 | `docker exec` 前加 `MSYS_NO_PATHCONV=1` |
| PowerShell 参数拆分 | 用 `--host=...` 形式或加引号 |
| 回归测试偶发任务状态断言失败 | 检查容器 Worker 是否已停止（见 §7） |

## 9. 正式运行前检查单

- [ ] `.env` 四项安全变量按 §2 配置（INTERNAL_API_TOKEN 必配，LEGACY_MODE 留空）
- [ ] `.env` 不在 git 跟踪中
- [ ] `--profile web` 启动且 10 容器就绪
- [ ] `/api/summary` 返回 383,793 评分口径
- [ ] 注册→评分→动态推荐闭环走通一次
- [ ] `docker logs` 无持续 ERROR
- [ ] HTTPS 环境（如有）设 `COOKIE_SECURE=true`
