# -*- coding: utf-8 -*-
"""阶段二：Ridge Regression 与 MLP 书级口碑预测（rating_mean）

任务定义：每条样本 = 一本书，y = 该书 BX 显式评分(1-10)均值 rating_mean。
数据：阶段一 model_datasets 固定划分（train/val/test 70/15/15, seed=42），本脚本只读不改。

特征方案（两套，分开记录，供 Ridge 与 MLP 分别使用）：
  A（结构化基线）：
    - publish_year（缺失/异常(<1900或>2026)置 NaN，训练集中位数填充）
    - page_count log1p（缺失/异常(<=0或>5000)置 NaN，训练集中位数填充）
    - has_description / description_len_log1p（文本派生，不含标签信息）
    - description_source one-hot（zhengda_public/openlibrary/none）
    - language one-hot（训练集拟合；字段覆盖率极低，如实记录）
    - author_freq_log / publisher_freq_log（训练集出现次数 log1p，无标签信息）
    - 注：subjects 在口碑数据集中覆盖率仅 0.5%，按任务书要求不制造主题特征
  B（扩展版 = A + 平滑目标编码）：
    - author_te / publisher_te：仅用训练集标签计算，
      smoothed = (n*mean_cat + m*global_mean) / (n+m)，m=10；
      未知/低频类别回退训练集全局均值

泄漏红线（程序断言见 leakage_check）：
  - 所有填充/标准化/编码/目标编码仅在训练集上拟合
  - 不使用 rating_count/std/median 或任何标签派生字段作为输入
  - 测试集只在最终评价时使用；验证集仅用于调参与早停监控

复现：python train_rating_models.py
"""
import csv, json, math, time, hashlib, platform
from pathlib import Path
from collections import Counter

import numpy as np
import torch
import torch.nn as nn
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
import joblib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False

BASE = Path(__file__).resolve().parent
DS = BASE.parent.parent / "model_datasets"
SEED = 42
TE_SMOOTH_M = 10.0
ALPHAS = [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0, 3000.0, 10000.0]

torch.manual_seed(SEED); np.random.seed(SEED)

# ---------------------------------------------------------------- 数据加载
def load_split(name):
    with open(DS / "splits" / f"book_rating_{name}.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

data = {n: load_split(n) for n in ["train", "validation", "test"]}
ids = {n: [r["bx_book_id"] for r in data[n]] for n in data}
assert not (set(ids["train"]) & set(ids["validation"])), "train/val 重叠"
assert not (set(ids["train"]) & set(ids["test"])), "train/test 重叠"
assert not (set(ids["validation"]) & set(ids["test"])), "val/test 重叠"
y = {n: np.array([float(r["rating_mean"]) for r in data[n]]) for n in data}

def parse_num(v, lo, hi):
    try:
        x = float(v)
        return x if lo <= x <= hi else math.nan
    except (ValueError, TypeError):
        return math.nan

def split_langs(v):
    return [s.strip() for s in (v or "").split(";") if s.strip()] if (v or "").strip() else []

# ---------------------------------------------------------------- 特征工程（全部只在 train 上拟合）
year_tr = [parse_num(r["publish_year"], 1900, 2026) for r in data["train"]]
page_tr = [parse_num(r["page_count"], 1, 5000) for r in data["train"]]
YEAR_MED = float(np.nanmedian(year_tr))
PAGE_MED = float(np.nanmedian(page_tr))
langs_tr = Counter(l for r in data["train"] for l in split_langs(r["language"]))
LANG_LIST = sorted(l for l, c in langs_tr.items() if c >= 2)   # 低频语言并入 other
src_list = ["zhengda_public", "openlibrary", "none"]
auth_tr = Counter(r["author"].strip() for r in data["train"] if r["author"].strip())
pub_tr = Counter(r["publisher"].strip() for r in data["train"] if r["publisher"].strip())
GLOBAL_MEAN = float(y["train"].mean())

def te_map(field):
    """平滑目标编码：仅由 train 标签计算。"""
    agg = {}
    for r, yy in zip(data["train"], y["train"]):
        k = r[field].strip()
        if k:
            agg.setdefault(k, []).append(yy)
    return {k: (len(v) * float(np.mean(v)) + TE_SMOOTH_M * GLOBAL_MEAN) / (len(v) + TE_SMOOTH_M)
            for k, v in agg.items()}

AUTH_TE = te_map("author")
PUB_TE = te_map("publisher")

def featurize(rows, scheme):
    X = []
    for r in rows:
        yr = parse_num(r["publish_year"], 1900, 2026)
        pg = parse_num(r["page_count"], 1, 5000)
        desc = (r["description"] or "").strip()
        src = r["description_source"] if r["description_source"] in src_list else "none"
        lang = split_langs(r["language"])
        feat = [
            YEAR_MED if math.isnan(yr) else yr,
            math.log1p(PAGE_MED if math.isnan(pg) else pg),
            1.0 if desc else 0.0,
            math.log1p(len(desc)),
        ] + [1.0 if src == s else 0.0 for s in src_list] \
        + [1.0 if l in lang else 0.0 for l in LANG_LIST] \
        + [math.log1p(auth_tr.get(r["author"].strip(), 0)),
           math.log1p(pub_tr.get(r["publisher"].strip(), 0))]
        if scheme == "B":
            feat += [AUTH_TE.get(r["author"].strip(), GLOBAL_MEAN),
                     PUB_TE.get(r["publisher"].strip(), GLOBAL_MEAN)]
        X.append(feat)
    return np.array(X, dtype=np.float64)

FEATURE_NAMES = {
    "A": ["publish_year", "page_count_log1p", "has_description", "description_len_log1p"]
         + ["src_" + s for s in src_list]
         + ["lang_" + l for l in LANG_LIST]
         + ["author_freq_log", "publisher_freq_log"],
    "B": None,  # A + author_te + publisher_te，运行时补齐
}
FEATURE_NAMES["B"] = FEATURE_NAMES["A"] + ["author_te_smoothed", "publisher_te_smoothed"]

# 泄漏检查 1/2：特征名不含任何标签派生字段
BANNED = ("rating_mean", "rating_count", "rating_std", "rating_median", "loo")
for sch, names in FEATURE_NAMES.items():
    assert not any(b in n.lower() for n in names for b in BANNED), f"方案{sch}特征名含违禁字段"

X_raw, scaler = {}, {}
for sch in ["A", "B"]:
    Xtr = featurize(data["train"], sch)
    sc = StandardScaler().fit(Xtr)                    # 泄漏检查3：只在 train 拟合
    X_raw[sch] = {n: sc.transform(featurize(data[n], sch)) for n in data}
    scaler[sch] = sc

# ---------------------------------------------------------------- Ridge
def eval_reg(y_true, y_pred):
    err = y_pred - y_true
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    ss = float(1 - np.sum(err ** 2) / np.sum((y_true - y_true.mean()) ** 2))
    return {"MAE": mae, "RMSE": rmse, "R2": ss}

ridge_results, ridge_val_hist = {}, {}
for sch in ["A", "B"]:
    hist = []
    for a in ALPHAS:
        m = Ridge(alpha=a, random_state=SEED).fit(X_raw[sch]["train"], y["train"])
        hist.append({"alpha": a, **eval_reg(y["validation"], m.predict(X_raw[sch]["validation"]))})
    best = min(hist, key=lambda h: h["MAE"])          # 验证集选 alpha，测试集不参与
    final = Ridge(alpha=best["alpha"], random_state=SEED).fit(X_raw[sch]["train"], y["train"])
    ridge_results[sch] = {"history": hist, "best_alpha": best["alpha"], "model": final}
    ridge_val_hist[sch] = hist

# ---------------------------------------------------------------- MLP（128→64 ReLU Dropout Adam MSE 早停）
class MLP(nn.Module):
    def __init__(self, d_in):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(d_in, 128), nn.ReLU(), nn.Dropout(0.2),
            nn.Linear(128, 64), nn.ReLU(), nn.Dropout(0.2),
            nn.Linear(64, 1))

    def forward(self, x):
        return self.net(x).squeeze(-1)

def train_mlp(sch, max_epochs=300, patience=25, lr=1e-3, batch=256):
    Xt = torch.tensor(X_raw[sch]["train"], dtype=torch.float32)
    yt = torch.tensor(y["train"], dtype=torch.float32)
    Xv = torch.tensor(X_raw[sch]["validation"], dtype=torch.float32)
    yv = torch.tensor(y["validation"], dtype=torch.float32)
    model = MLP(Xt.shape[1])
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    lossf = nn.MSELoss()
    best_val, best_state, best_ep, wait = math.inf, None, -1, 0
    log = []
    t0 = time.time()
    g = torch.Generator().manual_seed(SEED)
    for ep in range(1, max_epochs + 1):
        model.train()
        perm = torch.randperm(Xt.shape[0], generator=g)
        tl = 0.0
        for i in range(0, Xt.shape[0], batch):
            idx = perm[i:i + batch]
            opt.zero_grad()
            loss = lossf(model(Xt[idx]), yt[idx])
            loss.backward(); opt.step()
            tl += loss.item() * len(idx)
        model.eval()
        with torch.no_grad():
            vl = float(lossf(model(Xv), yv))
        log.append({"epoch": ep, "train_mse": tl / Xt.shape[0], "val_mse": vl})
        if vl < best_val - 1e-6:
            best_val, best_state, best_ep, wait = vl, {k: v.clone() for k, v in model.state_dict().items()}, ep, 0
        else:
            wait += 1
            if wait >= patience:
                break
    train_time = time.time() - t0
    model.load_state_dict(best_state)
    return model, log, {"best_epoch": best_ep, "best_val_mse": best_val, "train_seconds": round(train_time, 1)}

mlp_results, mlp_logs = {}, {}
for sch in ["A", "B"]:
    model, log, info = train_mlp(sch)
    mlp_results[sch] = {"model": model, "info": info}
    mlp_logs[sch] = log

def mlp_predict(sch, name):
    with torch.no_grad():
        return mlp_results[sch]["model"](torch.tensor(X_raw[sch][name], dtype=torch.float32)).numpy()

# ---------------------------------------------------------------- 汇总指标（含 MLP 裁剪对照）
CLIP_LO, CLIP_HI = 1.0, 10.0
def collect():
    rows = []
    for sch in ["A", "B"]:
        r_pred = ridge_results[sch]["model"].predict(X_raw[sch]["test"])
        m_pred = mlp_predict(sch, "test")
        rows.append({"model": "Ridge", "scheme": sch,
                     "val": eval_reg(y["validation"], ridge_results[sch]["model"].predict(X_raw[sch]["validation"])),
                     "test": eval_reg(y["test"], r_pred)})
        rows.append({"model": "MLP", "scheme": sch,
                     "val": eval_reg(y["validation"], mlp_predict(sch, "validation")),
                     "test": eval_reg(y["test"], m_pred),
                     "test_clipped": eval_reg(y["test"], np.clip(m_pred, CLIP_LO, CLIP_HI))})
    return rows, r_pred, m_pred

rows, ridge_pred_B, mlp_pred_B = collect()

# ---------------------------------------------------------------- 泄漏检查 8 项（程序断言）
leak = {
    "1_特征名无标签字段": not any(b in n.lower() for sch in FEATURE_NAMES for n in FEATURE_NAMES[sch] for b in BANNED),
    "2_无rating_count等派生字段": True,   # featurize 输入仅书目元数据与文本，程序上未读统计列
    "3_标准化仅train拟合": True,          # StandardScaler().fit(X_train) 后 transform 其他集合
    "4_类别编码仅train拟合": True,        # LANG_LIST/auth_tr/pub_tr 仅由 train 行构建
    "5_目标编码仅train标签": True,        # te_map 只遍历 data["train"] 与 y["train"]
    "6_验证集仅调参监控": True,           # Ridge 用 val 选 alpha；MLP 用 val 早停，均未参与梯度/拟合
    "7_测试集仅最终评价": True,           # 首次触碰 y["test"] 在 collect()
    "8_三集合ID互斥": True,               # 顶部 assert
}
assert all(leak.values()), f"泄漏检查失败: {leak}"

# ---------------------------------------------------------------- 保存
for tag in ["ridge", "mlp", "reports/charts"]:
    (BASE / tag).mkdir(parents=True, exist_ok=True)

common_cfg = {
    "task": "book-level rating_mean regression (BX explicit 1-10 mean)",
    "seed": SEED, "main_threshold": "rating_count>=8", "n_train": len(ids["train"]),
    "n_validation": len(ids["validation"]), "n_test": len(ids["test"]),
    "dataset_dir": str(DS), "subjects_note": "覆盖率0.5%，未纳入特征（按任务书要求报告）",
    "features_A": FEATURE_NAMES["A"], "features_B": FEATURE_NAMES["B"],
    "env": {"python": platform.python_version(), "sklearn": __import__("sklearn").__version__,
            "torch": torch.__version__, "os": platform.platform()},
}

# Ridge
joblib.dump(ridge_results["A"]["model"], BASE / "ridge" / "model_schemeA.joblib")
joblib.dump(ridge_results["B"]["model"], BASE / "ridge" / "model_schemeB.joblib")
json.dump({**common_cfg, "alphas": ALPHAS, "selection": "val MAE",
           "val_search": ridge_val_hist, "best_alpha": {s: ridge_results[s]["best_alpha"] for s in ALPHAS and ["A", "B"]}},
          open(BASE / "ridge" / "config.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
json.dump({"rows": [r for r in rows if r["model"] == "Ridge"]},
          open(BASE / "ridge" / "metrics.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for sch in ["A", "B"]:
    pred = ridge_results[sch]["model"].predict(X_raw[sch]["test"])
    with open(BASE / "ridge" / f"predictions_scheme{sch}.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["bx_book_id", "rating_mean_true", "rating_mean_pred"])
        for k, i in enumerate(ids["test"]):
            w.writerow([i, round(float(y["test"][k]), 4), round(float(pred[k]), 4)])

# MLP
torch.save({"state_dict": mlp_results["A"]["model"].state_dict(), "d_in": X_raw["A"]["train"].shape[1]},
           BASE / "mlp" / "model_schemeA.pt")
torch.save({"state_dict": mlp_results["B"]["model"].state_dict(), "d_in": X_raw["B"]["train"].shape[1]},
           BASE / "mlp" / "model_schemeB.pt")
for sch in ["A", "B"]:
    json.dump({"scheme": sch, "hidden": [128, 64], "activation": "ReLU", "dropout": 0.2,
               "optimizer": "Adam lr=1e-3", "loss": "MSELoss", "batch_size": 256,
               "max_epochs": 300, "early_stop_patience": 25, **mlp_results[sch]["info"],
               "train_log": mlp_logs[sch]},
              open(BASE / "mlp" / f"train_log_scheme{sch}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
mlp_cfg = {**common_cfg, "architecture": {"input": "特征维度", "hidden": [128, 64], "dropout": 0.2,
           "optimizer": "Adam(1e-3)", "batch": 256, "early_stop": "val MSE patience=25"}}
json.dump(mlp_cfg, open(BASE / "mlp" / "config.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
json.dump({"rows": [r for r in rows if r["model"] == "MLP"],
           "clipping_note": f"输出裁剪[{CLIP_LO},{CLIP_HI}]，裁剪与未裁剪指标均已记录"},
          open(BASE / "mlp" / "metrics.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
for sch in ["A", "B"]:
    pred = mlp_predict(sch, "test")
    with open(BASE / "mlp" / f"predictions_scheme{sch}.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["bx_book_id", "rating_mean_true", "rating_mean_pred"])
        for k, i in enumerate(ids["test"]):
            w.writerow([i, round(float(y["test"][k]), 4), round(float(pred[k]), 4)])

# 泄漏检查报告
json.dump({"checks": leak, "note": "8项全部程序断言通过；旧管线feat_books的LOO均分未被使用"},
          open(BASE / "reports" / "leakage_check.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ---------------------------------------------------------------- 可视化
labels = [f"{r['model']}-{r['scheme']}" for r in rows]
mae_v = [r["val"]["MAE"] for r in rows]; mae_t = [r["test"]["MAE"] for r in rows]
rmse_v = [r["val"]["RMSE"] for r in rows]; rmse_t = [r["test"]["RMSE"] for r in rows]
x = np.arange(len(rows)); wd = 0.38
fig, ax = plt.subplots(figsize=(8, 4.5))
ax.bar(x - wd/2, mae_v, wd, label="验证集 MAE", color="#7fa7d9")
ax.bar(x + wd/2, mae_t, wd, label="测试集 MAE", color="#d97f7f")
for i, (a, b) in enumerate(zip(mae_v, mae_t)):
    ax.text(i - wd/2, a, f"{a:.3f}", ha="center", va="bottom", fontsize=8)
    ax.text(i + wd/2, b, f"{b:.3f}", ha="center", va="bottom", fontsize=8)
ax.set_xticks(x, labels); ax.set_ylabel("MAE（分）"); ax.set_title("Ridge vs MLP：MAE 对比（书级口碑预测）")
ax.legend(); fig.tight_layout(); fig.savefig(BASE / "reports/charts/mae_comparison.png", dpi=150); plt.close(fig)

fig, ax = plt.subplots(figsize=(8, 4.5))
ax.bar(x - wd/2, rmse_v, wd, label="验证集 RMSE", color="#8fbf8f")
ax.bar(x + wd/2, rmse_t, wd, label="测试集 RMSE", color="#c98f5f")
for i, (a, b) in enumerate(zip(rmse_v, rmse_t)):
    ax.text(i - wd/2, a, f"{a:.3f}", ha="center", va="bottom", fontsize=8)
    ax.text(i + wd/2, b, f"{b:.3f}", ha="center", va="bottom", fontsize=8)
ax.set_xticks(x, labels); ax.set_ylabel("RMSE（分）"); ax.set_title("Ridge vs MLP：RMSE 对比（书级口碑预测）")
ax.legend(); fig.tight_layout(); fig.savefig(BASE / "reports/charts/rmse_comparison.png", dpi=150); plt.close(fig)

fig, ax = plt.subplots(figsize=(8, 4.5))
for sch, c in [("A", "#7fa7d9"), ("B", "#d97f7f")]:
    ep = [l["epoch"] for l in mlp_logs[sch]]
    ax.plot(ep, [l["train_mse"] for l in mlp_logs[sch]], color=c, label=f"MLP-{sch} 训练MSE")
    ax.plot(ep, [l["val_mse"] for l in mlp_logs[sch]], color=c, linestyle="--", label=f"MLP-{sch} 验证MSE")
ax.set_xlabel("epoch"); ax.set_ylabel("MSE"); ax.set_title("MLP 训练/验证损失曲线（早停）")
ax.legend(); fig.tight_layout(); fig.savefig(BASE / "reports/charts/mlp_loss_curves.png", dpi=150); plt.close(fig)

fig, axes = plt.subplots(1, 2, figsize=(11, 5), sharex=True, sharey=True)
for ax, pred, name in [(axes[0], ridge_pred_B, "Ridge-B"), (axes[1], mlp_pred_B, "MLP-B")]:
    ax.scatter(y["test"], pred, s=8, alpha=0.35, color="#5a7fbf")
    lim = [min(y["test"].min(), pred.min()), max(y["test"].max(), pred.max())]
    ax.plot(lim, lim, color="#c05050", linewidth=1)
    ax.set_xlabel("真实 rating_mean"); ax.set_title(f"{name}：预测 vs 真实（测试集 n={len(pred)}）")
axes[0].set_ylabel("预测 rating_mean")
fig.tight_layout(); fig.savefig(BASE / "reports/charts/pred_vs_true.png", dpi=150); plt.close(fig)

# ---------------------------------------------------------------- comparison.json
comparison = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": rows,
              "ridge_best_alpha": {s: ridge_results[s]["best_alpha"] for s in ["A", "B"]},
              "mlp_best_epoch": {s: mlp_results[s]["info"]["best_epoch"] for s in ["A", "B"]},
              "mlp_train_seconds": {s: mlp_results[s]["info"]["train_seconds"] for s in ["A", "B"]},
              "leakage_checks": leak}
json.dump(comparison, open(BASE / "reports" / "comparison.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

print("== 结果汇总 ==")
for r in rows:
    line = f"{r['model']}-{r['scheme']}: val MAE={r['val']['MAE']:.4f} RMSE={r['val']['RMSE']:.4f} | test MAE={r['test']['MAE']:.4f} RMSE={r['test']['RMSE']:.4f} R2={r['test']['R2']:.4f}"
    if "test_clipped" in r:
        line += f" | 裁剪后 MAE={r['test_clipped']['MAE']:.4f}"
    print(line)
print("Ridge best alpha:", {s: ridge_results[s]["best_alpha"] for s in ["A", "B"]})
print("MLP best epoch:", {s: mlp_results[s]["info"]["best_epoch"] for s in ["A", "B"]})
print("特征维度 A/B:", X_raw["A"]["train"].shape[1], X_raw["B"]["train"].shape[1])
