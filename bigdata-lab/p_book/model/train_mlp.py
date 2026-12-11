# -*- coding: utf-8 -*-
"""评分预测模型（M5-2）：PyTorch Embedding + MLP 回归 + 消融实验。

- 数据：feat_books 7,312 本（显式评分 >=8 条），标签 = 本书显式评分均值
- 划分：按书 80/20（seed=42），训练集内部再切 10% 作早停验证
- 特征：作者 Embedding + 出版社 Embedding + 题材 Embedding（仅 0.4% 覆盖，如实保留）
        + 数值特征（出版年归一、评分人数 log1p、作者/出版社 LOO 历史均分，缺失回退全局均值）
- 消融：full / no_author / no_publisher / no_subject
- 输出：MAE/RMSE 落 model_metrics；full 模型 checkpoint 与词表存 /lab/p_book/model/ckpt/
"""
import sys
import os
import json
import math
import random

import torch
import torch.nn as nn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_common import (load_feat_books, by_book_split, mae_rmse,
                          write_metrics, ensure_metrics_table, RUN_ID)

SPLIT = "by_book_80_20_seed42"
SEED = 42
CKPT_DIR = "/checkpoints/model_ckpt"  # /lab 在容器内只读，checkpoint 存可写卷

NUM_FEATS = 4  # pub_year_norm, log_n_ratings, author_loo_imp, publisher_loo_imp


def build_samples(rows):
    """每行 -> dict 特征。"""
    samples = []
    for isbn, pub_year, n_ratings, avg, a_loo, p_loo, author, publisher, subjects in rows:
        samples.append({
            "isbn": isbn,
            "author": author or "",
            "publisher": publisher or "",
            "subject": (subjects or "").split(",")[0].strip() if subjects else "",
            "pub_year": pub_year,
            "n_ratings": n_ratings,
            "a_loo": float(a_loo) if a_loo is not None else None,
            "p_loo": float(p_loo) if p_loo is not None else None,
            "label": float(avg),
        })
    return samples


def numeric_vector(s, year_norm, rating_log_max, a_global, p_global):
    year = (s["pub_year"] - 1900) / 130.0 if s["pub_year"] else 0.5
    year = min(max(year, 0.0), 2.0)
    lrn = math.log1p(s["n_ratings"]) / rating_log_max
    al = s["a_loo"] if s["a_loo"] is not None else a_global
    pl = s["p_loo"] if s["p_loo"] is not None else p_global
    return [year, lrn, al, pl]


class MLPModel(nn.Module):
    def __init__(self, n_author, n_publisher, n_subject,
                 emb_author=8, emb_publisher=8, emb_subject=4,
                 use_author=True, use_publisher=True, use_subject=True):
        super().__init__()
        self.use_author, self.use_publisher, self.use_subject = use_author, use_publisher, use_subject
        d = NUM_FEATS
        if use_author:
            self.e_author = nn.Embedding(n_author, emb_author); d += emb_author
        if use_publisher:
            self.e_publisher = nn.Embedding(n_publisher, emb_publisher); d += emb_publisher
        if use_subject:
            self.e_subject = nn.Embedding(n_subject, emb_subject); d += emb_subject
        self.net = nn.Sequential(
            nn.Linear(d, 64), nn.ReLU(), nn.Dropout(0.1),
            nn.Linear(64, 32), nn.ReLU(),
            nn.Linear(32, 1),
        )

    def forward(self, ai, pi, si, num):
        parts = [num]
        if self.use_author:
            parts.append(self.e_author(ai))
        if self.use_publisher:
            parts.append(self.e_publisher(pi))
        if self.use_subject:
            parts.append(self.e_subject(si))
        return self.net(torch.cat(parts, dim=1)).squeeze(1)


def run_ablation(tag, train_s, val_s, test_s, vocabs, a_global, p_global, rating_log_max):
    torch.manual_seed(SEED)
    random.seed(SEED)

    def encode(s):
        ai = vocabs["author"].get(s["author"], 0)
        pi = vocabs["publisher"].get(s["publisher"], 0)
        si = vocabs["subject"].get(s["subject"], 0)
        num = numeric_vector(s, None, rating_log_max, a_global, p_global)
        return ai, pi, si, num, s["label"]

    def tensorize(samples):
        enc = [encode(s) for s in samples]
        t = lambda xs, dt=torch.long: torch.tensor(xs, dtype=dt)
        return (t([e[0] for e in enc]), t([e[1] for e in enc]),
                t([e[2] for e in enc]),
                t([e[3] for e in enc], torch.float32),
                t([e[4] for e in enc], torch.float32))

    ai_tr, pi_tr, si_tr, num_tr, y_tr = tensorize(train_s)
    ai_va, pi_va, si_va, num_va, y_va = tensorize(val_s)
    ai_te, pi_te, si_te, num_te, y_te = tensorize(test_s)

    model = MLPModel(len(vocabs["author"]), len(vocabs["publisher"]),
                     len(vocabs["subject"]),
                     use_author=tag != "no_author",
                     use_publisher=tag != "no_publisher",
                     use_subject=tag != "no_subject")
    opt = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    lossf = nn.MSELoss()

    best_val, best_state, bad = float("inf"), None, 0
    n = len(ai_tr)
    bs = 128
    for epoch in range(300):
        model.train()
        perm = torch.randperm(n)
        for i in range(0, n, bs):
            idx = perm[i:i + bs]
            opt.zero_grad()
            pred = model(ai_tr[idx], pi_tr[idx], si_tr[idx], num_tr[idx])
            loss = lossf(pred, y_tr[idx])
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            vl = lossf(model(ai_va, pi_va, si_va, num_va), y_va).item()
        if vl < best_val - 1e-5:
            best_val, bad = vl, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= 25:
                break

    if best_state:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        pred = model(ai_te, pi_te, si_te, num_te)
    pairs = [(float(p), float(t)) for p, t in zip(pred, y_te)]
    mae, rmse = mae_rmse(pairs)
    print(f"{tag:14s} epochs<={epoch+1:3d} val_mse={best_val:.4f} "
          f"TEST MAE={mae:.4f} RMSE={rmse:.4f}")
    hp = {"emb": {"author": 8, "publisher": 8, "subject": 4},
          "hidden": [64, 32], "lr": 1e-3, "batch": bs, "seed": SEED,
          "early_stop_val_mse": round(best_val, 4)}
    if tag == "full":
        os.makedirs(CKPT_DIR, exist_ok=True)
        torch.save({"state_dict": model.state_dict(),
                    "vocabs": {k: v for k, v in vocabs.items()},
                    "globals": {"author": a_global, "publisher": p_global,
                                "rating_log_max": rating_log_max}},
                   os.path.join(CKPT_DIR, "mlp_rating_predictor.pt"))
    return mae, rmse, hp


def main():
    ensure_metrics_table()
    samples = build_samples(load_feat_books())
    train_s, test_s = by_book_split(samples)  # 按书 80/20 seed=42
    cut = int(len(train_s) * 0.9)
    val_s = train_s[cut:]
    train_s = train_s[:cut]
    print(f"train={len(train_s)} val={len(val_s)} test={len(test_s)}")

    # 词表只从训练集构建（测试集未见词回退 0 号 <unk>）
    author_v = {"<unk>": 0}
    publisher_v = {"<unk>": 0}
    subject_v = {"<unk>": 0}
    for s in train_s:
        author_v.setdefault(s["author"], len(author_v))
        publisher_v.setdefault(s["publisher"], len(publisher_v))
        subject_v.setdefault(s["subject"], len(subject_v))
    vocabs = {"author": author_v, "publisher": publisher_v, "subject": subject_v}

    y_train = [s["label"] for s in train_s]
    a_global = sum(s["a_loo"] for s in train_s if s["a_loo"] is not None) / \
        max(1, sum(1 for s in train_s if s["a_loo"] is not None))
    p_global = sum(s["p_loo"] for s in train_s if s["p_loo"] is not None) / \
        max(1, sum(1 for s in train_s if s["p_loo"] is not None))
    rating_log_max = math.log1p(max(s["n_ratings"] for s in train_s))
    print(f"vocabs author={len(author_v)} publisher={len(publisher_v)} "
          f"subject={len(subject_v)} a_global={a_global:.3f} p_global={p_global:.3f}")

    for tag in ["full", "no_author", "no_publisher", "no_subject"]:
        mae, rmse, hp = run_ablation(tag, train_s, val_s, test_s, vocabs,
                                     a_global, p_global, rating_log_max)
        write_metrics(model_name="mlp_rating_predictor", dataset_split=SPLIT,
                      ablation_tag=tag, mae=round(mae, 4), rmse=round(rmse, 4),
                      hyperparams=hp)
    print(f"[MLP_PASS] run_id={RUN_ID}")


if __name__ == "__main__":
    main()
