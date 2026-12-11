# -*- coding: utf-8 -*-
"""协同过滤 NCF（M5-3）：NeuMF(GMF+MLP) 个性化推荐 + 热门榜基线。

- 交互：bx_ratings_clean 全部显式评分（383,793 条，1-10）按隐式反馈协议使用
- 划分：用户留一法——评分 >=5 条的 12,786 位用户，各随机留出 1 条作测试（seed=42）
- 评估：每位用户 1 个正样本 + 99 个随机负样本（未交互书目），Top-10 排序
        Recall@10（单正样本等价 HR@10）与 NDCG@10，全用户平均
- 训练：每个正样本配 4 个负样本，BCEWithLogits，3 个 epoch
- 产物：指标落 model_metrics；checkpoint 与词表存 /lab/p_book/model/ckpt/
"""
import sys
import os
import math
import random

import torch
import torch.nn as nn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_common import (load_ratings, write_metrics, ensure_metrics_table, RUN_ID)

SEED = 42
EVAL_MIN_RATINGS = 5
N_NEG_EVAL = 99
N_NEG_TRAIN = 4
EPOCHS = 3
BATCH = 2048
CKPT_DIR = "/checkpoints/model_ckpt"  # /lab 在容器内只读，checkpoint 存可写卷
SPLIT = "user_leave_one_out_ge5"


class NeuMF(nn.Module):
    def __init__(self, n_users, n_items, gmf_dim=16, mlp_dim=16, layers=(32, 16)):
        super().__init__()
        self.gmf_u = nn.Embedding(n_users, gmf_dim)
        self.gmf_i = nn.Embedding(n_items, gmf_dim)
        self.mlp_u = nn.Embedding(n_users, mlp_dim)
        self.mlp_i = nn.Embedding(n_items, mlp_dim)
        mlp_layers = []
        d = mlp_dim * 2
        for h in layers:
            mlp_layers += [nn.Linear(d, h), nn.ReLU()]
            d = h
        self.mlp = nn.Sequential(*mlp_layers)
        self.out = nn.Linear(gmf_dim + d, 1)
        nn.init.normal_(self.gmf_u.weight, 0.0, 0.05)
        nn.init.normal_(self.gmf_i.weight, 0.0, 0.05)
        nn.init.normal_(self.mlp_u.weight, 0.0, 0.05)
        nn.init.normal_(self.mlp_i.weight, 0.0, 0.05)

    def forward(self, u, i):
        gu = self.gmf_u(u)
        gi = self.gmf_i(i)
        gmf = gu * gi
        mlp = self.mlp(torch.cat([self.mlp_u(u), self.mlp_i(i)], dim=1))
        return self.out(torch.cat([gmf, mlp], dim=1)).squeeze(1)


def main():
    ensure_metrics_table()
    rng = random.Random(SEED)
    ratings = load_ratings()
    users = sorted({r[0] for r in ratings})
    items = sorted({r[1] for r in ratings})
    u2i = {u: k for k, u in enumerate(users)}
    i2i = {b: k for k, b in enumerate(items)}
    print(f"ratings={len(ratings)} users={len(users)} items={len(items)}")

    user_items = {}
    for u, b, _ in ratings:
        user_items.setdefault(u, set()).add(i2i[b])

    # 用户留一法：评分 >=5 条的用户各留 1 条
    test_pairs = []
    eval_users = []
    for u in users:
        its = user_items[u]
        if len(its) >= EVAL_MIN_RATINGS:
            held = rng.choice(sorted(its))
            test_pairs.append((u, held))
            eval_users.append(u)
    print(f"eval_users={len(eval_users)}")
    test_set = set(test_pairs)

    train_pairs = []
    for u, b, _ in ratings:
        if (u, i2i[b]) not in test_set:
            train_pairs.append((u2i[u], i2i[b]))
    n_items = len(items)
    item_list = list(range(n_items))
    print(f"train_interactions={len(train_pairs)}")

    model = NeuMF(len(users), n_items)
    ckpt_path = os.path.join(CKPT_DIR, "ncf_neumf.pt")
    eval_only = "--eval-only" in sys.argv and os.path.exists(ckpt_path)
    if eval_only:
        state = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        model.load_state_dict(state["state_dict"])
        print(f"[eval-only] loaded checkpoint {ckpt_path}")
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    lossf = nn.BCEWithLogitsLoss()

    train_user_items = {}
    for u, i in train_pairs:
        train_user_items.setdefault(u, set()).add(i)

    for epoch in range(EPOCHS if not eval_only else 0):
        samples_u, samples_i, samples_y = [], [], []
        er = random.Random(SEED + epoch)
        for u, i in train_pairs:
            samples_u.append(u); samples_i.append(i); samples_y.append(1.0)
            forbid = train_user_items[u]
            for _ in range(N_NEG_TRAIN):
                j = er.choice(item_list)
                while j in forbid:
                    j = er.choice(item_list)
                samples_u.append(u); samples_i.append(j); samples_y.append(0.0)
        n = len(samples_u)
        tu = torch.tensor(samples_u, dtype=torch.long)
        ti = torch.tensor(samples_i, dtype=torch.long)
        ty = torch.tensor(samples_y, dtype=torch.float32)
        perm = torch.randperm(n)
        total_loss, steps = 0.0, 0
        model.train()
        for k in range(0, n, BATCH):
            idx = perm[k:k + BATCH]
            opt.zero_grad()
            loss = lossf(model(tu[idx], ti[idx]), ty[idx])
            loss.backward()
            opt.step()
            total_loss += loss.item(); steps += 1
        print(f"epoch {epoch+1}/{EPOCHS} samples={n} avg_loss={total_loss/steps:.4f}")

    model.eval()

    def rank_metrics(score_fn, name):
        hits, dcg, n_eval = 0, 0.0, 0
        er0 = random.Random(SEED)
        cand_cache = []
        CHUNK = 1000
        # 先统一采样候选（可复现）
        for u, held in test_pairs:
            forbid = user_items[u]
            negs = []
            seen = {held}
            while len(negs) < N_NEG_EVAL:
                j = er0.choice(item_list)
                if j not in forbid and j not in seen:
                    negs.append(j); seen.add(j)
            cand_cache.append((u2i[u], held, negs))
        with torch.no_grad():
            for c in range(0, len(cand_cache), CHUNK):
                chunk = cand_cache[c:c + CHUNK]
                us, cands, holds = [], [], []
                for ui, held, negs in chunk:
                    us.append(ui)
                    cands.append([held] + negs)
                    holds.append(held)
                U = torch.tensor(us, dtype=torch.long).unsqueeze(1).expand(-1, 100).reshape(-1)
                C = torch.tensor(cands, dtype=torch.long).reshape(-1)
                scores = score_fn(U, C).view(len(chunk), 100)
                topk = torch.topk(scores, k=10, dim=1).indices
                for row, held in enumerate(holds):
                    rank_list = topk[row].tolist()
                    # 正样本固定在候选列表第 0 位：命中 = 位置 0 出现在 Top-10 位置中
                    if 0 in rank_list:
                        r = rank_list.index(0) + 1
                        hits += 1
                        dcg += 1.0 / math.log2(r + 1)
                    n_eval += 1
        recall10 = hits / n_eval
        ndcg10 = dcg / n_eval
        print(f"{name:26s} Recall@10={recall10:.4f} NDCG@10={ndcg10:.4f} (n={n_eval})")
        return round(recall10, 4), round(ndcg10, 4)

    import math
    import math
    recall10, ndcg10 = rank_metrics(lambda U, C: model(U, C), "ncf_neumf")
    write_metrics(model_name="ncf_neumf", dataset_split=SPLIT, ablation_tag="full",
                  recall_at_10=recall10, ndcg_at_10=ndcg10,
                  hyperparams={"gmf_dim": 16, "mlp_dim": 16, "layers": [32, 16],
                               "n_neg_train": N_NEG_TRAIN, "epochs": EPOCHS,
                               "batch": BATCH, "lr": 1e-3, "seed": SEED,
                               "protocol": "1正样本+99负样本Top-10排序，用户留一法"})

    # 热门榜基线：候选内按训练集交互量排序
    pop = [0] * n_items
    for _, i in train_pairs:
        pop[i] += 1

    def popularity_scores(U, C):
        pt = torch.tensor(pop, dtype=torch.float32)
        return pt[C]

    r_pop, n_pop = rank_metrics(popularity_scores, "bench_popularity")
    write_metrics(model_name="bench_popularity", dataset_split=SPLIT,
                  ablation_tag="full", recall_at_10=r_pop, ndcg_at_10=n_pop,
                  hyperparams={"note": "热门榜基线：候选内按训练集交互量排序"})

    os.makedirs(CKPT_DIR, exist_ok=True)
    torch.save({"state_dict": model.state_dict(),
                "users": users, "items": items,
                "eval_protocol": SPLIT},
               os.path.join(CKPT_DIR, "ncf_neumf.pt"))
    print(f"[NCF_PASS] run_id={RUN_ID}")


if __name__ == "__main__":
    main()
