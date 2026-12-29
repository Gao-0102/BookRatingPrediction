# 阶段七外·图书语义推荐实验 P1 报告
## E1 Sentence-BERT（all-MiniLM-L6-v2）GPU 语义向量编码

- 实验目录：`项目代码/model_datasets/stage_semantic/`
- 执行时间（UTC）：2026-12-28
- 执行范围：仅 P1（模型下载、GPU 编码、产物一致性检查）；未进入 P2，未下载 BGE，未修改阶段一至阶段六产物、数据库、API、前端、Docker 与阶段七代码。

---

## 一、执行结论

| 项目 | 结果 |
|---|---|
| 模型是否成功下载 | 是，10 个文件，共 91,578,299 字节 |
| 模型来源 | `sentence-transformers/all-MiniLM-L6-v2`，commit `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` |
| 下载端点 | 官方 `huggingface.co` 当前网络下 TLS 握手失败；按任务书优先级回退 `https://hf-mirror.com` 完成下载 |
| CUDA 是否成功使用 | 是；PyTorch 2.11.0+cu126，CUDA 12.6，NVIDIA GeForce RTX 4050 Laptop GPU |
| 实际编码图书数量 | 36,044 本（全部有有效简介图书） |
| 编码是否全部完成 | 是，36,044 / 36,044 |
| 向量维度 / 类型 | 384 维，float32，L2 归一化 |
| 实际 batch size | 16（先做 batch=8 冒烟，再做 batch=16 校准后确定） |
| GPU 显存峰值 | allocated 0.159 GB，reserved 0.215 GB |
| 编码耗时 | 67.401 秒（仅编码循环）；平均 1.870 ms/本；含模型加载总耗时 68.743 秒 |
| 数据一致性检查 | 28 / 28 项全部通过 |
| 是否通过 P1 验收 | 是（待人工确认后进入 P2） |
| 是否需要人工处理的问题 | 无阻塞问题；宿主机可用内存极低（采样最低 0.121 GB），P2 前需继续保持低内存策略 |

---

## 二、模型下载与版本

### 2.1 下载结果

- 模型仓库：`sentence-transformers/all-MiniLM-L6-v2`
- 请求 revision：`main`
- 解析 commit：`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`
- 实际下载端点：`https://hf-mirror.com`
- 本地目录：`项目代码/model_datasets/stage_semantic/model/all-MiniLM-L6-v2/`
- 文件数：10
- 总大小：91,578,299 字节（约 87.34 MiB）

官方端点探测结果：当前代理环境下 `https://huggingface.co` 返回 `SSLError: EOF occurred in violation of protocol`，无法正常完成 TLS 握手。按任务书“官方优先、失败可用镜像”的规则，回退到 `https://hf-mirror.com` 下载。未使用来源不明的第三方权重。

> 说明：模型文件从镜像下载完成后，`download_model.py` 对本地已有文件执行完整性与 SHA256 校验并生成清单，因此 `results/model_download_manifest.json` 中 `used_existing_files` 为 `true`。清单中的 commit 来自镜像响应头 `X-Repo-Commit`，与下载缓存元数据中的 commit 一致。

### 2.2 文件清单与关键哈希

| 文件 | 大小（字节） | SHA256 |
|---|---:|---|
| `model.safetensors` | 90,868,376 | `53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db` |
| `tokenizer.json` | 466,247 | `be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037` |
| `vocab.txt` | 231,508 | `07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3` |
| `config.json` | 612 | `953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41` |
| `tokenizer_config.json` | 350 | `acb92769e8195aabd29b7b2137a9e6d6e25c476a4f15aa4355c233426c61576b` |
| `special_tokens_map.json` | 112 | `303df45a03609e4ead04bc3dc1536d0ab19b5358db685b6f3da123d05ec200e3` |
| `modules.json` | 349 | `84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf` |
| `sentence_bert_config.json` | 53 | `fc1993fde0a95c24ec6c022539d41cf6e2f7c9721e5415d6fb6897472a9cd4b7` |
| `1_Pooling/config.json` | 190 | `4be450dde3b0273bb9787637cfbd28fe04a7ba6ab9d36ac48e92b11e350ffc23` |
| `README.md` | 10,502 | `dcd602d2fd35c203a247304a06fec6654a12f7941b739f9221a064fe8dc3b7f0` |

完整清单：`results/model_download_manifest.json`。

---

## 三、实际运行环境

| 项目 | 实际值 |
|---|---|
| Python | 3.11.3 |
| PyTorch | 2.11.0+cu126 |
| CUDA | 12.6，`torch.cuda.is_available() == True` |
| GPU | NVIDIA GeForce RTX 4050 Laptop GPU，可见显存 5.997 GB |
| transformers | 5.8.0 |
| numpy | 2.2.6 |
| sentence-transformers | 未安装，未使用 |
| 模型类 / 分词器类 | `BertModel` / `BertTokenizer`（`is_fast=True`） |
| 依赖变更 | 无；未安装、升级或降级任何 Python 依赖 |
| DataLoader | 未使用；按批流式读取 JSONL，无多进程 |

---

## 四、编码数据范围与对齐规则

### 4.1 数据来源

- 图书元数据：`项目代码/model_datasets/processed/unified_books.csv`
- 清洗后简介：`项目代码/model_datasets/processed/cleaned_descriptions.jsonl`
- 阶段五映射与评估数据：仅读取 `stage4_ncf/mappings/book_id_map.json` 与 `stage5_lightgcn/data/*.csv` 用于覆盖率核验，未修改。

### 4.2 对齐与去重

1. 以 `unified_books.csv` 中 `description` 非空的图书为范围，共 **36,044** 本。
2. 以真实 `bx_book_id` 精确对齐 `cleaned_descriptions.jsonl`，不使用标题相似度、ISBN 模糊匹配或任何推测关联。
3. 用 `cleaned_text` 的 SHA256 与 `unified_books.description` 的 SHA256 逐本核对；不匹配即不采用。
4. `cleaned_descriptions.jsonl` 共 36,186 行：空文本 5 行；非空 36,181 行；唯一非空 ID 36,044 个；重复 ID 137 个（多出 137 行）。对重复 ID，选择 SHA256 与 `unified_books.description` 完全一致的那一条；137 个重复 ID 均找到且仅采用匹配版本。
5. 最终匹配 36,044 本，缺失 0，多余 0，哈希不匹配 0。
6. 排序规则：按数值型 `bx_book_id` 升序；`embedding_index` 从 0 连续到 36,043。第一本 `bx_book_id=99`，最后一本 `bx_book_id=270861`。
7. 36,044 本均有非空 title 与 author；简介字符数最小 1、中位数 578、最大 9,870。

审计文件：`results/corpus_alignment_audit.json`。

### 4.3 编码文本模板

- 输入文本：`title + "\n" + author + "\n" + cleaned_text`
- 缺失字段：按空字符串处理，拼接后去除首尾空白。
- 不加入 ISBN、`bx_book_id`、`model_book_index` 等标识符。
- 使用 `cleaned_descriptions.jsonl` 的 `cleaned_text`，不使用未清洗的 `raw_text`。

---

## 五、编码方法

| 项目 | 配置 |
|---|---|
| 模型 | `sentence-transformers/all-MiniLM-L6-v2` |
| 池化 | 按 `attention_mask` 做 masked mean pooling，排除 padding token |
| 归一化 | L2 归一化 |
| 输出 | 384 维 float32 |
| 最大序列长度 | 256 |
| 推理模式 | `model.eval()` + `torch.inference_mode()` |
| 设备 | CUDA |
| 批处理 | 流式读取 JSONL，手动组批；不一次性加载全部 tokenized 数据 |
| 保存方式 | `numpy` memmap 分块写入，完成后原子重命名 |
| 依赖 | 仅现有 `transformers` + `torch` + `numpy` + `pandas`，未安装 `sentence-transformers` |

实现脚本：`scripts/encode_books.py`。

### 5.1 冒烟与 batch size 选择

| 测试 | batch size | 图书数 | GPU 峰值 allocated | GPU 峰值 reserved | 宿主机可用内存（前→后/最低） | 编码耗时 | 平均每本 |
|---|---:|---:|---:|---:|---|---:|---:|
| 冒烟 | 8 | 32 | 0.126 GB | 0.146 GB | 0.474 → 0.258 GB | 0.517 s | 16.171 ms |
| 校准 | 16 | 32 | 0.159 GB | 0.213 GB | 0.842 → 0.460 GB | 0.414 s | 12.932 ms |
| 全量 | 16 | 36,044 | 0.159 GB | 0.215 GB | 0.600 → 0.473 GB；采样最低 0.121 GB | 67.401 s | 1.870 ms |

结论：batch=8 冒烟通过；batch=16 校准显示 GPU 峰值仅约 0.159 GB、宿主机内存可完成且速度更好；考虑到宿主机可用内存长期偏低，未提升到 batch=32，更未使用 64。全量运行期间未发生 CUDA OOM，未终止其他程序，未发生系统崩溃。

### 5.2 全量运行资源记录

| 项目 | 实际值 |
|---|---|
| 编码前 GPU 空闲显存 | 4.956 GB / 5.997 GB |
| 模型加载后 GPU 已分配 / 保留 | 0.085 GB / 0.102 GB |
| 编码峰值 GPU 已分配 | 0.159 GB（170,782,208 字节） |
| 编码峰值 GPU 保留 | 0.215 GB（230,686,720 字节） |
| 编码后 GPU 已分配 / 保留 | 0.094 GB / 0.215 GB |
| 编码后 GPU 空闲显存 | 4.720 GB |
| 宿主机总内存 | 15.746 GB |
| 编码前宿主机可用内存 | 0.600 GB |
| 模型加载后宿主机可用内存 | 0.356 GB |
| 编码后宿主机可用内存 | 0.473 GB |
| 编码期间采样最低可用内存 | 0.121 GB |
| 本进程 RSS 采样峰值 | 1.143 GB |
| 实际 batch size | 16 |
| 批次数 | 2,253 |
| 编码循环耗时 | 67.401 秒 |
| 模型加载耗时 | 1.277 秒 |
| 总运行耗时 | 68.743 秒 |
| 平均每本编码耗时 | 1.870 ms |

说明：宿主机可用内存最低采样值为 0.121 GB，接近任务书要求的安全阈值（脚本内低于 0.10 GB 会主动中止）；本次未触发中止，但说明本机内存余量很小，P2 必须继续保持流式/分块处理，不能同时加载大对象。

### 5.3 截断情况

| 项目 | 实际值 |
|---|---|
| `max_seq_length` | 256 |
| 原始 token 数最小值 | 6 |
| 原始 token 数最大值 | 2,366 |
| 原始 token 数均值 | 163.50 |
| 被截断图书数 | 5,882 / 36,044 |
| 截断比例 | 16.3189% |

截断仅因 `max_seq_length=256` 限制，已按配置执行；长简介图书的尾部信息未进入模型编码。

---

## 六、产物清单

| 产物 | 路径（相对 `项目代码/model_datasets/stage_semantic/`） | 大小（字节） | SHA256 |
|---|---|---:|---|
| 图书语义向量 | `embeddings/book_embeddings.npy` | 55,363,712 | `bfc9fb1138604f1ff922a665c5c60764f06ab7b98164a54417e1252e2fbc0d62` |
| 向量索引映射 | `mappings/book_embedding_mapping.csv` | 3,286,348 | `fbd65eb427b30c439956195fe2ca917d253fae5d5883365045ab561ccb47ee3c` |
| 编码语料（中间产物） | `embeddings/encoding_corpus.jsonl` | 36,854,513 | `8eaff4e44c147a548edc273719ed86dc980d277d7bd53404edfab53ac7fee774` |
| 模型与编码元数据 | `results/embedding_metadata.json` | 5,279 | 见最终 `results/file_manifest.json` |
| 覆盖率统计 | `results/coverage_summary.json` | 1,027 | 见最终 `results/file_manifest.json` |
| 一致性检查报告 | `results/validation_report.json` | 5,848 | 见最终 `results/file_manifest.json` |
| 模型下载清单 | `results/model_download_manifest.json` | 2,729 | 见最终 `results/file_manifest.json` |
| 语料对齐审计 | `results/corpus_alignment_audit.json` | 1,124 | 见最终 `results/file_manifest.json` |
| batch=8 冒烟结果 | `results/smoke_test_b8.json` | 4,975 | 见最终 `results/file_manifest.json` |
| batch=16 校准结果 | `results/smoke_test_b16.json` | 4,974 | 见最终 `results/file_manifest.json` |
| 编码配置 | `configs/model_e1_minilm.json` | 984 | 见最终 `results/file_manifest.json` |
| 编码脚本 | `scripts/encode_books.py` | — | 见最终 `results/file_manifest.json` |
| 语料准备脚本 | `scripts/prepare_corpus.py` | — | 见最终 `results/file_manifest.json` |
| 模型下载脚本 | `scripts/download_model.py` | — | 见最终 `results/file_manifest.json` |
| 一致性检查脚本 | `scripts/validate_embeddings.py` | — | 见最终 `results/file_manifest.json` |
| 全量编码日志 | `logs/encode_full.log` | — | 见最终 `results/file_manifest.json` |
| P1 报告 | `reports/p1_encoding_report.md` | — | 见最终 `results/file_manifest.json` |

最终全量文件清单（含模型文件、脚本、日志与报告）：`results/file_manifest.json`。

映射文件字段：`embedding_index, bx_book_id, title_chars, author_chars, cleaned_text_chars, has_title, has_author, description_sha256`。  
`book_embeddings.npy` 第 `i` 行与映射中 `embedding_index=i` 的 `bx_book_id` 一一对应。

---

## 七、数据一致性检查结果

独立检查脚本：`scripts/validate_embeddings.py`；结果：**28 / 28 项通过，status = passed**。

| 检查项 | 结果 |
|---|---|
| 预期图书数与成功编码数量一致 | 通过：36,044 = 36,044 |
| 向量行数与映射行数一致 | 通过：36,044 = 36,044 |
| 每本图书只有一个向量索引 | 通过：索引连续 0..36,043，唯一 36,044 个 |
| `bx_book_id` 不重复 | 通过：36,044 个唯一 ID |
| 向量维度为 384 | 通过：shape = (36,044, 384) |
| 不存在 NaN 和 Inf | 通过：分块扫描全部为有限值 |
| 不存在零向量 | 通过：0 个 |
| L2 范数接近 1 | 通过：min=0.99999988，max=1.00000012，mean=1.0，最大偏差 1.2e-7，超出 1e-4 的向量 0 个 |
| 向量与映射顺序一致 | 通过：映射与语料 JSONL 逐行核对 `embedding_index`、`bx_book_id`、`description_sha256` 全部一致 |
| 可根据 `bx_book_id` 找到向量 | 通过：204 个确定性抽样（含首尾）全部命中且范数正常 |
| 训练图书中有简介的 28,384 本匹配语义向量 | 通过：28,384 / 28,384 |
| 不修改阶段六旧覆盖率报告与旧文件 | 通过：仅读取旧文件，未写入；新产物全部位于 `stage_semantic/` |

补充核验：
- 向量 dtype = float32；文件大小 55,363,712 字节。
- `unified_books` 中有效简介 ID 集合与语义向量 ID 集合完全一致（36,044）。
- 阶段五唯一训练图书 95,591 本，其中有简介 28,384 本（29.6932%），全部能匹配到语义向量。
- 未修改阶段一至阶段六任何文件、数据库、API、前端、Docker 配置；未触碰 cinelab；未运行阶段七 P0–P6。

---

## 八、覆盖率统计

| 口径 | 有简介/语义向量 | 总量 | 覆盖率 |
|---|---:|---:|---:|
| 全库图书 | 36,044 | 270,997 | 13.3005% |
| 有评分图书（阶段四映射） | 33,535 | 149,734 | 22.3964% |
| 阶段五唯一训练图书 | 28,384 | 95,591 | 29.6932% |
| 阶段五训练正样本交互 | 134,664 | 213,559 | 63.0570% |
| 阶段五测试正样本交互（仅统计覆盖，不用于选模型） | 3,517 | 5,200 | 67.6346% |

结论：语义向量已覆盖全部 36,044 本有有效简介图书，但全库覆盖率仍只有 13.30%；阶段五训练图书中约 70.31% 没有语义向量，训练正样本中约 36.94% 没有语义向量。P2/P3 必须把“无语义图书/无语义用户”的覆盖限制显式纳入评估口径，不能为无简介图书伪造语义向量，也不能把语义相似度当作全量召回。

---

## 九、尚未解决的问题与风险

1. **宿主机可用内存极低**：全量编码期间采样最低可用内存 0.121 GB，虽未触发中止，但余量很小。P2 构建用户兴趣向量与 Top-K 时仍需流式/分块处理，避免同时加载大量 Python 对象；不建议在当前机器上直接提高 batch size 或并行跑多任务。
2. **官方下载端点不可用**：当前网络下 `huggingface.co` TLS 握手失败，模型实际从 `hf-mirror.com` 获取。已记录 commit 与全部文件 SHA256；若后续重新下载，需核对 commit 与哈希，避免镜像内容变化。
3. **长简介截断**：5,882 本（16.3189%）原始 token 数超过 256 被截断，原始最大 2,366 token；长简介尾部语义未编码。后续如需改善长文本覆盖，应作为独立消融实验评估（例如提高 max length 或分段池化），不能在 P1 擅自更改。
4. **语义覆盖不完整**：全库仅 13.30% 有简介；阶段五测试正样本仍有 32.37% 无简介。语义推荐只能作为召回/重排的补充信号，不能替代 LightGCN/Popularity 的完整召回；P2/P3 需分别报告“全体用户”和“有语义兴趣用户”两种口径。
5. **E2 BGE 未执行**：按任务书要求，BGE 必须等 E1 验收后再进入 P4；本阶段未下载 BGE。
6. **清单生成时机**：`model_download_manifest.json` 的 `used_existing_files=true` 是下载后校验流程造成的；模型文件本身的完整性已通过 SHA256 和 transformers 实际加载验证，commit 已记录。
7. **ID 空间注意事项**：语义映射使用原始 `bx_book_id`（字符串，数值升序）；阶段五使用 `model_book_index`。P2 关联必须通过 `stage4_ncf/mappings/book_id_map.json` 转换，禁止把 `book_index` 当作 `bx_book_id` 直接查询。

---

## 十、复现命令

```bash
PY="/c/Users/高静雯/AppData/Local/Programs/Python/Python311/python.exe"
BASE="项目代码/model_datasets/stage_semantic"

# 1) 模型下载/校验（已有文件时不覆盖，仅校验并生成清单）
"$PY" "$BASE/scripts/download_model.py" \
  --config "$BASE/configs/model_e1_minilm.json" \
  --output-dir "$BASE/model/all-MiniLM-L6-v2" \
  --manifest "$BASE/results/model_download_manifest.json"

# 2) 构建 36,044 本编码语料
"$PY" "$BASE/scripts/prepare_corpus.py" \
  --unified-books "项目代码/model_datasets/processed/unified_books.csv" \
  --cleaned-descriptions "项目代码/model_datasets/processed/cleaned_descriptions.jsonl" \
  --output-corpus "$BASE/embeddings/encoding_corpus.jsonl" \
  --output-audit "$BASE/results/corpus_alignment_audit.json"

# 3) batch=8 冒烟
"$PY" "$BASE/scripts/encode_books.py" \
  --config "$BASE/configs/model_e1_minilm.json" \
  --model-dir "$BASE/model/all-MiniLM-L6-v2" \
  --model-manifest "$BASE/results/model_download_manifest.json" \
  --corpus "$BASE/embeddings/encoding_corpus.jsonl" \
  --embeddings-out "$BASE/embeddings/book_embeddings.npy" \
  --mapping-out "$BASE/mappings/book_embedding_mapping.csv" \
  --metadata-out "$BASE/results/embedding_metadata.json" \
  --smoke --smoke-out "$BASE/results/smoke_test_b8.json" --limit 32 --batch-size 8

# 4) 全量编码（batch=16）
"$PY" "$BASE/scripts/encode_books.py" \
  --config "$BASE/configs/model_e1_minilm.json" \
  --model-dir "$BASE/model/all-MiniLM-L6-v2" \
  --model-manifest "$BASE/results/model_download_manifest.json" \
  --corpus "$BASE/embeddings/encoding_corpus.jsonl" \
  --embeddings-out "$BASE/embeddings/book_embeddings.npy" \
  --mapping-out "$BASE/mappings/book_embedding_mapping.csv" \
  --metadata-out "$BASE/results/embedding_metadata.json" \
  --batch-size 16

# 5) 一致性检查与覆盖率
"$PY" "$BASE/scripts/validate_embeddings.py" \
  --embeddings "$BASE/embeddings/book_embeddings.npy" \
  --mapping "$BASE/mappings/book_embedding_mapping.csv" \
  --corpus "$BASE/embeddings/encoding_corpus.jsonl" \
  --metadata "$BASE/results/embedding_metadata.json" \
  --model-manifest "$BASE/results/model_download_manifest.json" \
  --unified-books "项目代码/model_datasets/processed/unified_books.csv" \
  --stage4-book-map "项目代码/model_datasets/stage4_ncf/mappings/book_id_map.json" \
  --stage5-train-positive "项目代码/model_datasets/stage5_lightgcn/data/train_positive.csv" \
  --stage5-test-positive "项目代码/model_datasets/stage5_lightgcn/data/test_positive.csv" \
  --output-validation "$BASE/results/validation_report.json" \
  --output-coverage "$BASE/results/coverage_summary.json"
```

---

## 十一、P1 验收点

- E1 MiniLM 模型已下载并校验；
- CUDA 已实际使用；
- 36,044 本有有效简介图书全部编码完成；
- 384 维 float32 L2 归一化向量与 `bx_book_id` 一一对应；
- 28 项一致性检查全部通过；
- 未进入 P2，未下载 BGE，未修改阶段七及旧阶段产物。

**停在 P1 验收点，等待人工确认后再执行 P2。**
