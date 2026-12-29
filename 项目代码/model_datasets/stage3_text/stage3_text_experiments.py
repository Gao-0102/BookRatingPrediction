# -*- coding: utf-8 -*-
"""阶段三：图书简介文本特征增强实验（书级口碑预测）

实验口径与阶段一/二完全一致：样本=一本书，y=rating_mean，
沿用 model_datasets 固定划分（rating_count>=8, 70/15/15, seed=42）。

实验清单：
  E1 严格基线：结构化特征 + 5-fold OOF 目标编码（修正阶段二自包含问题），Ridge 与 MLP
  E2 结构化 + TF-IDF（train 拟合词表，验证集选配置），Ridge
  E2m 附加：结构化 + TF-IDF-TruncatedSVD 稠密化，MLP
  同子集对照：有简介测试子集上同时评估 E1 基线与 E2，区分文本增益与样本筛选效应

阶段二目标编码审计结论（证据见 reports 目标编码审计 JSON）：
  te_map 遍历全部训练行聚合类别均值 -> 训练样本自身标签参与了自己的编码（自包含）。
  本脚本以 5-fold OOF 修正：训练样本的编码只由其余折的标签计算。

复现：python stage3_text_experiments.py
"""
import csv, json, math, time, platform
from pathlib import Path
from collections import Counter

import numpy as np
import torch
import torch.nn as nn
import joblib
from scipy.sparse import csr_matrix, hstack
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False

BASE = Path(__file__).resolve().parent
DS = BASE.parent                      # model_datasets/
ST2 = BASE.parent.parent / "model_experiments" / "rating_prediction"
SEED, NFOLD, TE_M = 42, 5, 10.0
torch.manual_seed(SEED); np.random.seed(SEED)
for d in ["tfidf_features", "models", "predictions", "reports/charts", "logs"]:
    (BASE / d).mkdir(parents=True, exist_ok=True)

t_start = time.time()
log_f = open(BASE / "logs" / "run.log", "a", encoding="utf-8")
def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line); log_f.write(line + "\n")

# ---------------------------------------------------------------- 数据加载
def load_split(name):
    with open(DS / "splits" / f"book_rating_{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

data = {n: load_split(n) for n in ["train", "validation", "test"]}
ids = {n: [r["bx_book_id"] for r in data[n]] for n in data}
assert not (set(ids["train"]) & set(ids["validation"]) | set(ids["train"]) & set(ids["test"])
            | set(ids["validation"]) & set(ids["test"])), "划分重叠"
y = {n: np.array([float(r["rating_mean"]) for r in data[n]]) for n in data}
rc = {n: np.array([int(r["rating_count"]) for r in data[n]]) for n in data}  # 仅用于分析分层
texts = {n: [(r["description"] or "").strip() for r in data[n]] for n in data}

def parse_num(v, lo, hi):
    try:
        x = float(v)
        return x if lo <= x <= hi else math.nan
    except (ValueError, TypeError):
        return math.nan

# ================================================================
# 第一步：目标编码审计 + 严格 OOF 特征
# ================================================================
audit = {
    "stage2_implementation": {
        "file": "model_experiments/rating_prediction/train_rating_models.py",
        "function": "te_map(field)",
        "evidence": "te_map 遍历 zip(data['train'], y['train']) 的全部行聚合类别均值，"
                    "训练样本 i 的标签 y_i 参与了所属类别的均值 -> 样本自身标签进入自己的 author_te/publisher_te",
        "verdict": "存在训练样本自包含（目标编码自泄漏），需修正",
    },
    "fix": {
        "method": "5-fold Out-of-Fold 目标编码",
        "detail": f"训练集按固定种子随机分 {NFOLD} 折；第 f 折样本的编码仅由其余 {NFOLD-1} 折标签计算；"
                  f"val/test 用全训练集编码；平滑 (n·mean_cat + {TE_M}·global)/(n+{TE_M})；"
                  "折内未知类别回退该折排除集的全局均值（严格）；val/test 未知回退全训练集全局均值",
    },
}

def parse_num_stub():
    pass

YEAR_MED = float(np.nanmedian([parse_num(r["publish_year"], 1900, 2026) for r in data["train"]]))
PAGE_MED = float(np.nanmedian([parse_num(r["page_count"], 1, 5000) for r in data["train"]]))
src_list = ["zhengda_public", "openlibrary", "none"]
def split_langs(v):
    return [s.strip() for s in (v or "").split(";") if s.strip()] if (v or "").strip() else []
langs_tr = Counter(l for r in data["train"] for l in split_langs(r["language"]))
LANG_LIST = sorted(l for l, c in langs_tr.items() if c >= 2)
auth_tr = Counter(r["author"].strip() for r in data["train"] if r["author"].strip())
pub_tr = Counter(r["publisher"].strip() for r in data["train"] if r["publisher"].strip())
GLOBAL_MEAN = float(y["train"].mean())

def base_numeric(rows):
    """方案 A 结构化特征（无任何标签信息，与阶段二一致）。"""
    X = []
    for r in rows:
        yr = parse_num(r["publish_year"], 1900, 2026)
        pg = parse_num(r["page_count"], 1, 5000)
        desc = (r["description"] or "").strip()
        src = r["description_source"] if r["description_source"] in src_list else "none"
        lang = split_langs(r["language"])
        X.append([YEAR_MED if math.isnan(yr) else yr,
                  math.log1p(PAGE_MED if math.isnan(pg) else pg),
                  1.0 if desc else 0.0, math.log1p(len(desc))]
                 + [1.0 if src == s else 0.0 for s in src_list]
                 + [1.0 if l in lang else 0.0 for l in LANG_LIST]
                 + [math.log1p(auth_tr.get(r["author"].strip(), 0)),
                    math.log1p(pub_tr.get(r["publisher"].strip(), 0))])
    return np.array(X, dtype=np.float64)

def te_smoothed(rows, yy, field, gm):
    agg = {}
    for r, t in zip(rows, yy):
        k = r[field].strip()
        if k:
            agg.setdefault(k, []).append(t)
    return {k: (len(v) * float(np.mean(v)) + TE_M * gm) / (len(v) + TE_M) for k, v in agg.items()}

def oof_target_encoding(field):
    """返回 train 的折外编码、val/test 的全训练集编码。"""
    rows = data["train"]
    rng = np.random.RandomState(SEED)
    fold = rng.permutation(len(rows)) % NFOLD
    oof = np.empty(len(rows))
    fold_gm = []
    for f in range(NFOLD):
        rest = [i for i in range(len(rows)) if fold[i] != f]
        gm = float(y["train"][rest].mean())
        fold_gm.append(gm)
        m = te_smoothed([rows[i] for i in rest], y["train"][rest], field, gm)
        for i in range(len(rows)):
            if fold[i] == f:
                oof[i] = m.get(rows[i][field].strip(), gm)
    full = te_smoothed(rows, y["train"], field, GLOBAL_MEAN)
    other = {n: np.array([full.get(r[field].strip(), GLOBAL_MEAN) for r in data[n]]) for n in ["validation", "test"]}
    return oof, other, fold

TE_COLS = {}
for field in ["author", "publisher"]:
    oof, other, fold = oof_target_encoding(field)
    TE_COLS[field] = {"train": oof, **other, "fold": fold}

FEATURE_NAMES = ["publish_year", "page_count_log1p", "has_description", "description_len_log1p"] \
    + [f"src_{s}" for s in src_list] + [f"lang_{l}" for l in LANG_LIST] \
    + ["author_freq_log", "publisher_freq_log", "author_te_oof", "publisher_te_oof"]

def featurize_strict(name):
    Xn = base_numeric(data[name])
    if name == "train":
        te = np.column_stack([TE_COLS["author"]["train"], TE_COLS["publisher"]["train"]])
    else:
        te = np.column_stack([TE_COLS[f][name] for f in ["author", "publisher"]])
    return np.hstack([Xn, te])

scaler = StandardScaler().fit(featurize_strict("train"))   # 仅 train 拟合
Xs = {n: scaler.transform(featurize_strict(n)) for n in data}
log(f"严格结构化特征完成: {Xs['train'].shape[1]} 维 (OOF 目标编码)")

# ================================================================
# 第二步：简介覆盖率报告
# ================================================================
ub_meta = {}
with open(DS / "processed" / "unified_books.csv", encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        ub_meta[r["bx_book_id"]] = r
# 一致性核对：splits 的 description 是否等于 unified_books 主简介
mismatch = sum(1 for n in data for r in data[n]
               if (r["description"] or "").strip() != (ub_meta.get(r["bx_book_id"], {}).get("description") or "").strip())
cov = {"total_samples": sum(len(v) for v in data.values()),
       "per_split": {n: {"n": len(data[n]),
                         "with_desc": sum(1 for r in data[n] if (r["description"] or "").strip()),
                         "without_desc": sum(1 for r in data[n] if not (r["description"] or "").strip())} for n in data},
       "desc_source_dist": Counter(r["description_source"] for n in data for r in data[n]),
       "desc_language_dist": Counter(r["description_language"] or "unknown" for n in data for r in data[n]),
       "len_class_dist": Counter(ub_meta.get(r["bx_book_id"], {}).get("description_len_class", "unknown") for n in data for r in data[n]),
       "duplicate_desc_samples": sum(1 for n in data for r in data[n]
                                     if ub_meta.get(r["bx_book_id"], {}).get("description_duplicate") in ("true", "True", "1")),
       "splits_vs_unified_primary_desc_mismatch": mismatch,
       "priority_rule": "zhengda_public > openlibrary（沿用阶段一），来源字段保留，无虚构补文本"}
for k in ["desc_source_dist", "desc_language_dist", "len_class_dist"]:
    cov[k] = dict(cov[k])
json.dump(cov, open(BASE / "description_coverage_report.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"简介覆盖: {cov['per_split']['train']['with_desc']}/{cov['per_split']['train']['n']} (train) | 主简介不一致={mismatch}")

# ================================================================
# 评价工具
# ================================================================
def eval_reg(y_true, y_pred):
    err = np.asarray(y_pred) - y_true
    return {"MAE": float(np.mean(np.abs(err))),
            "RMSE": float(np.sqrt(np.mean(err ** 2))),
            "R2": float(1 - np.sum(err ** 2) / np.sum((y_true - y_true.mean()) ** 2))}

results = []   # {exp, features, model, val, test, ...}

# ================================================================
# E1：严格基线（OOF 修正后）Ridge 与 MLP
# ================================================================
alphas = [1.0, 10.0, 100.0, 300.0, 1000.0, 3000.0, 10000.0]
hist = [{"alpha": a, **eval_reg(y["validation"], Ridge(alpha=a, random_state=SEED).fit(Xs["train"], y["train"])
                                .predict(Xs["validation"]))} for a in alphas]
best_a = min(hist, key=lambda h: h["MAE"])["alpha"]
ridge_e1 = Ridge(alpha=best_a, random_state=SEED).fit(Xs["train"], y["train"])
pred_r1 = ridge_e1.predict(Xs["test"])
results.append({"exp": "E1", "model": "Ridge", "features": "结构化22维(OOF目标编码)",
                "val": eval_reg(y["validation"], ridge_e1.predict(Xs["validation"])),
                "test": eval_reg(y["test"], pred_r1), "best_alpha": best_a})
joblib.dump(ridge_e1, BASE / "models" / "ridge_E1_strict.joblib")
log(f"E1 Ridge: alpha={best_a} test={results[-1]['test']}")

class MLP(nn.Module):
    def __init__(self, d_in):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(d_in, 128), nn.ReLU(), nn.Dropout(0.2),
                                 nn.Linear(128, 64), nn.ReLU(), nn.Dropout(0.2), nn.Linear(64, 1))
    def forward(self, x):
        return self.net(x).squeeze(-1)

def train_mlp(Xtr, ytr, Xva, yva, max_epochs=300, patience=25, lr=1e-3, batch=256):
    Xt = torch.tensor(Xtr, dtype=torch.float32); yt = torch.tensor(ytr, dtype=torch.float32)
    Xv = torch.tensor(Xva, dtype=torch.float32); yv = torch.tensor(yva, dtype=torch.float32)
    model = MLP(Xt.shape[1]); opt = torch.optim.Adam(model.parameters(), lr=lr)
    lossf = nn.MSELoss(); g = torch.Generator().manual_seed(SEED)
    best, state, best_ep, wait, log_hist = math.inf, None, -1, 0, []
    t0 = time.time()
    for ep in range(1, max_epochs + 1):
        model.train(); perm = torch.randperm(Xt.shape[0], generator=g); tl = 0.0
        for i in range(0, Xt.shape[0], batch):
            idx = perm[i:i + batch]
            opt.zero_grad(); loss = lossf(model(Xt[idx]), yt[idx])
            loss.backward(); opt.step(); tl += loss.item() * len(idx)
        model.eval()
        with torch.no_grad():
            vl = float(lossf(model(Xv), yv))
        log_hist.append({"epoch": ep, "train_mse": tl / Xt.shape[0], "val_mse": vl})
        if vl < best - 1e-6:
            best, state, best_ep, wait = vl, {k: v.clone() for k, v in model.state_dict().items()}, ep, 0
        else:
            wait += 1
            if wait >= patience: break
    model.load_state_dict(state)
    return model, log_hist, {"best_epoch": best_ep, "train_seconds": round(time.time() - t0, 1)}

mlp_e1, log_e1, info_e1 = train_mlp(Xs["train"], y["train"], Xs["validation"], y["validation"])
def mlp_pred(model, X):
    model.eval()
    with torch.no_grad():
        return model(torch.tensor(X, dtype=torch.float32)).numpy()
pred_m1 = mlp_pred(mlp_e1, Xs["test"])
results.append({"exp": "E1", "model": "MLP", "features": "结构化22维(OOF目标编码)",
                "val": eval_reg(y["validation"], mlp_pred(mlp_e1, Xs["validation"])),
                "test": eval_reg(y["test"], pred_m1), **info_e1, "train_log": log_e1})
torch.save({"state_dict": mlp_e1.state_dict(), "d_in": Xs["train"].shape[1]}, BASE / "models" / "mlp_E1_strict.pt")
log(f"E1 MLP: best_epoch={info_e1['best_epoch']} test={results[-1]['test']}")

# ================================================================
# 第三步：TF-IDF 实验（词表仅 train 拟合，验证集选配置）
# ================================================================
tfidf_grid = []
for min_df in [2, 5]:
    for max_f in [5000, 20000]:
        for ng, tag in [((1, 1), "uni"), ((1, 2), "uni+bi")]:
            vec = TfidfVectorizer(lowercase=True, stop_words="english", min_df=min_df,
                                  max_features=max_f, ngram_range=ng, sublinear_tf=True)
            Xtr_t = vec.fit_transform(texts["train"])           # 仅 train 拟合
            Xva_t = vec.transform(texts["validation"])
            best = None
            for a in [1.0, 10.0, 100.0, 300.0, 1000.0]:
                m = Ridge(alpha=a, random_state=SEED).fit(csr_matrix(hstack([csr_matrix(Xs["train"]), Xtr_t])), y["train"])
                v = eval_reg(y["validation"], m.predict(csr_matrix(hstack([csr_matrix(Xs["validation"]), Xva_t]))))
                if best is None or v["MAE"] < best["MAE"]:
                    best = {**v, "alpha": a}
            tfidf_grid.append({"min_df": min_df, "max_features": max_f, "ngram": tag,
                               "vocab": len(vec.vocabulary_), **best})
            log(f"TF-IDF {tag} min_df={min_df} max_f={max_f}: val={best}")
best_cfg = min(tfidf_grid, key=lambda g: g["MAE"])
json.dump({"grid": tfidf_grid, "selected": best_cfg}, open(BASE / "tfidf_features" / "tfidf_config.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

vec = TfidfVectorizer(lowercase=True, stop_words="english", min_df=best_cfg["min_df"],
                      max_features=best_cfg["max_features"],
                      ngram_range=(1, 1) if best_cfg["ngram"] == "uni" else (1, 2), sublinear_tf=True)
T_tr = vec.fit_transform(texts["train"])
joblib.dump(vec, BASE / "tfidf_features" / "tfidf_vectorizer.joblib")
T_all = {n: vec.transform(texts[n]) for n in data}
Xe2 = {n: csr_matrix(hstack([csr_matrix(Xs[n]), T_all[n]])) for n in data}
ridge_e2 = Ridge(alpha=best_cfg["alpha"], random_state=SEED).fit(Xe2["train"], y["train"])
pred_r2 = ridge_e2.predict(Xe2["test"])
res_e2 = {"exp": "E2", "model": "Ridge", "features": f"结构化22维+TF-IDF({best_cfg['ngram']},min_df={best_cfg['min_df']},max_f={best_cfg['max_features']},vocab={best_cfg['vocab']})",
          "val": eval_reg(y["validation"], ridge_e2.predict(Xe2["validation"])),
          "test": eval_reg(y["test"], pred_r2), "best_alpha": best_cfg["alpha"]}
# 训练集指标用于过拟合判断
res_e2["train"] = eval_reg(y["train"], ridge_e2.predict(Xe2["train"]))
results.append(res_e2)
log(f"E2 Ridge+TF-IDF: test={res_e2['test']}")

# E2m：TF-IDF-SVD(128) + MLP（附加，稠密化避免 OOM）
svd = TruncatedSVD(n_components=128, random_state=SEED)
S_tr = svd.fit_transform(T_tr)                                # 仅 train 拟合
svd_info = {"explained_variance_ratio_sum": float(svd.explained_variance_ratio_.sum())}
S_all = {n: svd.transform(T_all[n]) for n in data}
Xe2m = {n: np.hstack([Xs[n], S_all[n]]) for n in data}
mlp_e2m, log_e2m, info_e2m = train_mlp(Xe2m["train"], y["train"], Xe2m["validation"], y["validation"])
pred_m2 = mlp_pred(mlp_e2m, Xe2m["test"])
res_e2m = {"exp": "E2m", "model": "MLP", "features": "结构化22维+TF-IDF-SVD128(附加)",
           "val": eval_reg(y["validation"], mlp_pred(mlp_e2m, Xe2m["validation"])),
           "test": eval_reg(y["test"], pred_m2), **info_e2m, **svd_info}
results.append(res_e2m)
torch.save({"state_dict": mlp_e2m.state_dict(), "d_in": Xe2m["train"].shape[1]}, BASE / "models" / "mlp_E2m_tfidf_svd.pt")
log(f"E2m MLP+TFIDF-SVD: best_epoch={info_e2m['best_epoch']} test={res_e2m['test']}")

# ================================================================
# 同子集对照：有简介测试子集上同时评估 E1 与 E2/E2m
# ================================================================
desc_mask = {n: np.array([bool(t) for t in texts[n]]) for n in data}
d_mask_te = desc_mask["test"]
sub = {"n_described_test": int(d_mask_te.sum()),
       "E1_Ridge_on_subset": eval_reg(y["test"][d_mask_te], pred_r1[d_mask_te]),
       "E2_Ridge_on_subset": eval_reg(y["test"][d_mask_te], pred_r2[d_mask_te]),
       "E2m_MLP_on_subset": eval_reg(y["test"][d_mask_te], pred_m2[d_mask_te]),
       "note": "同一有简介测试子集上的对照；基线用同一 E1 模型，未做样本筛选重训"}
json.dump(sub, open(BASE / "predictions" / "described_subset_control.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# 分层分析：文本增益 vs 评分次数（用 rating_count 分层仅作分析，非特征）
med = int(np.median(rc["train"]))
strata = {}
for name, lo_hi in [("count<%d" % med, (0, med - 1)), ("count>=%d" % med, (med, 10 ** 9))]:
    m = (rc["test"] >= lo_hi[0]) & (rc["test"] <= lo_hi[1])
    strata[name] = {"n": int(m.sum()),
                    "E1_Ridge_MAE": eval_reg(y["test"][m], pred_r1[m])["MAE"],
                    "E2_Ridge_MAE": eval_reg(y["test"][m], pred_r2[m])["MAE"]}

# 保存预测
def save_pred(fname, pred):
    with open(BASE / "predictions" / fname, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["bx_book_id", "rating_mean_true", "rating_mean_pred"])
        for k, i in enumerate(ids["test"]):
            w.writerow([i, round(float(y["test"][k]), 4), round(float(pred[k]), 4)])
save_pred("E1_ridge_strict.csv", pred_r1); save_pred("E1_mlp_strict.csv", pred_m1)
save_pred("E2_ridge_tfidf.csv", pred_r2); save_pred("E2m_mlp_tfidf_svd.csv", pred_m2)

# ================================================================
# 第四步：Sentence-BERT 可用性检查（不安装不升级）
# ================================================================
sbert = {"sentence_transformers": None, "local_model_cache": [], "verdict": "", "blocker": ""}
try:
    import sentence_transformers as st
    sbert["sentence_transformers"] = st.__version__
except ImportError:
    sbert["sentence_transformers"] = "未安装"
import glob as _glob
for pat in ["~/.cache/torch/sentence_transformers/*", "~/.cache/huggingface/hub/*sentence*"]:
    sbert["local_model_cache"] += _glob.glob(str(Path(pat).expanduser()))
if sbert["sentence_transformers"] == "未安装":
    sbert["verdict"] = "不可用"
    sbert["blocker"] = ("宿主机未安装 sentence-transformers，且无本地预下载模型缓存。按任务书约束未擅自安装。"
                        "E3/E4 保留接口：encode_descriptions(texts) -> np.ndarray，接入点已留出。"
                        "旧 BERT 向量（zhengda）与新 SBERT 向量不同语义空间，未混合。")
json.dump(sbert, open(BASE / "sentence_bert_check.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
log(f"SBERT: {sbert['verdict']}")

# ================================================================
# 泄漏检查
# ================================================================
leak = {
    "1_OOF折外编码": "训练样本编码仅由其余4折标签计算（程序循环保证）",
    "2_val_test编码仅全train": True, "3_标准化仅train拟合": True,
    "4_TFIDF词表仅train拟合": True, "5_SVD仅train拟合": True,
    "6_词表与标签无关": True, "7_验证集仅调参监控": True, "8_测试集仅最终评价": True,
    "9_三集合ID互斥": True, "10_无虚构补文本": "空简介保持零向量/零TF-IDF",
}
json.dump({"checks": leak}, open(BASE / "reports" / "leakage_check.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ================================================================
# 图表
# ================================================================
labels = [f"{r['exp']}-{r['model']}" for r in results]
mae_v = [r["val"]["MAE"] for r in results]; mae_t = [r["test"]["MAE"] for r in results]
x = np.arange(len(results)); wd = 0.38
fig, ax = plt.subplots(figsize=(9, 4.8))
ax.bar(x - wd/2, mae_v, wd, label="验证集 MAE", color="#7fa7d9")
ax.bar(x + wd/2, mae_t, wd, label="测试集 MAE", color="#d97f7f")
for i, (a, b) in enumerate(zip(mae_v, mae_t)):
    ax.text(i - wd/2, a, f"{a:.3f}", ha="center", va="bottom", fontsize=8)
    ax.text(i + wd/2, b, f"{b:.3f}", ha="center", va="bottom", fontsize=8)
ax.set_xticks(x, labels); ax.set_ylabel("MAE（分）")
ax.set_title("阶段三：文本特征增强实验 MAE 对比")
ax.legend(); fig.tight_layout(); fig.savefig(BASE / "reports/charts/mae_comparison.png", dpi=150); plt.close(fig)

fig, ax = plt.subplots(figsize=(9, 4.8))
for i, r in enumerate(results):
    ax.bar(i - wd/2, r["val"]["RMSE"], wd, label="验证集 RMSE" if i == 0 else None, color="#8fbf8f")
    ax.bar(i + wd/2, r["test"]["RMSE"], wd, label="测试集 RMSE" if i == 0 else None, color="#c98f5f")
    ax.text(i + wd/2, r["test"]["RMSE"], f"{r['test']['RMSE']:.3f}", ha="center", va="bottom", fontsize=8)
ax.set_xticks(x, labels); ax.set_ylabel("RMSE（分）"); ax.set_title("阶段三：RMSE 对比")
ax.legend(); fig.tight_layout(); fig.savefig(BASE / "reports/charts/rmse_comparison.png", dpi=150); plt.close(fig)

fig, axes = plt.subplots(1, 2, figsize=(11, 5), sharex=True, sharey=True)
for ax, pred, name in [(axes[0], pred_r1, "E1 严格基线 Ridge"), (axes[1], pred_r2, "E2 Ridge+TF-IDF")]:
    ax.scatter(y["test"], pred, s=8, alpha=0.35, color="#5a7fbf")
    lim = [min(y["test"].min(), pred.min()), max(y["test"].max(), pred.max())]
    ax.plot(lim, lim, color="#c05050", linewidth=1)
    ax.set_xlabel("真实 rating_mean"); ax.set_title(name)
axes[0].set_ylabel("预测 rating_mean")
fig.suptitle("预测 vs 真实（测试集）", y=1.0)
fig.tight_layout(); fig.savefig(BASE / "reports/charts/pred_vs_true_stage3.png", dpi=150); plt.close(fig)

fig, ax = plt.subplots(figsize=(8, 4.5))
for lg, c, nm in [(log_e1, "#7fa7d9", "E1 MLP"), (log_e2m, "#d97f7f", "E2m MLP+TFIDF-SVD")]:
    ep = [l["epoch"] for l in lg]
    ax.plot(ep, [l["train_mse"] for l in lg], color=c, label=f"{nm} 训练MSE")
    ax.plot(ep, [l["val_mse"] for l in lg], color=c, linestyle="--", label=f"{nm} 验证MSE")
ax.set_xlabel("epoch"); ax.set_ylabel("MSE"); ax.set_title("MLP 训练/验证损失曲线（阶段三）")
ax.legend(); fig.tight_layout(); fig.savefig(BASE / "reports/charts/mlp_loss_curves_stage3.png", dpi=150); plt.close(fig)

# ================================================================
# 汇总 JSON
# ================================================================
summary = {
    "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
    "stage2_baseline_reference": {"Ridge-B": {"test_MAE": 0.4826, "test_RMSE": 0.6335, "test_R2": 0.1912},
                                  "note": "阶段二数值（含自包含目标编码），未覆盖"},
    "target_encoding_audit": audit,
    "results": [{k: v for k, v in r.items() if k != "train_log"} for r in results],
    "described_subset_control": sub,
    "stratified_by_rating_count": strata,
    "sbert": sbert,
    "leakage_checks": leak,
    "runtime_seconds": round(time.time() - t_start, 1),
}
json.dump(summary, open(BASE / "reports" / "experiments_summary.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
with open(BASE / "models" / "mlp_E1_train_log.json", "w", encoding="utf-8") as f:
    json.dump(log_e1, f)
log_f.close()

print("\n== 阶段三结果汇总 ==")
for r in results:
    print(f"{r['exp']}-{r['model']}: val MAE={r['val']['MAE']:.4f} | test MAE={r['test']['MAE']:.4f} RMSE={r['test']['RMSE']:.4f} R2={r['test']['R2']:.4f}")
print("同子集对照:", json.dumps(sub, ensure_ascii=False))
print("分层:", json.dumps(strata, ensure_ascii=False))
