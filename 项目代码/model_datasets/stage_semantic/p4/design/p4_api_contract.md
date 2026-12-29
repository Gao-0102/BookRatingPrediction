# P4-0 · API 接口契约设计（p4_api_contract）

- 阶段：P4-0 工程集成前置审查与总体设计
- 编写日期：2026-12-28（UTC+8）
- 文档性质：**接口契约设计，不写代码、不改路由、不启停服务**。现有 `bigdata-lab/app/api.py` 的 14 条 GET 路由**保持不变**；本文 10 条为 P4-4 待实现契约，当前系统中**均未实现**（除复用既有数据来源外，不存在对应路由）。
- 关联：数据字段见 `p4_recommendation_data_design.md`、`p4_model_registry_design.md`、`p4_database_design.md`；架构见 `p4_system_architecture.md`。

---

## 1. 通用约定

### 1.1 基础

| 项目 | 约定 |
|---|---|
| Base URL | `/api`（沿用现有 FastAPI 路由前缀；容器内 `http://api:8000`，宿主机映射 `:18000`） |
| 编码 | 请求/响应均为 `application/json; charset=utf-8`（现行 API 已使用 UTF-8 JSON） |
| 时间 | ISO 8601 UTC，带 `Z`，如 `2026-12-28T10:00:00Z`；数据库 `DATETIME(6)` 存 UTC |
| ID 值类型 | 一律字符串（即使是数字 ID，如 `"100002"`），避免 JavaScript 精度与前后端类型不一致 |
| 请求追踪 | 响应头 `X-Request-Id`（服务端生成或回传客户端 `X-Request-Id`）；错误体带 `request_id` |
| 版本策略 | 当前不做 URL 版本号（`/api/v1` 留待未来需要时再议）；以契约文档 + `input_schema/output_schema` 版本字段约束 |
| 命名 | JSON 字段 `snake_case`；布尔值用 `true/false`；空值用 `null` |

### 1.2 ID 空间规则（强制，禁止猜测）

| 参数 | 取值 | 规则 |
|---|---|---|
| `user_id_type` | `platform_user_id` / `bx_user_id` | **所有带 `user_id` 的接口必须显式给出 `user_id_type`**。`bx_user_id` 来自 `bx_users_clean`/`user_id_map.json` 键；`platform_user_id` 平台用户体系**尚未建立**（仓库无该字段/表），在 P4-4/P4-5 建表前无有效数据。**禁止假设两者可互换**，也禁止把 `user_index`/`semantic_profile_index` 当作 `user_id` 传入 |
| `book_id_type` | `bx_book_id` / `isbn13` / `isbn10` | 图书标识必须显式给出类型。推荐结果主键统一为 `bx_book_id`（模型输出经映射后的统一口径）；`model_book_index`、`embedding_index` 是模型内部索引，**API 不接受**，必须由适配器转换为 `bx_book_id` 后输出 |
| `model_id` | 逻辑模型标识 | 如 `rec.lightgcn`、`rec.popularity`、`rating.ncf_neumf`；`version` 省略时按 §2.1 规则解析，响应必须回显实际 `model_version` |
| `batch_id` | UUID/ULID 字符串 | 批次唯一标识；不是用户 ID，也不是模型 ID |

> 参数校验顺序建议：1) JSON 与字段类型 → 2) 枚举/ID 格式 → 3) 用户/图书/模型是否存在 → 4) ID 是否在该模型映射内 → 5) 状态/权限。校验失败不得回退猜测其他 ID 空间（如把 10 位 ISBN 同时当 bx_book_id）。

### 1.3 鉴权与权限（设计）

现有系统**无鉴权、无用户登录、无写接口**（阶段七审查；`api.py` 14 条全为 GET）。P4 契约定义如下目标，**当前均未实现**：

| 角色 | 适用接口 | 要求 |
|---|---|---|
| 匿名/只读 | `GET /api/models*`、`GET /api/recommendations/{user_id}`、`GET /api/recommendation-batches/{batch_id}`、`GET /api/users/{user_id}/interest` | 内网开发阶段可匿名；正式部署需网关/API Key 或登录态（待定）。**不得返回超出请求用户的数据** |
| 服务/管理 | `POST /api/recommendations/generate` | 必须 `Authorization: Bearer <admin_or_service_token>`；角色 `admin` 或 `service`；P4-4 先以环境变量 dev token 实现（不落库明文），正式方案待定 |
| 服务 | `POST /api/events` | 必须 `Authorization: Bearer <service_token>`；仅允许 `source=web/api` 的来源；`historical_replay/import` 仅 admin 导入任务可写（且不走在线行为语义） |
| 服务（可选） | `POST /api/predictions/rating`、`POST /api/predictions/book-quality` | 建议要求 `Authorization: Bearer <service_token>` 防止滥用；P4-4 可先内网开放，但契约标记为需鉴权 |

未带/错误 token：`401 UNAUTHORIZED`；角色不足：`403 FORBIDDEN`。**写接口与预测接口不得以匿名开放作为最终状态。**

### 1.4 统一错误体与错误码

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "user_id_type is required",
    "details": [
      {"field": "user_id_type", "reason": "must be one of platform_user_id, bx_user_id"}
    ],
    "request_id": "req_01J..."
  }
}
```

| HTTP | `error.code` | 含义 |
|---|---|---|
| 400 | `INVALID_JSON` | 请求体不是合法 JSON |
| 401 | `UNAUTHORIZED` | 缺少/无效 Bearer token |
| 403 | `FORBIDDEN` | token 角色不足（如普通用户调用 generate） |
| 404 | `USER_NOT_FOUND` | 用户在对应命名空间不存在（未入库/未注册） |
| 404 | `BOOK_NOT_FOUND` | 图书标识不存在或无法映射 |
| 404 | `MODEL_NOT_FOUND` | `model_id`（或指定 `version`）未登记 |
| 404 | `METRICS_NOT_FOUND` | 模型存在但指标文件缺失/未登记 |
| 404 | `BATCH_NOT_FOUND` | `batch_id` 不存在 |
| 404 | `NO_RECOMMENDATION` | 用户存在但没有任何可用批次/旧结果可返回 |
| 409 | `BATCH_IN_PROGRESS` | 同一用户/来源已有运行中的生成批次 |
| 409 | `BATCH_NOT_COMPLETED` | 指定查询的批次尚未完成（`pending/running/failed`），不能作为推荐结果返回 |
| 409 | `MODEL_NOT_AVAILABLE` | 模型未达 `validated/deployed` 或未发布，不允许生成 |
| 409 | `MODEL_ARTIFACT_INCOMPLETE` | 模型产物/预处理缺失（如 E2 权重、Bias 参数、scaler 缺失） |
| 409 | `ID_NOT_IN_MAPPING` | 用户/图书不在指定模型映射范围内（冷启动/未知 ID） |
| 409 | `EVENT_ID_CONFLICT` | 同一 `event_id` 已存在但请求内容与首次不一致，拒绝覆盖 |
| 422 | `VALIDATION_ERROR` | 字段缺失、类型错误、枚举非法、业务校验失败（含 `received_at` 由客户端传入、book-quality 传 user_id 等） |
| 422 | `EVENT_TIME_OUT_OF_RANGE` | `event_time` 超出允许时钟偏差或过旧 |
| 429 | `RATE_LIMITED` | 触发限流（P4 预留，第一版可不实现） |
| 500 | `INTERNAL_ERROR` | 未预期服务端错误（不泄露堆栈/SQL） |
| 501 | `NOT_IMPLEMENTED` | 契约已定义但当前系统尚未实现该能力（**P4-0 现状**） |
| 503 | `MODEL_UNAVAILABLE` | 模型产物缺失/哈希不符/依赖不满足，或模型服务未就绪 |
| 503 | `DEPENDENCY_UNAVAILABLE` | 数据库/对象存储/生成 worker 暂不可用 |

> `409 MODEL_NOT_AVAILABLE` 与 `503 MODEL_UNAVAILABLE` 区别：前者是"该模型未获准用于生成（状态不允许）"，后者是"已登记模型但运行时产物/依赖/校验失败"；二者都不得返回伪造结果。

### 1.5 当前实现状态总览

| 接口 | 当前状态 | 目标实施阶段 |
|---|---|---|
| `GET /api/models` | 未实现 | P4-4（依赖 P4-1 注册数据、P4-2 表） |
| `GET /api/models/{model_id}` | 未实现 | P4-4 |
| `GET /api/models/{model_id}/metrics` | 未实现（旧 `/api/model/metrics` 仅返回 `model_metrics` 表 10 行，无 LightGCN/MCCLK） | P4-4 |
| `GET /api/recommendations/{user_id}` | 未实现（旧 `/api/recommend/{user_id}` 仅 popularity，且 `/api/recommend/popular` 被遮蔽 B1） | P4-4（依赖 P4-3 批次数据） |
| `POST /api/recommendations/generate` | 未实现 | P4-4 + P4-3 worker |
| `GET /api/recommendation-batches/{batch_id}` | 未实现 | P4-4 |
| `POST /api/predictions/rating` | 未实现（旧 `/api/predict/baseline` 是规则演示，不是 NCF/Bias 模型推理） | P4-4/P4-3，**受模型产物完整性阻塞** |
| `POST /api/predictions/book-quality` | 未实现 | P4-4/P4-3，**受模型产物完整性阻塞** |
| `POST /api/events` | 未实现（现有仅 `/api/stream/replay` 历史回放） | P4-5 |
| `GET /api/users/{user_id}/interest` | 未实现（旧 `/api/users/{user_id}` 返回画像表） | P4-4/P4-2 |

> 以上状态是 P4-0 审计事实；本文其余章节描述的是**目标契约**，不表示已具备。

---

## 2. 接口 1：`GET /api/models`

- **目的**：列出已登记的模型版本（注册表只读查询），供前端/运维查看可用状态、版本与产物信息；不触发模型加载或推理。
- **方法/URL**：`GET /api/models`
- **参数（query）**：

| 参数 | 类型 | 必填 | 默认 | 校验/说明 |
|---|---|---|---|---|
| `status` | string | 否 | 全部 | 可重复或逗号分隔：`experimental,registered,validated,deployed,deprecated,unavailable,archived`；非法值 422 |
| `stage` | string | 否 | 全部 | 如 `stage5_lightgcn`；长度 ≤32 |
| `algorithm` | string | 否 | 全部 | 如 `LightGCN` |
| `limit` | int | 否 | 50 | 1–200；越界 422 |
| `offset` | int | 否 | 0 | ≥0；整数 |

- **请求示例**：`GET /api/models?status=validated,deployed&limit=50`
- **响应 200 示例**：

```json
{
  "items": [
    {
      "model_id": "rec.lightgcn",
      "model_name": "LightGCN（阶段五）",
      "algorithm": "LightGCN",
      "stage": "stage5_lightgcn",
      "version": "v1.0.0-stage5",
      "model_status": "validated",
      "artifact_status": "complete",
      "artifact_type": "model_checkpoint",
      "available_for_generation": false,
      "device_requirement": "cpu",
      "created_at": "2026-12-28T10:00:00Z"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

- **字段说明**：`model_id/model_name/algorithm/stage/version/model_status/artifact_status/artifact_type/device_requirement/created_at` 均为 string；`available_for_generation` 为 boolean（仅当状态 `validated/deployed` 且已在部署槽位启用且产物完整时为 true，具体规则由 P4-4 实现，**不得仅凭状态为 validated 就宣称可服务**）；`total` int。
- **ID 空间**：无用户/图书 ID；`model_id/version` 为模型命名空间。
- **鉴权**：只读；目标匿名可读（正式环境可加网关鉴权）。
- **同步/异步**：同步只读。
- **错误码**：422 `VALIDATION_ERROR`；500 `INTERNAL_ERROR`；501 `NOT_IMPLEMENTED`（当前未实现）。

---

## 3. 接口 2：`GET /api/models/{model_id}`

- **目的**：查看单个逻辑模型的详细登记信息（默认返回当前解析版本，可指定 `version`），含产物路径、哈希、版本依赖、状态、已知限制与可用性；不加载模型。
- **方法/URL**：`GET /api/models/{model_id}`
- **参数**：

| 参数 | 位置 | 类型 | 必填 | 默认 | 校验/说明 |
|---|---|---|---|---|---|
| `model_id` | path | string | 是 | — | 需已登记；长度 ≤64；不存在 404 |
| `version` | query | string | 否 | 解析规则见下 | 指定实验版本；不存在 404 |
| `version` 省略解析 | — | — | — | 有 `deployed` 取最新 deployed；否则取最新 `validated/registered`；否则取最新登记；响应回显 `resolved_version` 与 `version_resolution` | — |

- **响应 200 示例**：

```json
{
  "model_id": "rec.lightgcn",
  "model_name": "LightGCN（阶段五）",
  "algorithm": "LightGCN",
  "stage": "stage5_lightgcn",
  "resolved_version": "v1.0.0-stage5",
  "version_resolution": "latest_registered",
  "model_status": "validated",
  "artifact_status": "complete",
  "artifact_type": "model_checkpoint",
  "checkpoint_path": "项目代码/model_datasets/stage5_lightgcn/checkpoints/lightgcn_final.pt",
  "config_path": "项目代码/model_datasets/stage5_lightgcn/reports/metrics_summary.json",
  "metrics_path": "项目代码/model_datasets/stage5_lightgcn/reports/metrics_summary.json",
  "training_data_version": "stage5.train_positive@eb9f8c1f; user_id_map@待P4-1; book_id_map@待P4-1",
  "feature_version": "graph_implicit_rating>=8; no_scaler",
  "id_mapping_version": "stage4.user_id_map@待P4-1; stage4.book_id_map@待P4-1; graph_local_index.v1",
  "dependency_version": {"python": "3.13.14", "torch": "2.16.0+cpu", "numpy": "2.5.5"},
  "device_requirement": "cpu",
  "eval_protocol": "stage5_100cand_test_seed4242",
  "artifact_manifest_path": "项目代码/model_datasets/stage_semantic/p4/registry/manifests/rec.lightgcn/v1.0.0-stage5.json",
  "artifact_sha256": "787b35f23458520086d92f12a089e2fdeea45b9f0480dc5af752e513be48d0ea",
  "artifact_size_bytes": 36510057,
  "runtime_ready": false,
  "available_for_generation": false,
  "unavailable_reason": "尚未接入离线生成适配器；当前未发布到业务槽位",
  "created_at": "2026-12-28T10:00:00Z",
  "updated_at": "2026-12-28T10:00:00Z",
  "notes": "仅离线生成；冷用户/冷图书需回退 Popularity；不得宣称在线推理已就绪",
  "known_limitations": ["仅支持离线批量生成", "运行时为 Python 3.13/torch 2.16"],
  "versions": [
    {"version": "v1.0.0-stage5", "model_status": "validated", "created_at": "2026-12-28T10:00:00Z"}
  ]
}
```

- **字段类型/必填**：除 `unavailable_reason`、`updated_at`、`notes` 可为 null 外，其余均为 string/object/boolean/number；`versions` 为数组。若模型为 P2 数据产品，`checkpoint_path` 可为 null，`artifact_type='data_product'`，响应必须带 `caveats` 说明"静态离线结果，非动态画像"。
- **ID 空间**：模型命名空间；不涉及用户/图书 ID。
- **鉴权**：只读。
- **同步/异步**：同步只读。
- **错误码**：404 `MODEL_NOT_FOUND`；422 `VALIDATION_ERROR`；501 `NOT_IMPLEMENTED`。

---

## 4. 接口 3：`GET /api/models/{model_id}/metrics`

- **目的**：返回模型版本在固定评估协议下的指标与边界说明（指标来源只读引用，不重算、不改写历史评估）；供前端替代硬编码（B7）。
- **方法/URL**：`GET /api/models/{model_id}/metrics`
- **参数**：

| 参数 | 位置 | 类型 | 必填 | 默认 | 校验/说明 |
|---|---|---|---|---|---|
| `model_id` | path | string | 是 | — | 已登记 |
| `version` | query | string | 否 | 同接口 2 | 可指定 |
| `protocol` | query | string | 否 | 该版本登记的 `eval_protocol` | 目前每个版本仅一个协议；未来多协议时用于选择，未知 422 |

- **响应 200 示例（LightGCN，数字取自 `stage5_lightgcn/reports/metrics_summary.json`）**：

```json
{
  "model_id": "rec.lightgcn",
  "version": "v1.0.0-stage5",
  "eval_protocol": "stage5_100cand_test_seed4242",
  "split": "test",
  "dataset_version": "stage5_100cand_test_5200_users",
  "metrics": {
    "Recall@20": 0.5942,
    "NDCG@20": 0.4053,
    "MRR@20": 0.3497,
    "Recall@10": 0.5171,
    "NDCG@10": 0.3858
  },
  "baseline_comparison": {
    "Popularity": {"Recall@20": 0.6088, "NDCG@20": 0.3799, "MRR@20": 0.3122, "note": "同协议对比；Popularity 的 R@20 略高"},
    "BPR-MF": {"Recall@20": 0.4130},
    "ItemKNN": {"Recall@20": 0.2953}
  },
  "caveats": [
    "指标来自阶段五固定 100 候选测试协议，不可与阶段四留一协议或 P3 各子集直接横比",
    "LightGCN R@20(0.5942) 未超过 Popularity(0.6088)，但 NDCG@20/MRR@20 更高",
    "仅离线评估，无在线推理延迟/吞吐数据"
  ],
  "source_path": "项目代码/model_datasets/stage5_lightgcn/reports/metrics_summary.json",
  "generated_at": "2026-12-28T10:00:00Z",
  "available": true
}
```

- **其他模型注意**：
  - `rating.bias` 返回时必须带 `caveats: ["Bias Model Test MAE 1.2703 优于 NCF 1.3040；Bias 参数数组未保存，仅历史评估指标可用"]`；
  - `book_quality.ridge_e2_tfidf` 必须返回 `available:false`、`unavailable_reason: "主产物权重未保存"`，指标仍可读但必须标注"仅报告记录，非可复现模型"；
  - 阶段六 MCCLK E5 必须带 `eval_protocol` 与"低于 LightGCN/Popularity R@20"边界，不得让前端单独展示成最佳。
- **字段类型/必填**：`metrics` 为 object（键为指标名，值为 number 或嵌套 object）；`baseline_comparison`、`caveats` 可选但建议必返；`available` boolean。
- **ID 空间**：模型命名空间。
- **鉴权**：只读。
- **同步/异步**：同步只读。
- **错误码**：404 `MODEL_NOT_FOUND`、404 `METRICS_NOT_FOUND`（模型已登记但指标文件缺失）；422 `VALIDATION_ERROR`；501 `NOT_IMPLEMENTED`。

---

## 5. 接口 4：`GET /api/recommendations/{user_id}`

- **目的**：读取某用户已生成的推荐结果（默认最新已完成批次），含模型/批次/来源/回退标记与理由；**只读 MySQL，不触发生成、不加载模型**。
- **方法/URL**：`GET /api/recommendations/{user_id}`
- **参数**：

| 参数 | 位置 | 类型 | 必填 | 默认 | 校验/说明 |
|---|---|---|---|---|---|
| `user_id` | path | string | 是 | — | 按 `user_id_type` 解释；不允许 `user_index`/`embedding_index` |
| `user_id_type` | query | string | **是** | — | `platform_user_id` / `bx_user_id`；缺失 422 |
| `limit` | query | int | 否 | 10 | 1–50；超过 50 按 50 截断或 422（本契约：>50 返回 422） |
| `model_id` | query | string | 否 | 未指定 | 仅返回该来源模型的批次；与 `batch_id` 互斥，同时给 422 |
| `batch_id` | query | string | 否 | 未指定 | 指定批次；必须属于该用户/覆盖该用户且 `completed`，不存在 404 `BATCH_NOT_FOUND`，未完成/失败 409 `BATCH_NOT_COMPLETED` |
| `include_reasons` | query | bool | 否 | true | false 时 `reasons=[]` |

- **请求示例**：`GET /api/recommendations/100002?user_id_type=bx_user_id&limit=10`
- **响应 200 示例（有新批次）**：

```json
{
  "user_id": "100002",
  "user_id_type": "bx_user_id",
  "batch_id": "5f0c9a2e-6d1b-4a3e-9b2c-7a8d0e1f2a3b",
  "model_id": "rec.lightgcn",
  "model_version": "v1.0.0-stage5",
  "candidate_source": "lightgcn",
  "recommendation_type": "offline_batch",
  "recommendation_status": "completed",
  "generated_at": "2026-12-28T09:30:00Z",
  "source_data_version": "stage5.train_positive@eb9f8c1f; user_id_map@...; book_id_map@...",
  "fallback": false,
  "fallback_reason": null,
  "items": [
    {
      "rank_no": 1,
      "book_id": "99",
      "book_id_type": "bx_book_id",
      "isbn13": "978...",
      "title": "Book Title",
      "score": 0.83,
      "score_type": "lightgcn_score",
      "source_model_id": "rec.lightgcn",
      "source_model_version": "v1.0.0-stage5",
      "candidate_source": "lightgcn",
      "is_fallback": false,
      "fallback_reason": null,
      "reasons": [
        {
          "reason_code": "COLLABORATIVE_NEIGHBOR",
          "reason_text": "基于与你历史交互相近的读者行为生成的离线推荐（阶段五 LightGCN）",
          "reason_source": "template",
          "evidence": {"lightgcn_score": 0.83, "graph_local_user": 12, "graph_local_book": 345}
        }
      ]
    }
  ]
}
```

- **无新批次但旧 `t_recommendation` 有 popularity 结果时（仅 `bx_user_id`）**：返回 200，`batch_id=null`、`model_id="rec.popularity"`、`model_version="legacy"`、`candidate_source="popularity"`、`recommendation_type="legacy_popularity"`、`fallback=true`、`fallback_reason="LEGACY_POPULARITY_FALLBACK"`、相应 `items`（`score_type="popularity_count"`、理由 `LEGACY_FALLBACK`），并在 `caveats` 注明"来自旧表 t_recommendation，无批次/版本"。
- **无任何结果**：404 `NO_RECOMMENDATION`（用户存在但无可返回结果）；用户不存在于对应用户表/映射：404 `USER_NOT_FOUND`。`platform_user_id` 在平台用户表未建立前均 404/501，不得复用 BX 用户。
- **字段类型/必填**：`batch_id`、`fallback_reason`、`isbn13`、`title` 可 null；`score` number|null；`reasons` 数组；`items` 可为空数组（但建议无结果时 404）。
- **ID 空间**：严格按 `user_id_type`；`items[].book_id_type` 固定回 `bx_book_id`（如需 `isbn13` 展示放 `isbn13` 字段）；不返回 `embedding_index`/`model_book_index` 作为 book_id（可放 evidence 内作审计）。
- **鉴权**：只读；目标匿名（正式环境可要求登录，仅允许查询本人；P4 暂未实现用户会话）。
- **同步/异步**：同步只读。
- **错误码**：404 `USER_NOT_FOUND`、404 `NO_RECOMMENDATION`、404 `BATCH_NOT_FOUND`；409 `MODEL_NOT_AVAILABLE`（指定批次所属模型已下架/不可用，默认查询则忽略该批次）；422 `VALIDATION_ERROR`；501 `NOT_IMPLEMENTED`。

---

## 6. 接口 5：`POST /api/recommendations/generate`

- **目的**：异步触发一次离线推荐生成任务（单用户/全量/冷启动用户）；**只创建批次并返回 202，不在请求内跑模型、不伪装同步**。实际生成由 P4-3 离线 worker 完成。
- **方法/URL**：`POST /api/recommendations/generate`
- **鉴权**：`Authorization: Bearer <admin_or_service_token>`；无/错 401，角色不足 403。
- **请求体**：

```json
{
  "request_id": "req-20261228-0001",
  "target": {
    "scope": "single_user",
    "user_id": "100002",
    "user_id_type": "bx_user_id"
  },
  "model_id": "rec.popularity",
  "model_version": "v1.0.0-legacy",
  "candidate_source": "popularity",
  "recommendation_type": "offline_batch",
  "top_k": 10,
  "options": {
    "exclude_rated": true,
    "allow_fallback": true
  }
}
```

| 字段 | 类型 | 必填 | 校验 |
|---|---|---|---|
| `request_id` | string | 否（建议必传） | 长度 8–64；全局唯一幂等键；不传由服务端生成（此时不保证重试幂等） |
| `target.scope` | string | 是 | `single_user` / `user_list` / `all_users` / `cold_start_only` |
| `target.user_id` | string | 视 scope | `single_user` 必填；`all_users` 必须缺省/null；`user_list` 用 `user_ids` |
| `target.user_id_type` | string | 是 | `platform_user_id` / `bx_user_id` |
| `target.user_ids` | array<string> | 视 scope | 仅 `user_list` 必填；1–1000 个；不得与 `user_id` 同时给 |
| `model_id` | string | 是 | 已登记且 `model_status IN ('validated','deployed')`、产物完整；否则 409 `MODEL_NOT_AVAILABLE` |
| `model_version` | string | 否 | 缺省取该模型最新 deployed/validated；指定则必须存在 |
| `candidate_source` | string | 否 | 默认取模型登记的来源；必须与模型/策略匹配，非法 422 |
| `recommendation_type` | string | 否 | 默认 `offline_batch`；本接口不接受 `realtime_triggered`（422） |
| `top_k` | int | 否 | 默认 10；1–50 |
| `options.exclude_rated` | bool | 否 | 默认 true（排除用户训练/历史评分过的书） |
| `options.allow_fallback` | bool | 否 | 默认 true；false 时用户不可用直接跳过/失败，不生成回退结果 |
| 未知字段 | — | — | 建议拒绝（422），防止拼写错误静默忽略 |

- **响应 202 示例（新建）**：

```json
{
  "batch_id": "5f0c9a2e-6d1b-4a3e-9b2c-7a8d0e1f2a3b",
  "request_id": "req-20261228-0001",
  "status": "pending",
  "recommendation_status": "pending",
  "target_scope": "single_user",
  "model_id": "rec.popularity",
  "model_version": "v1.0.0-legacy",
  "created_at": "2026-12-28T10:00:00Z",
  "status_url": "/api/recommendation-batches/5f0c9a2e-6d1b-4a3e-9b2c-7a8d0e1f2a3b",
  "idempotent_replay": false,
  "message": "batch accepted; generation is asynchronous"
}
```

- **重复请求**：相同 `request_id` 已存在 → 200 OK（不是 202），返回同一 `batch_id` + 当前状态 + `idempotent_replay=true`；不新建批次、不重复执行。
- **并发冲突**：同一 `(user_id_type, user_id, model_id, candidate_source)` 已有 `pending/running` 批次且 `request_id` 不同 → 409 `BATCH_IN_PROGRESS`，`details` 返回已有 `batch_id`。
- **同步/异步**：**异步**。202 表示"已接受待生成"，不表示结果已生成；客户端用 `GET /api/recommendation-batches/{batch_id}` 轮询。不得在请求线程中执行模型/生成逻辑。
- **错误码**：401/403；409 `MODEL_NOT_AVAILABLE`、`MODEL_ARTIFACT_INCOMPLETE`、`BATCH_IN_PROGRESS`；404 `USER_NOT_FOUND`（单用户校验时，若平台用户表未建则 404/503）；422 `VALIDATION_ERROR`、`ID_NOT_IN_MAPPING`（如指定用户不在所选模型映射内且 `allow_fallback=false`）；501 `NOT_IMPLEMENTED`（当前未实现，worker 未就绪时也可 503 `DEPENDENCY_UNAVAILABLE`）。
- **说明**：P4-0 阶段此接口不存在；P4-4 实现路由 + 建批次记录，P4-3 提供 worker 消费 pending 批次。若 worker 尚未上线，接口应返回 503 或明确不创建"永远 pending"的批次（由 P4-4 实现时确定并验收）。

---

## 7. 接口 6：`GET /api/recommendation-batches/{batch_id}`

- **目的**：查询批次状态、元数据与（可选）明细预览，作为异步生成轮询与审计入口。
- **方法/URL**：`GET /api/recommendation-batches/{batch_id}`
- **参数**：

| 参数 | 位置 | 类型 | 必填 | 默认 | 校验/说明 |
|---|---|---|---|---|---|
| `batch_id` | path | string | 是 | — | 不存在 404 |
| `include_items` | query | bool | 否 | true | false 时 `items=[]` |
| `item_limit` | query | int | 否 | 20 | 1–100 |
| `item_offset` | query | int | 否 | 0 | ≥0 |
| `user_id` | query | string | 否 | — | 仅 `all_users/user_list` 批次过滤某用户明细；需同时给 `user_id_type` |
| `user_id_type` | query | string | 条件 | — | 与 `user_id` 同时出现；必须等于批次 `user_id_type`，否则 422 |

- **响应 200 示例**：

```json
{
  "batch_id": "5f0c9a2e-6d1b-4a3e-9b2c-7a8d0e1f2a3b",
  "request_id": "req-20261228-0001",
  "status": "completed",
  "recommendation_status": "completed",
  "target_scope": "all_users",
  "user_id": null,
  "user_id_type": "bx_user_id",
  "model_id": "rec.popularity",
  "model_version": "v1.0.0-legacy",
  "candidate_source": "popularity",
  "recommendation_type": "offline_batch",
  "generated_at": "2026-12-28T09:30:00Z",
  "created_at": "2026-12-28T09:29:50Z",
  "completed_at": "2026-12-28T09:30:00Z",
  "recommendation_reason": "offline_scheduled:popularity_top10",
  "source_data_version": "stage1.bx_clean@...; umap@...; bmap@...",
  "item_count": 68160,
  "user_count": 6816,
  "top_k": 10,
  "error_code": null,
  "error_message": null,
  "expires_at": null,
  "items": [
    {
      "user_id": "100002",
      "rank_no": 1,
      "book_id": "99",
      "book_id_type": "bx_book_id",
      "score": 1234.0,
      "score_type": "popularity_count",
      "source_model_id": "rec.popularity",
      "source_model_version": "v1.0.0-legacy",
      "candidate_source": "popularity",
      "is_fallback": false,
      "fallback_reason": null,
      "reasons": [
        {
          "reason_code": "POPULAR_INTEREST",
          "reason_text": "该图书在 Book-Crossing 清洗评分数据中评分人数较多",
          "reason_source": "score_rule",
          "evidence": {"popularity_score": 1234.0, "rating_count": 50}
        }
      ]
    }
  ],
  "item_limit": 20,
  "item_offset": 0
}
```

- **状态说明**：`pending/running` 时 `items` 为空（或仅已写入部分不建议返回），`error_code` 为 null；`failed` 时返回 `error_code/error_message`，`items=[]`；`superseded/expired/withdrawn` 仍可查询元数据与明细（审计），但 `GET /api/recommendations/{user_id}` 默认不选。
- **字段类型/必填**：`user_id`、`generated_at`、`completed_at`、`error_code`、`error_message`、`expires_at` 可 null；`item_count/user_count/top_k` int；`items` 数组。
- **ID 空间**：批次内 `user_id_type` 统一；过滤参数必须匹配；`book_id_type` 回 `bx_book_id`。
- **鉴权**：只读（正式环境可加登录/网关）。
- **同步/异步**：同步只读。
- **错误码**：404 `BATCH_NOT_FOUND`；422 `VALIDATION_ERROR`；501 `NOT_IMPLEMENTED`。

---

## 8. 接口 7：`POST /api/predictions/rating`

- **目的**：预测某用户对某图书的个性化评分（1–10 量表）；**必须同时明确用户与图书**（禁止只给图书或只给用户）。
- **当前状态**：未实现。且阶段四最佳模型 Bias 的偏置数组未保存、NCF 劣于 Bias 且 API 容器无 torch/numpy；在 P4-1 补齐/选定模型与推理条件前，该接口只能返回 503 `MODEL_UNAVAILABLE` / `MODEL_ARTIFACT_INCOMPLETE` 或 501，**不得返回假分数**。
- **方法/URL**：`POST /api/predictions/rating`
- **鉴权**：建议 `Authorization: Bearer <service_token>`（P4-4 可先内网开放，但契约要求最终加鉴权）。
- **请求体**：

```json
{
  "user_id": "100002",
  "user_id_type": "bx_user_id",
  "book_id": "99",
  "book_id_type": "bx_book_id",
  "model_id": "rating.ncf_neumf",
  "model_version": "v1.0.0-stage4"
}
```

| 字段 | 类型 | 必填 | 校验 |
|---|---|---|---|
| `user_id` | string | **是** | 非空；按 `user_id_type` 解释；缺失 → 422 |
| `user_id_type` | string | **是** | `platform_user_id` / `bx_user_id`；平台用户目前无评分模型映射，返回 404/409 |
| `book_id` | string | **是** | 非空；按 `book_id_type` 解释；缺失 → 422 |
| `book_id_type` | string | **是** | `bx_book_id` / `isbn13` / `isbn10` |
| `model_id` | string | 否 | 缺省取已部署评分模型（当前无）；指定须为评分类已登记模型 |
| `model_version` | string | 否 | 缺省解析规则同接口 2 |

- **响应 200 示例（目标契约；仅在模型可服务时返回）**：

```json
{
  "user_id": "100002",
  "user_id_type": "bx_user_id",
  "book_id": "99",
  "book_id_type": "bx_book_id",
  "model_id": "rating.ncf_neumf",
  "model_version": "v1.0.0-stage4",
  "prediction": {
    "rating": 7.82,
    "scale": {"min": 1, "max": 10}
  },
  "is_fallback": false,
  "fallback_reason": null,
  "eval_protocol": "stage4_leave_one_out_test",
  "caveats": [
    "阶段四 Bias Model 测试 MAE 1.2703 优于 NCF 1.3040；本结果来自 NCF，不宣称最佳评分模型",
    "预测为个性化评分，不是图书大众口碑均值"
  ]
}
```

- **错误码**：401/403；404 `USER_NOT_FOUND`/`BOOK_NOT_FOUND`/`MODEL_NOT_FOUND`；409 `ID_NOT_IN_MAPPING`（未知用户/图书，无可用回退时；**不得用均值冒充个性化结果**，除非响应明确 `is_fallback=true` 与 `fallback_reason` 且契约允许全局均值回退——本契约默认不允许静默回退，需显式参数/响应标记）；409 `MODEL_ARTIFACT_INCOMPLETE`（如 `rating.bias` 参数缺失）；422 `VALIDATION_ERROR`（缺 user_id/book_id、未知字段、非法 ID 类型）；503 `MODEL_UNAVAILABLE`/`DEPENDENCY_UNAVAILABLE`；501 `NOT_IMPLEMENTED`（当前）。
- **同步/异步**：目标为**同步**（单条预测应快速返回）；若 P4-4 评估不能在 API 容器内加载模型，则必须返回 503/501 并改用离线预计算表/独立推理服务方案重新评审，**不得改成 202 伪装异步**。
- **ID 空间**：`user_id_type`、`book_id_type` 必填；模型内部索引不得作为输入。
- **数值范围**：`prediction.rating` 输出在 [1, 10]（阶段四训练标签评分 1–10）；不得裁剪到 1–10 之外不声明。

---

## 9. 接口 8：`POST /api/predictions/book-quality`

- **目的**：预测图书的大众口碑（书级评分均值，1–10），**与具体用户无关**；不得要求或接受 `user_id`，以免把书级均值误称为个性化评分。
- **当前状态**：未实现。阶段二/三模型存在预处理缺失（scaler 未保存）与最佳 E2 Ridge 权重未保存问题；在产物补齐或人工批准选定可用模型前，只能返回 503/409/501，**不得用测试集 CSV 冒充模型**。
- **方法/URL**：`POST /api/predictions/book-quality`
- **鉴权**：建议 `Authorization: Bearer <service_token>`。
- **请求体**：

```json
{
  "book_id": "99",
  "book_id_type": "bx_book_id",
  "model_id": "book_quality.ridge_b",
  "model_version": "v1.0.0-stage2"
}
```

| 字段 | 类型 | 必填 | 校验 |
|---|---|---|---|
| `book_id` | string | **是** | 非空；按 `book_id_type` 解释 |
| `book_id_type` | string | **是** | `bx_book_id` / `isbn13` / `isbn10` |
| `model_id` | string | 否 | 缺省取已部署口碑模型（当前无）；指定须为口碑类已登记模型 |
| `model_version` | string | 否 | 同上 |
| `user_id` / `user_id_type` | — | **禁止** | 若出现 → 422 `VALIDATION_ERROR`，`details: [{"field":"user_id","reason":"book-quality prediction must not include user_id"}]`（**口碑预测不能要 user_id**） |

- **响应 200 示例（目标契约）**：

```json
{
  "book_id": "99",
  "book_id_type": "bx_book_id",
  "isbn13": "978...",
  "model_id": "book_quality.ridge_b",
  "model_version": "v1.0.0-stage2",
  "prediction": {
    "rating_mean": 7.42,
    "scale": {"min": 1, "max": 10}
  },
  "is_fallback": false,
  "fallback_reason": null,
  "eval_protocol": "stage1_book_split_test_rating_count>=8",
  "caveats": [
    "书级口碑预测（评分均值），非个性化评分",
    "阶段三最佳 E2 Ridge 权重未保存，不作为可服务模型；阶段二/三模型存在预处理缺失",
    "新书无历史评分时仍可基于内容/元数据预测，但不得保证精度"
  ]
}
```

- **错误码**：401/403；404 `BOOK_NOT_FOUND`/`MODEL_NOT_FOUND`；409 `MODEL_ARTIFACT_INCOMPLETE`（scaler/权重缺失）；422 `VALIDATION_ERROR`（含 `user_id`）；503 `MODEL_UNAVAILABLE`/`DEPENDENCY_UNAVAILABLE`；501 `NOT_IMPLEMENTED`（当前）。
- **同步/异步**：同步（轻量表格模型；当前无可用模型故 501/503）。
- **ID 空间**：仅图书 ID + `book_id_type`；无用户 ID；不返回 `bx_user_id`/`user_index` 等任何用户字段。
- **输出口径**：`rating_mean` 为 1–10 连续值（与阶段二/三目标口径一致），不得四舍五入成整数评分；与阶段四"个性化评分"语义不同，响应/文档必须区分。

---

## 10. 接口 9：`POST /api/events`

- **目的**：接收用户行为事件并持久化（幂等、只追加），为未来兴趣状态更新/准实时触发提供数据基础；**当前仅设计，P4-5 才实现**。事件返回 202 表示"已接收"，**不代表推荐已更新**。
- **方法/URL**：`POST /api/events`
- **鉴权**：`Authorization: Bearer <service_token>`；`source=historical_replay/import` 仅 admin 导入任务允许，web 接口不允许。
- **请求体**：

```json
{
  "event_id": "evt-6f2d5b7e-8c4a-4d3b-9e1f-2a3b4c5d6e7f",
  "user_id": "u_000123",
  "user_id_type": "platform_user_id",
  "session_id": "s-20261228-001",
  "event_type": "book_click",
  "book_id": "99",
  "book_id_type": "bx_book_id",
  "event_time": "2026-12-28T09:59:58Z",
  "source": "web",
  "payload": {
    "position": 2,
    "page": "recommend",
    "client_version": "p4-web-1.0"
  }
}
```

| 字段 | 类型 | 必填 | 校验 |
|---|---|---|---|
| `event_id` | string | **是** | 长度 8–64；客户端生成全局唯一；重复提交幂等；缺失 422 |
| `user_id` | string | **是** | 非空；按 `user_id_type` 解释 |
| `user_id_type` | string | **是** | `platform_user_id` / `bx_user_id`；`source=web` 时**必须** `platform_user_id`（平台用户体系未落地前 web 事件不可用，禁止用 BX 用户冒充在线平台用户） |
| `session_id` | string | 否 | 长度 ≤64 |
| `event_type` | string | **是** | 受控词表：`book_view` / `book_click` / `favorite_add` / `favorite_remove` / `book_rating` / `search` / `recommendation_impression` / `recommendation_click`；非法 422 |
| `book_id` | string | 条件必填 | 图书类事件（`book_view/book_click/favorite_*/book_rating/recommendation_click`）必填；`search` 可空 |
| `book_id_type` | string | 条件必填 | `bx_book_id` / `isbn13` / `isbn10`；有 `book_id` 时必填 |
| `event_time` | string | **是** | ISO 8601 UTC；不得晚于服务端 `received_at` 超过 5 分钟（422 `EVENT_TIME_OUT_OF_RANGE`）；默认不得早于 90 天（可配置，待确认） |
| `source` | string | 否 | 默认 `web`；`web` / `api` / `historical_replay` / `import`；web 仅允许 `web`；`historical_replay` 仅 admin 导入 |
| `payload` | object | 否 | JSON ≤ 4 KB；`book_rating` 必须含 `rating` 整数 1–10；`recommendation_click` 建议含 `batch_id`/`rank_no`；不含敏感信息 |
| `received_at` | — | **禁止** | 服务端生成并写入；客户端若传 → 422 `VALIDATION_ERROR`（`received_at is server-assigned`） |
| `processed_status` | — | **禁止** | 服务端生成，客户端若传 422 |

- **响应 202 示例（首次接收）**：

```json
{
  "event_id": "evt-6f2d5b7e-8c4a-4d3b-9e1f-2a3b4c5d6e7f",
  "accepted": true,
  "duplicate": false,
  "received_at": "2026-12-28T10:00:00.123Z",
  "processing_status": "pending",
  "message": "event accepted; recommendation update is asynchronous and not guaranteed at request time"
}
```

- **重复事件**：同 `event_id` 已存在 → 返回 200 或 202 均可（本契约定 **202**），响应 `accepted=true, duplicate=true`，`received_at` 为**首次**接收时间，不覆盖原 `event_time`/`payload`。
- **字段类型/必填**：`session_id/payload` 可 null；`book_id/book_id_type` 条件必填；字符串/时间按上表。
- **ID 空间**：事件必须明确 `user_id_type`；`event_time` 与 `received_at` 分离（前者客户端事件时间，后者服务端接收时间，二者都入库）；`source=historical_replay` 的事件绝不能当实时行为用于更新在线兴趣状态。
- **鉴权**：Bearer service token（见 §1.3）。
- **同步/异步**：**异步接收**（202），只保证事件落库与 outbox 同事务（设计）；不返回推荐，不承诺即时更新兴趣状态；若未来消费链路启用，`GET /api/users/{user_id}/interest` 可能延迟反映（准实时，分钟级）。
- **错误码**：401/403；409 `CONFLICT`（同 event_id 内容不一致时，可返回 409 `EVENT_ID_CONFLICT`；内容一致按幂等处理）；422 `VALIDATION_ERROR`、`EVENT_TIME_OUT_OF_RANGE`；404 `USER_NOT_FOUND`（平台用户表已上线后校验）/`BOOK_NOT_FOUND`（若校验 book_id 存在）；503 `DEPENDENCY_UNAVAILABLE`；501 `NOT_IMPLEMENTED`（当前）。
- **说明**：当前 `user_id_type=platform_user_id` 无用户主数据，P4-5 前该接口不可实际接收 web 事件；P4-5 必须先落 `t_platform_user`（或明确事件允许未注册匿名 ID？**不允许**，需先建用户）。

---

## 11. 接口 10：`GET /api/users/{user_id}/interest`

- **目的**：查询用户兴趣状态快照（语义画像是否可用、来源、状态版本、可验证兴趣证据）；明确区分 P2 静态离线画像与未来在线行为更新，**不返回伪造的实时兴趣**。
- **方法/URL**：`GET /api/users/{user_id}/interest`
- **参数**：

| 参数 | 位置 | 类型 | 必填 | 默认 | 校验/说明 |
|---|---|---|---|---|---|
| `user_id` | path | string | 是 | — | 按 `user_id_type` 解释 |
| `user_id_type` | query | string | **是** | — | `platform_user_id` / `bx_user_id`；缺失 422 |
| `include_top_books` | query | bool | 否 | true | false 时 `top_interest.items=[]` |

- **响应 200 示例（BX 用户，有 P2 静态画像）**：

```json
{
  "user_id": "100002",
  "user_id_type": "bx_user_id",
  "interest_source": "p2_offline_static",
  "profile_status": "has_semantic_profile",
  "semantic_profile_index": 0,
  "profile_available": true,
  "state_version": 1,
  "is_dirty": false,
  "last_event_time": null,
  "last_recalculated_at": null,
  "updated_at": "2026-12-28T10:00:00Z",
  "top_interest": {
    "source": "p2_offline_static",
    "items": [
      {
        "bx_book_id": 99,
        "embedding_index": 0,
        "cosine_similarity": 0.71
      }
    ]
  },
  "caveats": [
    "语义画像来自 P2 离线静态结果（MiniLM 向量 + 阶段五训练正样本聚合），不是动态在线画像",
    "在线行为接收与兴趣状态更新链路尚未实现"
  ]
}
```

- **无画像用户**（`no_semantic_profile` / `no_train_positive`）：200，`profile_available=false`、`semantic_profile_index=null`、`interest_source="p2_offline_static"` 或 `"none"`（依导入规则）、`top_interest.items=[]`，`profile_status` 如实返回，不报错也不编造。
- **平台新用户**（`platform_user_id`，未建平台用户表前不存在；建表后无画像）：200，`interest_source="none"`、`profile_status="cold_start"`、`profile_available=false`，`caveats` 注明冷启动；若 `user_id` 不存在 → 404 `USER_NOT_FOUND`。
- **字段类型/必填**：`semantic_profile_index` int|null；`state_version` int；`is_dirty` bool；`top_interest` object（`items` array）；`updated_at` string；其余 string|null/bool。
- **ID 空间**：按 `user_id_type`；`semantic_profile_index` 仅作辅助字段返回，不能作为 `user_id` 使用；`bx_book_id` 为图书 canonical ID，`embedding_index` 仅作证据；不得把 `user_index` 暴露为 `user_id`。
- **鉴权**：只读；目标匿名或登录本人（P4 暂未实现会话）。
- **同步/异步**：同步只读。
- **错误码**：404 `USER_NOT_FOUND`；422 `VALIDATION_ERROR`；503 `DEPENDENCY_UNAVAILABLE`（表未建/未导入）；501 `NOT_IMPLEMENTED`（当前）。

---

## 12. 现有路由兼容与新路由冲突检查

- 现有 14 条路由全部为 `GET`：`/api/summary`、`/api/ratings/distribution`、`/api/etl/metrics`、`/api/books`、`/api/books/{isbn}`、`/api/popular`、`/api/users`、`/api/users/{user_id}`、`/api/recommend/{user_id}`、`/api/recommend/popular`、`/api/predict/baseline`、`/api/stream/replay`、`/api/model/metrics`、`/api/meta/system`。
- 新路由与现有路由无路径冲突（`/api/recommendations/*` 与 `/api/recommend/*` 不同；`/api/models*` 与 `/api/model/metrics` 不同；`/api/predictions/*` 与 `/api/predict/baseline` 不同；`/api/users/{user_id}/interest` 与 `/api/users/{user_id}` 子路径不冲突）。
- 现有 `/api/recommend/popular` 被 `/api/recommend/{user_id}` 遮蔽（B1）是旧路由自身问题，P4-4 新增 `/api/recommendation-batches/{batch_id}` 不受其影响；旧路由修复在后续阶段单独人工批准，不混入 P4-0。
- 现有前端调用 `/api/recommend/{id}`、`/api/predict/baseline`、`/api/model/metrics` 等在 P4-4 期间继续可用；新前端（P4-6）切换后，旧接口保留不删，直至人工确认下线。

---

## 13. 待人工确认

1. 写接口鉴权方案：P4-4/P4-5 是否采用静态 dev token，正式 token 管理方式（环境变量/表/网关）待定；
2. `POST /api/events` 是否在 P4-5 实施，还是只交付表与契约；若实施，需先确认 `t_platform_user` 与登录方案；
3. `rating` 预测接口在模型不可用时是否允许"全局均值回退"（本契约默认不允许静默回退，需响应显式标记）；若不接受，Bias/NCF 在 P4 内可能无法提供服务，需人工决定是否重训；
4. `book-quality` 若阶段三 E2 权重缺失，是否接受只用已保存但需补齐 scaler 的模型；本阶段不重训；
5. 批次未完成时 `GET /api/recommendations?batch_id=` 的错误码用 404/409 的最终选择；`item_limit` 上限 100 是否满足前端；
6. 是否需要为 `POST /api/recommendations/generate` 增加 `GET /api/recommendations/generate/{job_id}` 轮询（当前用 batch 端点替代，未增加额外路由）。
