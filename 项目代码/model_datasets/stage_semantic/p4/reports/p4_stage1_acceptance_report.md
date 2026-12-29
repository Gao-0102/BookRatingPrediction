# P4-1 · 阶段验收报告（p4_stage1_acceptance_report）

- 阶段：P4-1 模型资产登记与离线推理适配器验证
- 完成日期：2026-12-29（UTC+8）
- 执行环境：宿主机 Python 3.11.3 / torch 2.11.0+cu126（全程仅 CPU）
- 上游依据：P4-0 十份设计文档（结论"有条件通过"）+ P4-1 任务书
- 审计：审计前快照 `p4/results/p4_1_snapshot_before.json`；审计后快照与比对见 `p4/results/p4_1_snapshot_after.json`、`p4/results/p4_1_audit_compare.json`

---

## 一、逐项回答任务书 17 个验收问题

**1. 当前一共有多少个模型资产？**
19 条（`p4/registry/model_registry.json`）：推荐 5（Popularity/LightGCN/BPR-MF/ItemKNN/语义 Top-20 数据产品）+ MCCLK 4 + 语义编码器 1 + 书级口碑 6 + 评分预测 2（Bias/NCF）+ 策略 1（E3，非模型，单列）。

**2. 哪些模型真正拥有 checkpoint？**
`rec.lightgcn`（lightgcn_final.pt，36,510,057 B）、`rec.bpr_mf`（2 个 pt）、`rec.itemknn`（相似度 npz）、`rec.mcclk_e1/e2/e4/e5`（4 组 best_checkpoint.pt，SHA256 与 manifest 全部一致）、`rating.ncf_neumf`（ncf_best.pt）、`semantic.encoder_minilm`（model.safetensors）、`book_quality.*` 5 个权重文件（但缺预处理）。**无 checkpoint**：`rec.popularity`（基线）、`rec.semantic_p2_top20`（数据产品）、`rec.mcclk` 无、`book_quality.ridge_e2_tfidf`（**权重缺失**）、`rating.bias`（**偏置数组缺失**）、`strategy.e3_hybrid`（策略）。

**3. 哪些模型已完成正式评估？**
阶段五 4 模型（统一 100 候选 Test）、阶段六 MCCLK 4 组（v2.1 正式 Test）、阶段四 Bias/NCF（留一 Test）、阶段二/三口碑（书级 Test）、P3 语义 E1-A/E1-B/E2/E3（测试集主报告+验证集参考）。全部登记 `evaluated`，并登记各自 `eval_protocol` 禁止跨协议横比。

**4. 哪些模型可以进行离线推理？**
- **已验证（P4-1 冒烟通过，offline_ready）**：`rec.lightgcn`（只读适配器原型，CPU，8/8）、`rec.popularity`（训练交互热度生成能力）、`rec.semantic_p2_top20`（静态查询 30/30 全等；动态余弦 30/30 集合一致）；
- **产物可加载但无适配器**：MCCLK ×4、NCF、BPR-MF、ItemKNN；
- **不可推理**：`rating.bias`（偏置缺失）、`book_quality.*`（预处理/权重缺失）。

**5. 哪些模型可以进行在线推理？**
**0 个。** API 容器（Python 3.10.22、512 MiB）无 torch/numpy/pandas/transformers；`platform_user_id` 体系未建立；在线推理需独立 Worker 与平台用户体系的人工决策。

**6. 哪些模型仅有静态推荐结果？**
`rec.semantic_p2_top20`（35,306 用户 × Top-20 CSV，离线静态）与旧链路 `rec.popularity`（`t_recommendation` 33,050 行，仅 Popularity）。两者都是静态结果，不是在线服务。

**7. 哪些模型缺少必要资产？**
`book_quality.ridge_e2_tfidf`（权重）、`rating.bias`（偏置数组）、全部 `book_quality.*`（scaler/目标编码/SVD）——详见 `p4_blocked_models.md`（含解除条件）。

**8. SemanticAdapter 是否验证通过？**
**通过。** StaticSemanticAdapter：30/30 抽样用户与 P2 CSV 逐行全等（rank/顺序/book/score），排除不凑数、边界与状态处理正确。DynamicSemanticAdapter：画像向量重建 5/5 cos>0.99999；Top-20 集合 30/30 一致；顺序 29/30 全等，1 用户 rank6/7 为浮点近同分翻转（P2 分差 5.96e-8 < float32 ULP），已归因、不判定 P2 有错，P2 顺序仍为权威。

**9. Static 与 Dynamic 有什么区别？**
Static 只读 P2 已保存 Top-20 文件（O(1) 查询、P2 原始排序权威、不重算相似度）；Dynamic 用 P1 图书向量 + P2 画像现场重算余弦 Top-K（与 P2 同候选/排除/同分协议，分数为重算 float32 余弦）。两者都不是动态在线画像；Static 是 P4-3 导入与查询的基础，Dynamic 用于验证映射/协议一致性与未来扩展（如排除已购后重排），不取代 P2 历史结果。

**10. LightGCN 是否具备离线适配条件？**
**具备。** Py3.13/torch2.16 checkpoint 在宿主机 Py3.11/torch2.11 `weights_only=True` 加载成功（遗留未验证问题闭环）；图局部索引复现（47,020×95,591、213,559 边）一致；5 warm 用户 Top-20 冒烟通过；CPU 即可（10.7 s / 峰值 RSS 802 MB）。限制：仅图内 warm 用户；冷用户需回退；全量导出需分块/分时（P4-3）。

**11. MCCLK 各实验分别处于什么状态？**
四组独立结论（不合并）：均为 trained + evaluated（v2.1 正式 Test）+ checkpoint SHA256 与 manifest 一致 + CPU 只读加载成功；但 **CPU 前向未验证、无适配器 → registered / blocked-offline**；E2 达 80 epoch 上限；E5 为阶段六最佳（R@20 0.5417）仍低于 LightGCN/Popularity。

**12. Popularity 是否可以生成新的离线推荐批次？**
**可以**（能力已冒烟验证）：基于训练正向交互（213,559 行）确定性生成热度 Top-K/300 池，秒级；P4-3 按统一 300 本候选池写新批次表；旧链路口径不同，不得混用。

**13. Bias 和 NCF 是否具备评分预测条件？**
**Bias 不具备**（偏置数组未保存，unavailable；不得从 MAE/RMSE 反推）。**NCF 产物完整、checkpoint 可 CPU 加载，但无适配器**（registered）；且 NCF 劣于 Bias，不得作为最佳评分模型。

**14. 书级口碑模型是否具备推理条件？**
**不具备。** 5 个权重文件存在但 StandardScaler/OOF 目标编码/SVD 全部未保存；阶段三最佳 E2 Ridge 权重未保存。全部 blocked；如需可服务口碑模型须另立训练任务并重新验收。

**15. API 容器是否适合承载模型推理？**
**不适合**（无 torch/numpy/pandas/transformers、512 MiB / 0.5 CPU）。保持"API 只读查表、离线生成"架构。

**16. 后续是否需要独立 Worker？**
**需要。** P4-3 的推荐批次生成（Popularity 写库、语义静态导入、条件性 LightGCN 导出）应在宿主机/独立进程离线 worker 执行；资源门限：可用内存 ≥0.35 GB 起步，LightGCN 全图传播峰值 RSS 802 MB，需分块/分时、与 Spark/npm build 严格串行；C 盘剩 25.81 GB（94% 已用）。

**17. 哪些问题阻止进入 P4-2 或 P4-3？**
- **不阻止 P4-2/进入 P4-3**：本阶段核心目标（登记、语义适配器、LightGCN 条件）已达成；
- **进入 P4-3 前需人工确认**（P4-0 §6 遗留 6 项 + 本阶段新增 2 项）：
  1. P4-3 首批来源建议固定为 Popularity 新批次 + P2 语义静态导入（LightGCN 条件性，MCCLK/BPR/ItemKNN 不进首批）；
  2. LightGCN 全量导出的资源窗口（802 MB 峰值 vs 可用内存 0.4–0.8 GB）与串行纪律；
  3. E2 Ridge/Bias/book_quality 预处理缺失是否接受"仅历史登记、不重训"（P4-0 待确认项 5，本阶段维持）；
  4. `t_platform_user` 时机、保留期/磁盘阈值、Kafka 范围（P4-0 待确认项 2/4/6，未决，不阻塞 P4-2 建表但阻塞 P4-5）。

## 二、逐模型验收结论

| model_id | 结论 |
|---|---|
| rec.semantic_p2_top20 | **验证通过**（静态 30/30 全等；动态集合一致、浮点近同分已归因） |
| semantic.encoder_minilm | **验证通过**（资产完整，依赖登记） |
| rec.lightgcn | **验证通过**（加载+推理冒烟 8/8，offline_ready） |
| rec.popularity | **验证通过**（生成能力冒烟；写库属 P4-3） |
| rec.mcclk_e1/e2/e4/e5 | 登记 + 加载核查通过；**blocked-offline**（无适配器/CPU 前向未验证，如实标记） |
| rec.bpr_mf / rec.itemknn | 登记完成；基线不进首批（blocked） |
| rating.ncf_neumf | 登记完成；加载核查通过；无适配器（blocked） |
| rating.bias | **unavailable**（偏置数组缺失） |
| book_quality.*（6 条） | **unavailable/experimental**（预处理与 E2 权重缺失） |
| strategy.e3_hybrid | 登记（策略非模型） |

## 三、验收结论

**通过**——模型资产保护（历史文件零修改，见审计比对）、统一登记（19 条，含任务书全部字段与别名映射）、语义适配器验证（本阶段重点）、LightGCN 离线适配条件验证均达成任务书目标；缺失资产模型全部如实标记 blocked，未降低标准。

**注意事项（非阻塞，进入 P4-2/P4-3 时处理）**：
1. LightGCN 导出资源窗口与串行纪律；
2. P4-0 六项待确认决策仍待人工逐项确认；
3. MCCLK/NCF/BPR/ItemKNN 适配器未排期，如需启用须另行验收。

## 四、执行结束声明

- 已做：全量快照（前/后）与比对；19 条资产登记与 19 份 manifest；适配器接口与语义/LightGCN/Popularity 适配与验证；MCCLK/NCF 只读加载核查；资源报告；四份报告与本验收报告。
- 未做：未修改/删除/覆盖任何历史资产；未训练/重训；未写数据库；未改 API/Vue/SQL/Docker/依赖；未联网下载；未读取测试集交互用于生成或调优；未自动结束任何进程；未进入 P4-2。
- 状态：**立即停止，等待人工验收。**
