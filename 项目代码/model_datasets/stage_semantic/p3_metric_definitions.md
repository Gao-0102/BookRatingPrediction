# P3 指标定义与阶段五口径对照（修订版 v2）

> 配套文档：`p3_evaluation_plan.md`、`p3_data_protocol_audit.md`、`p3_implementation_checklist.md`。
> 状态：设计稿（2026-12-28 修订版 v2），已纳入 M2 / M7 / S4 / S5 / S6 修订；尚未运行 P3。所有定义在本文件预先固定，P3 运行期间不得根据验证/测试结果修改。
> 本轮修订要点：Precision 元数据统一为 `numerator=总命中数`、`denominator=N×K`、`denominator_kind=users_x_k`；Recall 宏平均元数据统一为 `numerator=sum(hits/P_u)`、`denominator=N`、`denominator_kind=users`；Novelty 的 $p_b$ 改称“平滑热度权重”；Diversity 增加 $n_u$ 分布输出；修正“35,306 是候选数”的表述；全文表格与公式重新排版。

---

## 1. 符号与通用约定

| 符号 | 含义 |
|---|---|
| $U$ | 一次评估中的用户集合 |
| $N$ | 评估用户数，$N=\lvert U\rvert$ |
| $P_u$ | 用户 $u$ 的目标正样本集合；阶段四/五评估中每用户恰有 1 个目标正样本（$\lvert P_u\rvert=1$）；公式保留多正样本通用形式 |
| $C_u$ | 用户 $u$ 的候选列表；固定 100 候选时 $\lvert C_u\rvert=100$；E1-A 语义候选子集时 $\lvert C_u\rvert=m_u$；E2 为语义目录排除训练交互后的可用候选集（每用户约 3.6 万本），排序指标使用 P2 已保存 Top-20 |
| $m_u$ | 用户 $u$ 在固定 100 候选中具有 P1 语义向量的候选数（E1 / E3 使用；具体数值运行时计算） |
| $s(u,b)$ | 模型对用户 $u$ 与图书 $b$ 的分数 |
| $\pi_u$ | $C_u$ 按声明规则排序后的列表（1-based 名次） |
| $K$ | 截断位置，$K\in\{10,20\}$ |
| $L_u$ | 实际返回列表长度，$L_u=\min(K,\lvert C_u\rvert)$；若模型只返回 $m_u<K$ 条，则 $L_u=m_u$ |
| $\mathrm{hits}_u(K)$ | $\pi_u$ 前 $K$ 个位置中属于 $P_u$ 的图书数量；若实际列表长度 $L_u<K$，只统计已有位置，缺失位置视为未命中 |

通用约定：

- **相关性**采用二元相关性：$rel(u,b)=1$ 若 $b\in P_u$，否则为 0；与阶段五一致。
- **聚合方式**采用宏平均（每用户等权），除非另行说明。
- **元数据统一要求**：所有指标必须同时保存 `value`、`numerator`、`denominator`、`denominator_kind`、`users`，并按适用性保存 `positives`、`k`、`total_hits`、`items_total` 等；所有指标恒满足 `value == numerator / denominator`（独立校验据此复算）。
- **E2 候选规模说明**：35,306 是**有语义画像用户数**，不是候选图书数。E2 每用户可用语义候选数为 31,895–36,043 本（2026-12-28 审计快照：min 31,895 / median 36,042 / max 36,043，运行时重新计算）；评估使用 P2 已保存 Top-20 列表，不重新打分全目录。

### 1.1 统一排序规则

1. **语义模型（E1 / E3 语义部分，实时打分）**：
   - 先对余弦相似度执行 `s' = clip(s, -1, 1)`；
   - 按 `s'` 降序排序；同分按 `bx_book_id` 数值升序（等价 P1 `embedding_index` 升序，与 P2 已验收输出一致）。
2. **E2（使用 P2 已保存推荐列表）**：
   - **直接使用 P2 已保存的 Top-20 顺序**，`use_saved_p2_order=true`；
   - `clip` 只用于分数范围校验与敏感性统计（`clip_applied=true`），**不重排**已保存顺序（`clip_tie_reorder_applied=false`），不写回 P2 CSV，不生成替代原始顺序的重排推荐文件。
3. **阶段五基线（Popularity / LightGCN，P3 重评或引用已保存结果）**：
   - 按模型原生分数降序；同分按 `book_index` 升序（阶段五 `np.lexsort((cands, -scores))`）。
4. **E3 混合策略**：语义候选块内按规则 1；回退块按 Popularity 分数降序、同分 `book_index` 升序。
5. **未评分尾部（E1-B）**：无语义候选不赋分，排在所有语义候选之后，内部按 `bx_book_id` 数值升序；该协议单独标注 `protocol=semantic_plus_unscored_tail`、`is_pure_semantic=false`。
6. 说明：`book_index` 升序与 `bx_book_id` 数值升序**不等价**（已核对阶段四映射），因此同分规则属于模型评估协议的一部分，比较时需披露；并列敏感处需做双规则敏感性检查（仅作敏感性，不替换主结果）。

### 1.2 用户集合、分层与口径

- **统一状态优先级**（每用户唯一状态）：`cold_no_train_positive` → `no_semantic_profile` → `target_positive_not_semantic` → `evaluable`。
- **不可评估用户**必须保留计数与原因，不得静默删除。
- **E1-A 分层**：主比较集合为 `S4 ∩ {m≥20}`；`S4` 整体仅作补充；`S5`（`m<20`）单独报告。`S5` 的 Recall@20 / HitRate@20 / Precision@20 是构造必然值（目标在长度小于 20 的列表内），不得解释为模型排序能力。
- **E1-B 四类分层**：目标有语义 × `m<20 / m≥20` 四类；目标有语义的 S4 为语义推荐主表；目标无语义用户仅作 `tail_protocol_only` 诊断；目标无语义且 `m≥20` 时目标从语义候选尾部开始，Top-20 结构性无法命中。
- **E3 六类分层**：见 `p3_evaluation_plan.md` 第 6.3 节；语义推荐能力主子集为“有画像、目标有语义、`m≥20`”。
- 短列表用户（$m_u<20$）不排除，单独分层报告。
- 实际用户人数、$m$ 分布、各类边界人数必须在运行时从数据重新计算；审计快照数字仅用于运行时核对，不一致时报告并停止相关评估。

---

## 2. 主要排序指标

以下公式均针对单个用户 $u$，最终指标为 $U$ 上宏平均。`hits_u(K)` 定义见第 1 节。

### 2.1 Recall@K

$$
\mathrm{Recall@K} = \frac{1}{N}\sum_{u\in U}\frac{\mathrm{hits}_u(K)}{\lvert P_u\rvert}
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | $\sum_{u\in U}\mathrm{hits}_u(K)/\lvert P_u\rvert$（所有用户的逐用户召回率之和） |
| `denominator` | $N$ |
| `denominator_kind` | `users` |
| `users` | $N$ |
| `positives` | $\sum_{u\in U}\lvert P_u\rvert$ |
| `k` | 10 或 20 |

- 本数据集所有用户 $\lvert P_u\rvert=1$，此时 `numerator` 等于总命中数 $\sum_u \mathrm{hits}_u(K)$，`denominator` 等于 $N$（也等于 `positives`）；实现可另存 `total_hits` 字段。
- **禁止**把 $\sum_u \mathrm{hits}_u(K)/\sum_u \lvert P_u\rvert$ 当作通用宏平均 Recall；仅在 $\lvert P_u\rvert$ 恒为 1 时二者数值相等。
- 与阶段五 `metrics.py::rank_user` 完全一致（`h / P`，宏平均）。

### 2.2 HitRate@K

$$
\mathrm{HitRate@K} = \frac{1}{N}\sum_{u\in U}\mathbf{1}[\mathrm{hits}_u(K)>0]
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | 前 K 位置至少命中一个正样本的用户数 |
| `denominator` | $N$ |
| `denominator_kind` | `users` |
| `users` | $N$ |
| `positives` | $\sum_{u\in U}\lvert P_u\rvert$ |
| `k` | 10 或 20 |

- 单正样本时与 Recall@K 数值恒等（仍需分别输出，避免误读为独立证据）。

### 2.3 Precision@K

阶段五未实现该指标，P3 新增定义：

$$
\mathrm{Precision@K} = \frac{\sum_{u\in U}\mathrm{hits}_u(K)}{N\times K} = \frac{1}{N}\sum_{u\in U}\frac{\mathrm{hits}_u(K)}{K}
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | $\sum_{u\in U}\mathrm{hits}_u(K)$（所有用户命中数之和，`total_hits`） |
| `denominator` | $N\times K$ |
| `denominator_kind` | `users_x_k` |
| `users` | $N$ |
| `k` | 10 或 20 |
| `positives` | $\sum_{u\in U}\lvert P_u\rvert$ |

- 宏平均与汇总口径等价：$\frac{1}{N}\sum_u \frac{\mathrm{hits}_u(K)}{K}=\frac{\sum_u \mathrm{hits}_u(K)}{N\times K}$。
- 若需保存逐用户精确率之和 $\sum_u \mathrm{hits}_u(K)/K$，使用单独字段 `sum_user_precision`（数值等于 `numerator / K`），**不得**占用 `numerator`。
- 短列表处理：若 $\lvert C_u\rvert=m_u<K$，模型只返回 $m_u$ 条，缺失的 $K-m_u$ 个位置视为未命中，分母仍为 $K$（不因列表短而抬高精确率）；同时报告短列表用户数。
- 单正样本时 `Precision@K = HitRate@K / K`（数值关系，仅用于自检，不替代分别报告）。
- 由于阶段五未保存 Precision，P3 与阶段五基线比较时必须在相同候选/相同用户上以同一公式重算基线 Precision，不得引用不存在的旧值。

### 2.4 NDCG@K

二元相关性，折损函数 $\frac{1}{\log_2(i+1)}$（1-based 名次 $i$）：

$$
\mathrm{DCG}_u@K = \sum_{i=1}^{\min(K,\lvert \pi_u\rvert)} \frac{\mathbf{1}[\pi_u(i)\in P_u]}{\log_2(i+1)}
$$

$$
\mathrm{IDCG}_u@K = \sum_{i=1}^{\min(\lvert P_u\rvert,K)} \frac{1}{\log_2(i+1)}
$$

$$
\mathrm{NDCG@K} = \frac{1}{N}\sum_{u\in U}\frac{\mathrm{DCG}_u@K}{\mathrm{IDCG}_u@K}
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | $\sum_{u\in U}\mathrm{NDCG}_u@K$（逐用户 NDCG 之和） |
| `denominator` | $N$ |
| `denominator_kind` | `users` |
| `users` | $N$ |
| `positives` | $\sum_{u\in U}\lvert P_u\rvert$ |
| `k` | 10 或 20 |

- 与阶段五 `rank_user` 一致：阶段五用 0-based 索引 `1/log2(i+2)`，与上式 1-based `1/log2(i+1)` 等价；`IDCG` 取前 $\min(P,k)$ 个理想位置。
- 单正样本时：命中名次 $r\le K$ 则 $\mathrm{NDCG}_u@K=1/\log_2(r+1)$，否则 0。
- 短列表（$m_u<K$）时 $\lvert \pi_u\rvert=m_u$，公式自然只对已有位置求和；$P=1$ 时 IDCG=1，不因短列表改变。

### 2.5 MRR@K（补充，沿用阶段五）

$$
\mathrm{MRR@K} = \frac{1}{N}\sum_{u\in U}
\begin{cases}
1/r_u, & \text{若首个命中名次 } r_u \le K \\
0, & \text{否则}
\end{cases}
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | $\sum_{u\in U}\mathrm{RR}_u@K$（逐用户倒数排名之和） |
| `denominator` | $N$ |
| `denominator_kind` | `users` |
| `users` | $N$ |
| `positives` | $\sum_{u\in U}\lvert P_u\rvert$ |
| `k` | 10 或 20 |

- 与阶段五 `rank_user` 一致，保留用于与阶段五表格衔接。

---

## 3. 补充指标

阶段五**未实现** Catalog Coverage、Intra-list Diversity、Novelty；以下为 P3 新增定义，只能与 P3 同口径结果比较，不得与阶段五已保存数字直接对比。P3 若需与基线比较，须在相同用户集合与候选集合上按同一实现重算基线值。

### 3.1 Catalog Coverage@K

$$
\mathrm{CatalogCoverage@K} = \frac{\left\lvert\bigcup_{u\in U}\{\pi_u(1),\dots,\pi_u(L_u)\}\right\rvert}{\lvert \mathcal{C}\rvert}
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | 评估用户 Top-K 列表并集中不同图书数 |
| `denominator` | 候选目录大小 $\lvert\mathcal{C}\rvert$ |
| `denominator_kind` | `catalog_size` |
| `users` | $N$（参与并集计算的用户数） |

分母按实验固定并在报告中注明：

| 实验 / 协议 | 目录大小 $\lvert\mathcal{C}\rvert$ | 说明 |
|---|---:|---|
| E1-A（固定 100 内语义子集） | 149,734 | 阶段四图书全集；另报告“被评估候选并集大小”作为参考字段 `evaluated_candidate_union_size`，但主分母固定为 149,734 |
| E1-B / E3（固定 100 候选） | 149,734 | 阶段四图书全集 |
| E2（全语义目录） | 36,044 | P1 有语义向量图书全集 |

- 不同 $\lvert\mathcal{C}\rvert$ 下的覆盖率不可直接比较。

### 3.2 Intra-list Diversity@K

对用户 $u$ 的推荐列表前 $L_u$ 本图书，取其 P1 L2 归一化语义向量 $v_b\in\mathbb{R}^{384}$；仅使用**有 P1 向量**的推荐图书集合 $S_u$（大小 $n_u$）。若 $n_u<2$，该用户不可计算，不计入分母并单独计数。

$$
\mathrm{Diversity}_u@K = 1 - \frac{2}{n_u(n_u-1)}\sum_{\substack{b,b'\in S_u\\ b<b'}} \cos(v_b, v_{b'}),\qquad
\cos(v_b,v_{b'}) = \mathrm{clip}(v_b^\top v_{b'}, -1, 1)
$$

$$
\mathrm{IntraListDiversity@K} = \frac{1}{\lvert U_{\text{computable}}\rvert}\sum_{u\in U_{\text{computable}}}\mathrm{Diversity}_u@K
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | $\sum_u \mathrm{Diversity}_u@K$（可计算用户的列表多样性之和） |
| `denominator` | 可计算用户数 $\lvert U_{\text{computable}}\rvert$ |
| `denominator_kind` | `computable_users` |
| `total_users` | 参与该口径的全部用户数 |
| `not_computable_users` | $n_u<2$ 的用户数 |
| `n_u_min` / `n_u_median` / `n_u_mean` / `n_u_max` | 可计算用户的 $n_u$ 分布 |

- **$n_u$ 分布强制输出**：所有 Diversity 结果都必须输出 $n_u$ 的 min、median、mean、max 以及 `not_computable_users`（S4）。
- E2 中所有推荐图书都有 P1 向量，$n_u=20$ 恒成立；E1-A 的 $L_u=\min(20,m_u)$，$m_u<20$ 时 $n_u$ 小于 20，必须按 `m<20` / `m≥20` 分组报告；E1-B / E3 固定 100 中若推荐列表混入无语义图书，按上式仅取有向量图书计算，并报告 $n_u$ 分布；E3 fallback-only / cold 的列表来自 Popularity，**可能包含有 P1 向量的图书**，必须按实际 $n_u$ 计算，不能预设 $n_u=0$ 或全部可计算。
- 值域：余弦相似度 $\in[-1,1]$ ⇒ 两两均值 $\in[-1,1]$ ⇒ $1-\text{均值}\in[0,2]$；0 表示列表内图书语义完全相同，2 表示两两余弦均为 -1（实际文本向量通常接近 0～1 区间）。
- 该指标衡量列表内部语义多样性（越大越多样），不是准确性指标；只作补充描述；不同列表长度的 Diversity 均值不可直接比较。

### 3.3 Novelty@K

基于训练集正样本热度（只用 `train_positive.csv`，rating ≥ 8）：

- $c_b$：图书 $b$ 在 213,559 条训练正样本中的出现次数；$c_b=0$ 表示训练集无正向交互（含冷图书、阶段四集合外图书）。
- **平滑热度权重**（全 P3 统一固定分母，不随实验目录变化，便于跨实验比较）：

$$
w_b = \frac{c_b + 1}{N_{\text{pos}} + \lvert\mathcal{B}_{\text{stage4}}\rvert}
= \frac{c_b + 1}{213{,}559 + 149{,}734}
= \frac{c_b + 1}{363{,}293}
$$

  **命名与数学说明**：$w_b$ 称为“平滑热度权重”，**不得称为严格概率分布**。在 E2 的 36,044 语义目录上，2,509 本阶段四外图书也获得 $1/363{,}293$，目录内权重总和为 1.0069，不是严格归一化分布；保留固定分母 363,293 是为了跨实验可比。

- 用户新颖性（对实际返回列表长度 $L_u$ 求平均；短列表不补造）：

$$
\mathrm{Novelty}_u@K = \frac{1}{L_u}\sum_{b\in\pi_u(1..L_u)} -\log_2 w_b
$$

$$
\mathrm{Novelty@K} = \frac{1}{N}\sum_{u\in U}\mathrm{Novelty}_u@K
$$

| 字段 | 取值 |
|---|---|
| `value` | `numerator / denominator` |
| `numerator` | $\sum_{u\in U}\mathrm{Novelty}_u@K$（逐用户新颖性之和） |
| `denominator` | $N$ |
| `denominator_kind` | `users` |
| `users` | $N$ |
| `items_total` | 参与计算的全部推荐条目数 |

- 数值越大表示推荐越不热门/越新颖；P3 报告中须注明该公式为 P3 新定义（阶段五无此指标）。
- 若推荐图书为阶段四集合外 2,509 本，$c_b=0$，$w_b=1/363{,}293$，新颖性贡献最高（$\log_2 363{,}293 \approx 18.47$）。

---

## 4. 与阶段五实现的逐项对照

| 指标 | 阶段五实现 | P3 定义 | 是否一致 | 备注 |
|---|---|---|---|---|
| Recall@K | `metrics.py::rank_user`：hits/P，宏平均 | 同左（宏平均，numerator=sum(hits/P)，denominator=N） | **一致** | 可直接比较（同用户/候选口径下） |
| HitRate@K | 前 K 命中任一正样本记 1 | 同左 | **一致** | 单正样本时等于 Recall |
| NDCG@K | 二元相关性，`1/log2(i+2)`，IDCG 前 min(P,k) | 同左（1-based 写法等价） | **一致** | 可直接比较 |
| MRR@K | 首个命中名次倒数，未命中 0 | 同左 | **一致** | 可直接比较 |
| Precision@K | **未实现** | `sum(hits)/(N×K)`，短列表分母仍 K | **新增** | 不可与阶段五旧值比较；需同口径重算基线 |
| Catalog Coverage@K | **未实现** | 并集书目数/固定目录大小 | **新增** | 分母按实验固定并披露 |
| Intra-list Diversity@K | **未实现** | 1 − 平均两两余弦（仅 P1 向量图书），输出 $n_u$ 分布 | **新增** | 仅补充描述 |
| Novelty@K | **未实现** | 平均 `-log2 w_b`，平滑热度权重分母固定 363,293 | **新增** | 仅补充描述 |
| 排序同分规则 | `book_index` 升序（`lexsort`） | 语义（E1/E3 实时打分）：`bx_book_id` 升序；E2：保留 P2 已保存顺序；基线：`book_index` 升序 | **不同** | 已披露；并列敏感处做敏感性检查 |
| 分数范围 | Popularity 计数、LightGCN 点积无界 | 语义余弦先 `clip(-1,1)`；E2 仅校验/敏感性，不重排 | **不同** | clip 不改变 E2 已保存顺序；E1/E3 实时排序时按 clip 后分数与同分规则 |
| 冷实体处理 | 图外图书常数 0 分；冷用户单独统计 | 无语义候选不评分（E1-A 排除出语义子集 / E1-B 尾部 / E3 Popularity 回退）；无画像用户按原因排除或 E3 回退 | **不同** | 必须分口径报告 |
| 候选协议 | 1 正 + 99 负 = 100 候选 | E1/E3 复用同一固定 100；E2 全语义目录 36,044 | **部分一致** | E2 不可与阶段五固定候选指标直接比较 |
| 用户集合 | 全体 warm（测试 5,138 / 验证 5,142），cold 单独 | E1-A/E2 仅 `evaluable`（测试 3,392 / 验证 3,414）；E3 全部 warm；cold 单独 | **部分一致** | 子集指标不得直接对比全体指标 |

---

## 5. 分子、分母与用户数报告规范

每个结果对象必须包含（缺一不可）：

```json
{
  "metric": "Precision@20",
  "value": null,
  "numerator": null,
  "denominator": null,
  "denominator_kind": "users_x_k",
  "users": null,
  "positives": null,
  "k": 20,
  "notes": "placeholder; P3 not yet run"
}
```

各指标 `numerator / denominator` 统一口径如下（所有指标恒满足 `value == numerator / denominator`）：

| 指标 | `numerator` | `denominator` | `denominator_kind` | 附加字段 |
|---|---|---|---|---|
| Recall@K | $\sum_u \mathrm{hits}_u(K)/\lvert P_u\rvert$ | $N$ | `users` | `users`, `positives`, `total_hits`, `k` |
| HitRate@K | 命中用户数 | $N$ | `users` | `users`, `positives`, `k` |
| Precision@K | $\sum_u \mathrm{hits}_u(K)$（总命中数） | $N\times K$ | `users_x_k` | `users`, `positives`, `k`, 可选 `sum_user_precision` |
| NDCG@K | $\sum_u \mathrm{NDCG}_u@K$ | $N$ | `users` | `users`, `positives`, `k` |
| MRR@K | $\sum_u \mathrm{RR}_u@K$ | $N$ | `users` | `users`, `positives`, `k` |
| CatalogCoverage@K | 并集不同图书数 | 目录大小 $\lvert\mathcal{C}\rvert$ | `catalog_size` | `users`, `k`, 可选 `evaluated_candidate_union_size` |
| IntraListDiversity@K | 可计算用户多样性之和 | 可计算用户数 | `computable_users` | `total_users`, `not_computable_users`, `n_u_min/median/mean/max` |
| Novelty@K | 逐用户新颖性之和 | $N$ | `users` | `users`, `items_total`, `k` |

补充规定：

- 每个指标同时给出可评估用户数与按原因排除人数；子集表必须能加总回该划分候选用户总数（验证 5,197 / 测试 5,200，2026-12-28 快照，运行时核对）。
- 排序指标与 Coverage 取值应在 $[0,1]$；Diversity 取值应在 $[0,2]$；Novelty 为非负实数。
- 独立校验必须用逐用户 CSV 重算 `numerator`、`denominator` 与 `value`，并核对 `value == numerator / denominator`。

---

## 6. 边界情形与示例（合成示例，非实验结果）

1. **短列表**：某用户语义候选 $m=12$，K=20，目标命中第 1 名：
   - Recall@10 = 1/1 = 1.0；Recall@20 = 1.0；HitRate@10 = HitRate@20 = 1.0；
   - NDCG@10 = 1/log2(2) = 1.0；NDCG@20 = 1.0（IDCG=1）；
   - Precision@10 = 1/10 = 0.1；Precision@20 = 1/20 = 0.05（缺失 8 个位置按未命中，分母仍为 20）；
   - 该用户计入“短列表用户”统计；若 $m=12$，Recall@20 的 1.0 属于构造必然值，不表示排序能力。
2. **未命中**：目标不在 Top-K：所有排序指标为 0（NDCG=0，MRR=0，Recall=HR=Precision=0）。
3. **clip 并列（E1/E3 实时打分）**：两本语义候选原始分数 1.0000005 与 1.0000001，clip 后均为 1.0；按 `bx_book_id` 升序决定先后，不再按原始浮点差值排序；该并列变化计入“clip 并列影响用户数”（运行时统计）。
4. **E2 已保存顺序**：P2 Top-20 的分数在内存中 `clip(-1,1)` 仅用于校验与敏感性统计；即使出现并列 1.0，主结果仍使用 P2 已保存顺序，不重排、不生成替代文件。
5. **单正样本恒等式自检**：对每个用户与 K，必须满足 `HitRate@K == Recall@K`、`Precision@K == HitRate@K / K`、`NDCG@K == HitRate@K * 1/log2(rank+1)`（命中时）；用于实现自检，不替代分别输出。

---

## 7. 禁止事项

- 不得把 E1-A / E1-B / E2 的子集或全目录指标与阶段五全体 warm 指标直接排名。
- 不得把无语义候选当作相似度 0 参与语义排序（E1-B 未评分尾部、E3 Popularity 回退均须显式标注协议）。
- 不得把 E3 回退策略结果称为“纯语义模型结果”。
- 不得在评估中修改阶段五固定候选集或重新采样负样本。
- 不得对 E2 已保存的 P2 Top-20 因 clip 并列而重排或生成替代推荐文件。
- 不得把 S5（`m<20`）的 Recall@20 / HitRate@20 / Precision@20 机械必然值解释为模型排序能力。
- 不得把 P3 新指标与阶段五未计算的旧值比较。
- 不得把 Novelty 的平滑热度权重 $w_b$ 称为严格概率分布。
- 不得根据测试集指标修改本文件中的任何定义。
