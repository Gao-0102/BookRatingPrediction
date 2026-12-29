# P4-1 · 不可用/阻断模型清单（p4_blocked_models.md）

- 阶段：P4-1
- 日期：2026-12-29（UTC+8）
- 原则：缺少资产的模型如实标记 blocked，**不重训、不补造参数、不从测试集反推、不为显示可用而降低标准**。

## 阻断清单

| model_id | 状态 | 阻断原因（逐项） | 解除条件（需人工决策） |
|---|---|---|---|
| `book_quality.ridge_e2_tfidf`（阶段三最佳口碑） | **unavailable** | 1) 模型权重未保存（仅 `predictions/E2_ridge_tfidf.csv`）；2) StandardScaler 未保存；3) OOF 目标编码未保存 | 另立训练任务（重训 + 保存全部预处理）并重新验收；P4 内禁止自动重训 |
| `rating.bias`（阶段四最佳评分预测） | **unavailable** | 1) user 偏置数组未保存；2) item 偏置数组未保存；仅存 `global_mean` 与 `bias_lambda`；3) 不得从历史 MAE/RMSE 反推参数 | 另立训练任务（训练并保存完整偏置数组 + 映射）并重新验收 |
| `book_quality.ridge_b` / `book_quality.mlp_b`（阶段二） | experimental / incomplete | StandardScaler 与 OOF 目标编码未保存，无法对新输入复现特征 | 同上（若业务需要） |
| `book_quality.ridge_e1_strict` / `book_quality.mlp_e1_strict`（阶段三 E1） | experimental / incomplete | scaler/目标编码未保存 | 同上 |
| `book_quality.mlp_e2m_tfidf_svd` | experimental / incomplete | SVD 变换、scaler、目标编码未保存 | 同上 |
| `rec.mcclk_e1/e2/e4/e5` | registered / blocked-offline | 1) 无适配器；2) CPU 前向未验证（仅 CUDA 验证，checkpoint CPU 只读加载已验证成功）；3) device_requirement=cuda_6gb；4) 四组 Test R@20（0.4873/0.5208/0.4877/0.5417）均低于 LightGCN 0.5942 与 Popularity 0.6088；5) E2 达 80 epoch 上限 | 人工确认是否需要 MCCLK 适配器（建议：不进入首批，P4-3 只做 Popularity + 语义导入 + LightGCN） |
| `rec.bpr_mf` / `rec.itemknn` | registered | 基线对照模型，Test R@20 0.4130/0.2953 低于 LightGCN/Popularity；无适配器（未排期） | 不进入首批；如回归需要再实现 |
| `rating.ncf_neumf` | registered | 无适配器；API 容器无 torch；**劣于 Bias**（MAE 1.3040 > 1.2703）；不得宣称最佳评分模型 | 如需评分预测接口，先解决 Bias 参数缺失（Bias 优先于 NCF） |
| `strategy.e3_hybrid` | experimental | 策略配置而非模型（`is_pure_semantic=false`、`fallback_used=true`、e3b 未执行）；不作为 `model_id` 参与默认切换 | P4-3 如实现混合策略需单独设计与验收 |
| 任何模型的 `online_usable` | 全部 False | API 容器（Python 3.10.22、512 MiB）无 torch/numpy/pandas/transformers；`platform_user_id` 体系未建立 | 在线推理需独立 Worker 决策 + 平台用户体系（P4-2/P4-5 人工确认） |

## 明确不做（本阶段纪律）

1. 未为上述任何模型补造参数、复制其他版本文件或重训；
2. 未从历史评估报告中的指标反推模型参数；
3. 未将验证/测试集交互用于适配器调优或热度生成；
4. 未把"P2 已有 Top-20"描述为动态画像，未把 E3 策略描述为已训练模型。
