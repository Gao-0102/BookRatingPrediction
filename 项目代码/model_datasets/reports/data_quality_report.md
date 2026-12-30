# 统一数据集质量报告（阶段一收尾）

- 生成时间：2026-12-25（build_datasets.py，幂等可重复运行）
- 输出目录：`项目代码/model_datasets/`
- 任务：书级口碑预测（根据图书自身特征预测 BX 显式评分均值）的数据层准备
- 环境改动：无（仅使用宿主机 Python + 标准库 + langdetect，未触碰 Docker/Spark/MySQL 任何配置）

## 1. BX 数据

| 指标 | 数值 |
|---|---|
| 书目原始行数 | 271,360 |
| 书目去重后有效书 | 270,997（ISBN 重复行 363，按既有规则保留首条） |
| ISBN 校验位有效 | 270,928（69 本保留但标记 `isbn_checksum_valid=0`） |
| **评分原始行数** | 1,149,780 |
| **显式评分（1–10）** | 433,647 |
| **隐式交互（0 分）** | 716,078（绝不作标签） |
| 非法评分/ISBN 行 | 55 |
| 重复 (user,isbn) 对 | 15（其中评分数值冲突 8；按既有 clean 规则去重保留首条） |
| 去重后显式评分 | 433,632 |
| 有效用户数 | 105,283 |
| 有显式评分的书目内书 | 149,734（书目外 ISBN 35,833 不入书级统计） |
| 与 MySQL 清洗表核对 | bx_books_clean=270,930 / bx_ratings_clean=383,793 / feat_books=7,312；本管线 ≥8 阈值 7,317，差 5 本来自清洗规则细节（ISBN 校验位验证 vs 正则校验），已如实记录 |
| 评分值分布 | 1:1,770 / 2:2,759 / 3:5,995 / 4:8,903 / 5:50,970 / 6:36,922 / 7:76,452 / 8:103,732 / 9:67,537 / 10:78,607 |

## 2. Open Library 数据

| 指标 | 数值 |
|---|---|
| 图书总数 | 5,040 |
| 有简介 | 2,803 |
| 命中 BX 书目的 BX 书（BX 侧） | 783 |
| 命中的 OL 记录（OL 侧，校验位严格口径） | **672** |
| 无法匹配 BX | 4,368（完整保留于 `extended_books.csv`，未伪造 BX ID） |
| 映射冲突 | 0 |

口径说明：此前执行报告的 737 为未验证校验位的宽松口径；本表为**校验位验证后的严格口径**（672），差异 65 本如实记录，以严格口径为准。

## 3. 公开 BX 简介数据（zheng-da）

| 指标 | 数值 |
|---|---|
| 原始文本行数 | 36,595（唯一 ISBN 36,593，重复行 2） |
| 匹配 BX 书 | **35,584** |
| 有效简介（≥30 字符） | **34,767** |
| 极短简介（<30 字符，标记保留） | 817 |
| 重复简介文本（标记保留） | 3,403 |
| HTML 实体解码处理 | 8,317 |
| 控制字符处理 | 3 |
| 匹配书覆盖的 BX 显式评分 | 236,104 条（占全量显式 54.5%） |
| 语言标记 | langdetect 已标记（非英文仅标记不删除，如 de/fr/es） |

## 4. 统一图书表（unified_books，270,997 行）

| 指标 | 数值 |
|---|---|
| 有简介图书 | 36,044（13.3%）——主简介来源：zhengda_public 35,581 / openlibrary 468 / 无 234,948 |
| 多来源简介书（保留全部来源可追溯） | 137 |
| 有作者 | 270,996 |
| 有主题（subjects，来自 OL） | 772 |
| 有页数（来自 OL） | 774 |
| 有出版年份 | 266,385 |
| 映射冲突 | 0 |

简介规则执行情况：原始文本 100% 保留于 `cleaned_descriptions.jsonl`（每行含 raw + cleaned + 来源 + 语言 + 质量标记）；主简介按 zhengda > OL 优先写入统一表，其余来源不丢弃。

## 5. 口碑预测数据集

| 指标 | 数值 |
|---|---|
| 阈值 ≥1 / ≥5 / ≥8 / ≥10 可用书 | 149,734 / 13,805 / **7,317** / 5,446 |
| **主实验阈值** | **≥8**（与既有 feat_books 的 MIN_RATINGS=8 口径一致，可比；样本量比 ≥10 多 34%） |
| 数据集规模 | 7,317 本 |
| Train / Validation / Test | **5,121 / 1,097 / 1,099**（70/15/15，seed=42，书级划分） |
| 标签分布（rating_mean） | mean 7.697，median 7.714，min 3.0，max 10.0 |
| 每书评分数（≥8 内） | min 8，median 13，max 707 |

## 6. 数据泄漏检查（程序断言，全部通过）

1. `split_disjoint`：三个集合 bx_book_id 两两不交集 ✓
2. `split_union_equals_dataset`：并集等于全集 ✓
3. `all_splits_meet_threshold`：所有集合书均 ≥8 条显式评分 ✓
4. `no_zero_rating_in_labels`：标签全部来自 1–10 显式评分 ✓
5. `author_publisher_aggregates_not_included`：主表与划分文件不含任何作者/出版社聚合特征；**该类特征必须由第二阶段在 train 集上拟合**（split_manifest.json 已写入此规则）✓

**既有管线泄漏警示**：`feat_books.author_loo_mean / publisher_loo_mean` 由全量显式评分聚合（含测试集书的评分），`benchmark_models.py` 直接用作测试集预测 → 存在跨划分泄漏。新数据集有意不提供该字段，第二阶段如需作者/出版社均分特征，必须只用 `book_rating_train.csv` 的标签计算、未知类别回退 train 全局均值。

## 7. 文件清单与复现

```
model_datasets/
├── build_datasets.py                  # 全管线（幂等）
├── processed/
│   ├── unified_books.csv / .jsonl     # 270,997 行统一主表
│   ├── extended_books.csv             # 4,368 本 OL 未匹配书
│   ├── cleaned_descriptions.jsonl     # 36,186 条简介明细（raw+cleaned+来源+标记）
│   ├── explicit_ratings.csv           # 433,632 条显式评分
│   └── book_rating_statistics.csv     # 149,734 本书的评分统计（标签来源）
├── splits/
│   ├── book_rating_train.csv / _validation.csv / _test.csv
│   └── split_manifest.json            # seed/阈值/输入文件指纹/泄漏检查结果
├── reports/data_quality_report.json / .md
└── logs/run_*.log
```

复现：`python build_datasets.py`（约 1.5 分钟；输入文件指纹见 manifest，保证可追溯）。
