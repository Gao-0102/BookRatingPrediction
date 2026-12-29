# P4-0 · 最终系统的模型业务职责划分（p4_model_responsibility）

- 阶段：P4-0
- 依据：`p4_asset_inventory.md`、各阶段报告与结果 JSON（只读），未训练/未推理/未改代码。
- 核心原则：**实验完成 ≠ 可在线服务**；没有加载器、没有完整预处理产物、没有服务入口的模型一律标记为"尚未具备直接在线服务条件"。不得为了系统叙事把实验模型写成线上能力。

---

## 1. 模型总表（按阶段）

> 指标全部读取自对应报告/JSON，不凭模型名推断。不同任务/候选空间/协议不可横向比较（见 §2 说明）。

| model_name | stage | algorithm | task | input | output | checkpoint / 产物 | config / metrics | mapping | dependencies | device | status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `book_quality_ridge_b`（阶段二） | 阶段二 | Ridge（22 维，含目标编码） | 书级口碑（评分均值回归） | 图书元数据+简介长度/来源/语言+作者/出版社频次+TE | 书级评分均值（约 1–10） | `model_experiments/rating_prediction/ridge/model_schemeB.joblib`（730 B） | `ridge/config.json`、`metrics.json`；Test MAE 0.4826（**自包含 TE 修正前**） | `splits/*.csv` 的 `bx_book_id` | 需 Python/sklearn + 训练侧预处理；**预处理未完整保存** | CPU | 实验完成/部分产物；**不具备直接在线服务条件**；建议不作为主口径（见阶段三审计） |
| `book_quality_mlp_b`（阶段二） | 阶段二 | MLP 128→64 | 书级口碑 | 同上（方案 B 22 维） | 书级评分均值 | `.../mlp/model_schemeB.pt`（47,893 B） | Test MAE 0.4883（裁剪 0.4875） | 同上 | PyTorch + 未保存预处理 | CPU | 实验完成；不具备在线条件 |
| `book_quality_e1_ridge_strict` | 阶段三 | Ridge（严格 OOF 目标编码） | 书级口碑 | 结构化 22 维（OOF） | 书级评分均值 | `stage3_text/models/ridge_E1_strict.joblib`（730 B） | Test MAE 0.4828 / RMSE 0.6345 / R² 0.1885 | 同上 | sklearn + **`StandardScaler` 未保存** | CPU | 实验完成；不具备在线条件 |
| `book_quality_e1_mlp_strict` | 阶段三 | MLP 128→64 | 书级口碑 | 结构化 22 维（OOF） | 书级评分均值 | `stage3_text/models/mlp_E1_strict.pt`（47,893 B） | Test MAE 0.4794 / RMSE 0.6445 / R² 0.1627 | 同上 | PyTorch + 未保存预处理 | CPU | 实验完成；不具备在线条件 |
| `book_quality_e2_ridge_tfidf`（**阶段三最佳**） | 阶段三 | Ridge（结构化 22 维 + TF-IDF 20,000 维） | 书级口碑 | 结构化 + `cleaned_text` | 书级评分均值 | **模型文件未保存**；仅有 `tfidf_vectorizer.joblib` 与 `predictions/E2_ridge_tfidf.csv` | Test MAE **0.4755** / RMSE 0.6237 / R² 0.2159 | 同上 | sklearn；缺模型权重 + scaler | CPU | 实验完成但**模型权重缺失**；不可直接上线；需人工决定是否在 P4-1 前补导（不得在本阶段执行） |
| `book_quality_e2m_mlp_tfidf_svd` | 阶段三 | MLP（结构化 + TF-IDF-SVD128） | 书级口碑 | 结构化 + TF-IDF-SVD128 | 书级评分均值 | `stage3_text/models/mlp_E2m_tfidf_svd.pt`（113,429 B） | Test MAE 0.4833 / RMSE 0.6470 | 同上 | PyTorch；SVD 变换未保存 | CPU | 实验附加；不具备在线条件 |
| `stage4_bias_model` | 阶段四 | Bias（全局均值+用户偏置+图书偏置，λ=5） | 用户对图书的显式评分预测 | `(user_index, book_index)` | 预测评分 1–10 | **参数未保存**；`models/baseline_parameters.json` 仅 `global_mean=7.63093667726698`、`bias_lambda=5.0` | Test MAE **1.2703** / RMSE 1.6187 / R² 0.2310（四模型中最佳） | `user_id_map.json` / `book_id_map.json` | Python/pymysql；需重算用户/图书偏置（当前无落盘） | CPU | 实验完成、**无参数产物**；不具备在线条件 |
| `stage4_ncf_neumf` | 阶段四 | NeuMF（GMF+MLP） | 用户对图书的显式评分预测 | `(user_index, book_index)` | 预测评分（可裁剪 [1,10]） | `stage4_ncf/models/ncf_best.pt`（27,969,221 B；含 `state_dict/users/items/eval_protocol`） | Test MAE 1.3040 / RMSE 1.6601 / R² 0.1912（裁剪 1.3034） | 同上 | PyTorch + 需重建 index；无加载接口 | CPU | 实验完成；**未超越 Bias**；不具备在线条件 |
| `stage5_popularity` | 阶段五 | 规则：训练集正向交互热度（训练集 `train_positive.csv` 统计；排序按 `cnt` 降序、同分按 `book_index` 升序） | Top-K 推荐/兜底 | 训练集正向交互统计；用户已评分集合 | 图书列表+热度分 | 无模型文件（规则）；MySQL `t_recommendation` 现有 3,305×10 行 | 5,200 测试用户（warm 5,138）：R@20 **0.6088** / N@20 0.3799 / MRR@20 0.3122（测试采样协议） | `book_id_map` / `bx_ratings_clean` | SQL/Python | CPU | **已用于离线导出（旧口径）**；默认基线/冷启动兜底候选；P4-3 统一口径 |
| `stage5_lightgcn` | 阶段五 | LightGCN（emb64, L2, lr 1e-3, reg 1e-3） | Top-K 个性化推荐 | 训练图（47,020 用户 × 95,591 图书，213,559 正向边） | 用户/图书 embedding，Top-K | `stage5_lightgcn/checkpoints/lightgcn_final.pt`（36,510,057 B，裸 `state_dict`） | Test R@20 **0.5942** / N@20 **0.4053** / MRR@20 **0.3497**（warm 5,138；采样协议） | `train_positive.csv` 重建图局部索引 | PyTorch + scipy（构图）；无导出/加载器 | CPU（训练/评估 CPU）；可 CPU 推理 | 实验完成（已验收）；**主要 CF 候选**，未接入服务；P4-3 先做加载兼容性验证 |
| `stage5_bpr_mf` / `stage5_itemknn` | 阶段五 | BPR-MF / ItemKNN(K=80) | 对照基线 | 同上 | 推荐列表 | `bpr_mf_final.pt`(18,256,037) / `itemknn_similarity_top80.npz`(9,518,834) | Test R@20 0.4130 / 0.2953 | 同上 | PyTorch / numpy | CPU | 参考基线；不计划上线 |
| `stage6_mcclk_e1` | 阶段六 | MCCLK v2.1 项目适配版（BCE，对比+KG） | 多视图推荐（实验） | 交互图 + 作者 KG + top-10,000 kNN | 推荐分/表示 | `training_v2_1/runs/formal/E1_MCCLK_BCE/grid/lr0.001_reg0.001/best_checkpoint.pt`（49,562,992 B） | Test R@20 0.487349 / N@20 0.333341 / MRR@20 0.288394 | 阶段五图数据/映射；`final_test_v2_1/checkpoint_manifest.json` | PyTorch 2.11 + CUDA（CPU 理论可但未验证） | GPU | 实验完成；**不得设默认** |
| `stage6_mcclk_e2` | 阶段六 | MCCLK v2.1（BPR 变体） | 同上 | 同上 | 同上 | `.../E2_MCCLK_BPR/.../best_checkpoint.pt`（49,546,608 B） | Test R@20 0.520825 / N@20 0.324188 / MRR@20 0.267670 | 同上 | 同上 | GPU | 实验；不得设默认 |
| `stage6_mcclk_e4` | 阶段六 | MCCLK v2.1（去对比损失） | 同上 | 同上 | 同上 | `.../E4_MCCLK_BCE_no_contrast/.../best_checkpoint.pt`（49,565,168 B） | Test R@20 0.487738 / N@20 0.333740 / MRR@20 0.288787 | 同上 | 同上 | GPU | 实验；不得设默认 |
| `stage6_mcclk_e5`（四组最佳） | 阶段六 | MCCLK v2.1（去 KG 视图） | 同上 | 同上 | 同上 | `.../E5_MCCLK_BCE_no_KG/.../best_checkpoint.pt`（48,199,280 B） | Test R@20 **0.541650** / N@20 0.363113 / MRR@20 0.309912 | 同上 | 同上 | GPU | 实验；仍低于两条基线；不得设默认 |
| `semantic_encoder_minilm`（P1） | P1 | all-MiniLM-L6-v2（BertModel，mean pooling，L2 norm，384 维） | 图书文本语义编码（供画像/语义相似度使用） | `title + author + cleaned_text`（≤256 token） | 384 维 float32 单位向量 | `stage_semantic/model/all-MiniLM-L6-v2/`（10 文件 91,578,299 B；`model.safetensors` 90,868,376 B） | 28/28 一致性检查通过；编码 36,044 本、67.401 s（GPU allocated 峰值 0.159 GB） | `book_embedding_mapping.csv`（`embedding_index` ↔ `bx_book_id`） | Python 3.11.3 + torch 2.11+cu126 + transformers 5.8.0（**API 容器均无**） | GPU（P1 实际）；CPU 理论可但未验证 | 编码完成；**不是推荐模型**；仅离线管道可用 |
| `semantic_profile_p2`（P2 派生管线） | P2 | 均值后 L2 归一化 + 余弦 Top-20 | 静态用户语义画像与离线 Top-20 | P1 向量 + 训练集正向交互（≥8） | 35,306×384 用户向量；706,120 条 Top-20 | `user_semantic_embeddings.npy`（54,230,144 B）、`semantic_recommendations_top20.csv`（33,973,556 B） | 覆盖率：warm 75.0872%（35,306/47,020），全用户 51.7987%；62/62 校验通过 | `user_semantic_mapping.csv`（68,160 行，`semantic_profile_index` 0..35,305） | numpy/torch（P2 生成用 GPU 5.8 s） | GPU 生成 | **离线静态结果，非动态在线画像、非独立模型**；仅覆盖 35,306 名 BX 用户 |
| `e3_hybrid_strategy`（P3） | P3 | 语义优先 + Popularity 补齐/回退（**混合策略**） | 语义评估/候选排序策略 | P1/P2 向量 + 阶段五固定 100 候选 + 热度 | Top-20 排序 | 无 checkpoint；策略由 `stage_semantic/p3/scripts/p3_e3_fallback.py` 实现；输出 `p3/predictions/e3_strategy_top20_*.csv` | Test warm 5,138：R@20 **0.640911** / N@20 0.335219 / MRR@20 0.249065；六类分层见报告 | P2 映射 | Python/numpy/torch（离线） | GPU 评估（CPU 可复算） | **不是已训练好的独立模型**；E3b 未执行；不得称纯语义模型 |

### 1.1 方案级对照（任务/评估协议不同，禁止直接横比）

| 能力 | 候选 | 评估数据与协议 | 最好结果（如实） | 关键限制 |
|---|---|---|---|---|
| 书级口碑（非个性化） | 阶段二/三 Ridge、MLP | `splits/` 书级 70/15/15（`rating_count≥8`，7,317 本；test 1,099） | 阶段三 E2 Ridge Test MAE 0.4755；E1 MLP 0.4794 | 最佳 E2 模型权重未保存；阶段二原版 TE 自包含已修正；仅适用于有元数据/文本的书，不是用户评分预测 |
| 用户-图书评分预测 | 阶段四 Global/User/Item Mean、Bias、NCF | 用户内留一（用户 9,338 合格；Train 365,398 / Val 9,338 / Test 9,338）；评分回归 MAE/RMSE | **Bias Model Test MAE 1.2703**；NCF 1.3040 | Bias 参数未落盘；NCF 未胜 Bias；仅覆盖已知用户+已有图书（不等于冷启动） |
| Top-K 推荐（采样协议） | Popularity、ItemKNN、BPR-MF、LightGCN、MCCLK v2.1 | 阶段五固定候选（1 正+99 负，warm 5,138 test；ItemKNN/BPR 参考复用） | Popularity R@20 0.6088；LightGCN N@20 0.4053 / MRR@20 0.3497；MCCLK 最佳 E5 R@20 0.5417 | 采样协议（非全库排序）；冷用户/冷图书处理受限；MCCLK 四组均低于两条基线；不得宣称 LightGCN 全面优于 Popularity |
| 全目录语义实验 | P2 Top-20 / P3 E2 | 全语义目录 36,044 本，P2 排除训练集交互；P2 评估为阶段五固定候选（3,392 用户） | E2 test R@20 0.049233；Coverage@20 0.391993 | 候选宇宙与固定 100 不同，**不可与 E1/E3 或阶段五直接对比**；E2 不是推荐服务 |
| 固定 100 内的语义能力 | P3 E1-A / E1-B / E3 | 阶段五固定 100 候选（5,200/5,197；5,138 warm 主口径） | E1-A 主表 S4_m_ge_20 test R@20 0.930769（2,730 用户）；E3-warm R@20 0.640911；E1-A NDCG@20 0.483349 / MRR@20 0.357710 低于同子集基线 | E1-A 是候选内语义块子集，不是全库能力；S4 全集合 R@20 0.944281 是含机械命中；E1-B 四类/E3 六类须分层披露；E3b 未执行 |

> 阶段四与阶段五/六是不同任务：阶段四预测显式评分（MAE），阶段五/六做隐式正向交互 Top-K（Recall/NDCG/MRR），**不可用同一张表比较优劣**。阶段五与阶段六同协议，故可比较；阶段六四组均低于 LightGCN 与 Popularity。

---

## 2. 业务功能与模型职责

### 2.1 图书口碑预测（非个性化）

- **业务目标**：对评分缺失/极少的图书，用图书结构化信息与文本预测"这本书整体会被打几分"。
- **候选资产**：阶段二 Ridge/MLP、阶段三 E1/E2/E2m。
- **明确口径**：
  - 输入：图书元数据（`publish_year`、`page_count`、`language`、`subjects`、`description`、`description_source`、`author`、`publisher`、`title` 等；具体特征见 `stage3_text/reports/stage3_report.md` 与 `experiments_summary.json`：结构化 22 维 OOF + TF-IDF 20,000 维）；**不需要用户 ID**。
  - 输出：书级评分均值（约 1–10；训练标签为 `rating_mean`，阶段二/三训练样本为 `rating_count≥8` 的 7,317 本，按书 70/15/15）。
  - 可用于新图书？**有条件**：需要能构造同样特征（尤其作者/出版社目标编码需用训练集统计，未知类回退训练集全局均值；描述可为空按零向量但会损失文本信号；缺少页数/出版年等按训练中位数/规则填充）。若关键特征全部缺失，只能返回训练集全局均值/不可评估，不得伪装为有效预测。
  - 训练时特征缺失：阶段一/三已显式处理（中位数填充、空简介 157/7,317=2.1%、TF-IDF 空文本零向量）；不虚构补文本。
  - 冷启动处理：新书无评分时本模型可给出**非个性化**口碑估计；但当前**无在线推理服务**，且最佳 E2 Ridge 权重未保存，因此 P4 MVP 不应对外声称具备实时新书口碑预测；可在 P4-1 登记、经人工批准后离线批量打分写入只读表，API 查表展示（同样必须标注"非个性化、基于历史训练分布、仅覆盖特征可用图书"）。
- **禁止误称**：不能把书级评分均值预测称为"用户个性化评分预测"；也不能把阶段二修正前 MAE 0.4826 写成当前最佳。

### 2.2 用户个性化评分预测

| 维度 | 阶段四 Bias Model（主候选） | 阶段四 NCF Regression |
|---|---|---|
| 算法 | 全局均值 + 用户偏置 + 图书偏置（λ=5，正则交替最小二乘 10 轮） | NeuMF（GMF 16 + MLP 16，128→64→32） |
| 指标（Test） | **MAE 1.2703 / RMSE 1.6187 / R² 0.2310** | MAE 1.3040 / RMSE 1.6601 / R² 0.1912（裁剪 1.3034） |
| 用户 ID 映射 | `user_id_map.json`：`bx_user_id → user_index`；用户偏置按 `user_index` 存（当前未落盘） | checkpoint 内 `users` 列表（bx_user_id 排序）→ 模型行号；无独立映射校验 |
| 图书 ID 映射 | `book_id_map.json`：`bx_book_id → model_book_index`；图书偏置按 `model_book_index` 存（未落盘） | checkpoint 内 `items` 列表（bx_book_id 排序）→ 模型行号 |
| 未知用户 | 理论上回退全局均值 + 图书偏置（无用户偏置，需实现） | 无对应 embedding，不可预测（除非当作未知→全局均值，未实现） |
| 未知图书 | 回退全局均值 + 用户偏置 | 无对应 embedding，不可预测 |
| 输入/输出 | `(bx_user_id, bx_book_id)` → 评分 1–10（需裁剪） | 同上 |
| 是否支持实时推理 | 参数缺失，**当前不支持**；若导出参数，可纯 Python/SQL 轻量计算 | checkpoint 有，但 API 容器无 torch，**当前不支持**；需独立推理服务 |
| 依赖/加载 | sklearn 仅训练用；在线可零 ML 依赖；但当前无参数文件 | PyTorch、模型代码、users/items 列表；无加载器 |
| 工程结论 | **实验最优评分预测器**，但无持久化参数；P4 不默认上线；P4-1 决定是否经批准导出一致性参数（不得重训） | 实验完成，不优于 Bias；登记为 `experiment`，不设默认；不接入在线 |

- **最终职责判定**：当前系统**没有可直接在线服务的用户个性化评分预测模型**。P4-1 只登记；P4-4 的 `/api/predictions/rating` 为**契约预留 + 未就绪时返回明确错误（501/503）**，不得用规则/伪造分数冒充模型预测。若后续人工批准上线 Bias，须先通过"参数导出一致性验证（在既有 test 上复现 MAE 1.2703，容差按 P4-1 规范）"且只从既有训练数据计算，不接触 test 标签用于调参。
- 身份边界：平台用户（`platform_user_id`）无 BX 历史映射，**不得到**调用基于 BX `user_index` 的 Bias/NCF；平台用户的个性化评分预测当前不支持，不得按数值相等去查 `bx` 映射。

### 2.3 个性化图书推荐

| 维度 | LightGCN（阶段五） | MCCLK v2.1（阶段六） | P2 语义 Top-20（离线） | E3 混合策略（P3） | Popularity（阶段五规则） |
|---|---|---|---|---|---|
| 候选来源 | 训练图 95,591 图书（可再过滤库存/已评分） | 同阶段五图 + 作者 KG + top-10,000 kNN | P1 语义 36,044 本（排除训练集已交互） | 阶段五固定 100 候选（评估协议）；语义块 + 热度补齐 | 全量 `cnt>=25` 或导出 top300（口径待统一） |
| 输入 | 训练正向交互图、用户/图书索引 | 交互图+KG+kNN | 用户语义向量（由训练正样本语义图书均值） | P1/P2 向量+候选+热度 | 训练正样本热度、用户已评分 |
| 需要用户历史 | 是（warm 47,020） | 是 | 是（35,306 有语义画像） | 是（5,138 warm） | 否（全用户，排除已评分） |
| 新图书支持 | 图外 54,143 本无 embedding；不参与 | 同图外；kNN 仅覆盖 top-10,000 | 仅 36,044 有简介图书；无简介 116,199 阶段四图书无向量 | 仅候选内含语义向量者 | 是（若有足够评分/热度；新书无热度则无） |
| 新用户支持 | cold 21,140 无图内 embedding；回退 Popularity | 同左；冷用户模型分常数 0 不具意义 | 无可评估画像；无 Top-20 | cold 62 整列回退 Popularity | 是（匿名/冷启动兜底） |
| 推理耗时（参考） | 阶段六对 5,200 用户×100 候选评估 0.87 s CPU；全库/单用户未测 | 5,200 用户×100 候选 0.78–0.83 s（CUDA 表示前向 0.028–0.040 s） | 35,306 用户 Top-20 生成 5.806 s（GPU，离线批） | 离线评估 5,200 用户 | CPU 查表/SQL，毫秒–秒级（现有接口实测约 1.1 s 含 DB/连接开销） |
| 需要 GPU | 训练/评估 CPU 亦可（阶段五为 CPU）；全库大批量导出未测 | 推理实测 CUDA；CPU 未验证 | 生成用 GPU（numpy/torch）；静态文件读取无需 GPU | 可 CPU 复算 | 否 |
| 是否具备线上推理条件 | 否（无导出、无加载器；API 容器无 torch） | 否（实验，不计划默认） | 否（只是静态 CSV，无接口；不是动态画像） | 否（策略脚本，无服务） | 现有导出已落 `t_recommendation`，可查表；口径待统一 |
| 能否生成推荐理由 | 可（相似历史/热度/类别等需额外构造，当前无理由生成器） | 同左 | 可给"与兴趣语义相似"（余弦分现成） | 可区分语义/补齐/回退来源 | 可给"热门 N 人评分、均分 X"（现有导出已有 reason） |

- **推荐职责判定**：
  - **默认/兜底**：Popularity。当前 `t_recommendation` 仅 popularity，且 API 在无结果时兜底 popular；P4-3 统一口径后作为初始 current 批次与回退。
  - **主要 CF 候选**：LightGCN。其 NDCG@20/MRR@20 为图模型中最好，但 **Recall@20（0.5942）低于 Popularity（0.6088）**，只能表述为"在采样协议下排序质量更好、覆盖率略低"，不得称全面优于 Popularity。P4-3 先做只读加载兼容性验证，导出成功并自检后才允许 P4-4 激活。
  - **MCCLK**：仅实验登记（`experiment`），四组均低于 LightGCN 与 Popularity；绝不设默认。
  - **P2/P3 语义**：P2 Top-20 是**离线静态结果**（35,306 用户，基于历史训练集），不是在线动态用户画像；P3 E3 是**语义优先 + Popularity 补齐/回退的混合策略**，不是独立训练模型；E3 的 Recall@20 高于基线但 NDCG@20/MRR@20 低于基线；E1-A 仅在候选内语义子集上证明有效命中能力，不能外推全库。P4 不将 E3 设为默认推荐；如需保留语义候选，只能作为离线实验/可选策略批次，且明确标注混合与回退来源。
  - **推荐理由**：P4-3 生成批次时写入 `reason_code/reason_text`（来源：popularity/协同相似/语义相似/补齐/回退），不得缺失或伪造。

### 2.4 冷启动与回退

| 场景 | 定义/规模（实测） | 推荐处理 | 评分预测处理 | 禁止/说明 |
|---|---|---|---|---|
| 新注册平台用户 | 平台账号尚未实现（0 账号表/接口） | 匿名/新用户 Popularity 兜底；若未来有平台评分/兴趣标签，可规则重排（规划，未实现） | 不支持（无 BX 映射、无平台评分模型） | 不得假设新用户有 BX 历史；不得把平台 ID 查 BX 表 |
| 有平台行为但无 BX 评分用户 | 规划场景（事件链路未实现） | 平台行为兴趣状态 → 规则/语义候选（P4-6 之后） | 不支持 | 不得编造 platform↔bx 映射 |
| 有 BX 映射但训练交互不足用户 | 阶段五 cold 用户 21,140（全部 68,160 中）；P2 `no_train_positive` 21,140 | Popularity 回退（P3 cold 62 测试用户 R@20 0.693548 为回退结果，不是模型能力） | Bias 可对已知 user_index 预测（若有参数）；NCF 需有 embedding（无则不支持） | 冷用户指标不得混入 warm 主指标 |
| 新增图书（无 BX 评分） | OL 在线 2,443 本中大多数无 BX 评分；扩展集 5,040 未入库 | Popularity 无热度→不出现；语义候选仅在 P1 36,044 有简介书中；MCCLK 图外不支持 | 阶段二/三书级口碑模型可离线估计（需元数据/文本；当前无在线服务） | 不得把书级口碑分数当个性化推荐分；新书无向量时不得强行语义推荐 |
| 无语义向量的图书 | 阶段四 149,734 本中仅 33,535 有 P1 向量；无向量 116,199 本 | 语义管道排除；LightGCN/Popularity 可覆盖（在各自空间内） | 书级口碑与语义向量独立 | 不得用零向量冒充"语义相似"参与排序；E1/E2/E3 仅 36,044 范围 |
| 无用户语义画像 | 全部 68,160 中 32,854 无画像（warm 中 11,714 `no_semantic_profile` + cold 21,140） | E3 回退 Popularity（warm 无画像 214 人在测试集；cold 62）；P2 无 Top-20 | 不影响协同/评分模型 | 画像覆盖率 75.0872% warm / 51.7987% 全部，不得写成全覆盖 |
| 完全没有交互历史用户 | 匿名/新用户 | Popularity top-N（排除已评分；无评分则纯热榜） | 仅全局均值（若实现） | 现有 `_popular_fallback(None)` 即此逻辑；标注 `popularity_fallback` |

---

## 3. 最终职责矩阵（P4 批准前不变）

| 业务功能 | 首选（P4 目标） | 现状 | 允许对外表述 | 不允许表述 |
|---|---|---|---|---|
| 图书口碑预测 | 阶段三 E2 Ridge（若补齐产物）/ E1 MLP | 实验产物不完整，未接入 | "已完成离线实验，最佳 Test MAE 0.4755；尚未上线" | "已上线实时新书评分预测" / "用户个性化评分" |
| 用户评分预测 | 阶段四 Bias（实验最佳，但无参数文件） | 无在线服务 | "Bias 实验最佳 MAE 1.2703；NCF 1.3040；均未接入" | "NCF 是最佳评分模型" / "已有在线评分预测" |
| 个性化推荐 | LightGCN（候选）+ Popularity（默认/兜底） | 线上仅 popularity 静态结果 | "LightGCN 已完成离线评估（N@20 0.4053），待批次导出验证；当前服务为 popularity" | "LightGCN 已上线/全面优于 Popularity" |
| 多视图推荐 | MCCLK v2.1（仅实验） | 未接入 | "四组 MCCLK 均低于两条基线，作为实验保留" | "MCCLK 已用于线上推荐" |
| 语义推荐 | P1 编码器 + P2 离线画像/Top-20；P3 评估 | 离线资产；E3 为策略 | "P1/P2/P3 已评估；E3 是语义优先+热度补齐回退的混合策略；E1-A 主表 R@20 0.930769（子集）" | "纯语义模型上线" / "语义算法全面优于协同过滤" / "E2 可与 E1/E3 直接比较" |
| 冷启动/兜底 | Popularity | 已实现（口径待统一） | "Popularity 作为基线与冷启动/冷图书/无画像回退" | "所有用户都有个性化语义画像" |

---

## 4. 进入 P4-1 前需人工确认的模型策略（建议）

1. 初始默认服务模型继续为 **Popularity**；LightGCN 仅 `registered`，直到 P4-3 只读加载兼容性通过 + 批次自检通过 + 人工批准后才能激活。
2. **不接受**把 MCCLK 四组、NCF、阶段二/三口碑模型设为默认推荐；MCCLK/NCF 角色为 `experiment`。
3. 阶段三最佳 E2 Ridge 权重缺失、阶段四 Bias 参数缺失、阶段二/三预处理不完整：**P4-1 仅如实登记为 `not_ready`**，未经单独批准不得通过"重新拟合/重训"补产物（本阶段禁止重训；如未来批准补导出，应先证明与既有指标一致且不改历史产物）。
4. P2 Top-20 与 P3 E3 产物**不注册为"已训练模型"**；若登记，只能以 `entry_type=pipeline/strategy/artifact` 登记并明确 `is_pure_semantic=false` / `offline_static=true`。
5. 所有推荐/评分的对外文案必须保留"采样协议/离线实验/未上线"限定；不得将 E3 的 warm R@20 0.640911 写成超过基线的全面优势（N@20 0.335219、MRR@20 0.249065 低于基线）。
