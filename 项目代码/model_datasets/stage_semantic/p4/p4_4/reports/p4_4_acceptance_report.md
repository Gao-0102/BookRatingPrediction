# P4-4 实施报告：FastAPI 真实推荐接口接入

日期：2026-12-29　|　状态：已完成，等待人工验收（不进入 P4-5）

## 1. 修改/新增的文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `bigdata-lab/app/recommendations.py` | **新增** | 只读推荐查询路由（5 个接口 + 公共工具），约 260 行 |
| `bigdata-lab/app/api.py` | 修改（3 行） | 导入并挂载 recommendations 路由；将 `/api/recommend/popular` 声明移到 `/api/recommend/{user_id}` 之前（修复 P4-0 已记录的既有路由遮蔽缺陷，该路径此前恒返回 422） |
| `bigdata-lab/data/book_id_isbn_map.csv` | 新增（数据文件） | `bx_book_id,isbn` 映射 270,997 行，由 `unified_books.csv` 派生；容器内 `/lab/data/` 可读，用于复用既有书目服务展示标题/作者 |
| `p4/p4_4/build_book_id_isbn_map.py` | 新增 | 上述映射文件的生成脚本（只读源文件） |
| `p4/p4_4/verify_p4_4_api.py` | 新增 | 26 项 HTTP 验收测试（宿主机直连 API） |
| `p4/p4_4/results/p4_4_test_results.json` | 新增 | 测试结果明细 |

未修改：Docker Compose、Dockerfile、requirements.txt、Vue、数据库结构、旧 12 张表、P4-3 批次数据、P1/P2/P3 任何文件。

## 2. 新增 API 与调用方式

| 接口 | 说明 |
|---|---|
| `GET /api/recommendations?user_id=&user_id_type=bx_user_id[&batch_id=&model_id=&top_k=20&exclude_book_ids=1,2&exclude_read=true]` | 查询已生成批次中的用户推荐；按用户类型隔离；过滤后保留原始 rank、不重排、可能不足 top_k（响应已标注）；自动排除已读的前提已核实（`bx_user_id` 与 `bx_ratings_clean.user_id` 抽样 510/510 命中；`bx_book_id→isbn` 映射 500/500 关联成功） |
| `GET /api/recommendations/models` | 仅展示有 ready 批次的模型（当前 2 个），含 model_id/version/task_type/status/ready_batch_count |
| `GET /api/recommendations/batches?model_id=` | ready 批次列表（batch_id/model/version/数量/生成时间/来源版本） |
| `GET /api/recommendations/batches/{batch_id}` | 批次元信息 + 生成配置 + 模型信息 |
| `GET /api/recommendations/models/{model_id}` | 登记详情 + ready 批次；`online_usable=0` 明确标注"不具备在线推理能力" |

接口契约：响应包含 `batch_id/model_id/model_version/user_id/user_id_type/book_id_type/items[]`；每条 item 含 `bx_book_id/rank/source_rank/score/score_type/reason_code/reason_text/reason_metadata`，并复用既有 `bx_books_clean` 附加 `isbn/title/author`（映射缺失时优雅降级，不阻断）。

## 3. 两个批次接入情况

- Popularity 批次 `3f031fe4…`（940,400 条）与 Semantic Static 批次 `c2c1dc74…`（706,120 条）均可查询；抽样 60 用户（两模型各 30）与数据库明细 **mismatch=0**（book_id/rank/score/reason_code 全等）。
- Semantic 原始 rank 未改变（`rank == source_rank`）；Popularity rank 连续 1..20。
- 平台用户请求不触碰 BX 数据（`user_id_type` 强校验，platform_user_id 返回 404"该用户类型暂无可用推荐批次"）。

## 4. 测试结果：26/26 通过

含：top_k 截取、exclude_book_ids 过滤（排除后 rank 不变）、exclude_read、未知用户/坏 batch_id/坏 model_id/模型-批次不匹配 404、非法 user_id_type 400、模型列表只含有批次的模型、旧接口回归 7 条（`/api/summary`、`/api/books`、`/api/recommend/{id}`、`/api/recommend/popular` 等）、查询前后 `t_rec_batch/item/reason` 行数零变化。

## 5. 受限/未实施

- 仅只读查询：无在线推理、无行为写入、无实时推荐、无 Kafka、无 Vue 改造（留待 P4-5+）。
- exclude_read 为可选参数（默认关闭）；过滤后不回补其他来源，数量可能少于 top_k。
- 书目封面未提供（现有 `bx_books_clean` 无封面字段，未引入新依赖）。

## 6. 环境变更说明

- **重启了一次 api 容器**（`docker restart bdprac-20261206-api-1`，代码经 `/lab:ro` 挂载生效，无镜像重建、无依赖变更）；未动 Compose/Dockerfile。
- 未修改数据库结构；全程只读查询。
- P1/P2/P3 关键资产哈希复算一致（book_embeddings `bfc9fb11…`、user_semantic_embeddings `48e9d3b7…`、P2 Top-20 CSV `fd023a5d…`、train_positive `eb9f8c1f…`）；P4-3 两个批次与 `t_recommendation`（33,050 行）未发生任何变化。

## 7. 结论

P4-4 完成标准全部满足。已停止，不进入 P4-5。
