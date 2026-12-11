# -*- coding: utf-8 -*-
"""验证 NCF 推荐的个性化程度：抽样用户 Top-10，统计列表重叠度。"""
import sys
import os
import random

import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_common import load_ratings  # noqa: E402
from train_ncf import NeuMF, CKPT_DIR  # noqa: E402


def main():
    ratings = load_ratings()
    users = sorted({r[0] for r in ratings})
    items = sorted({r[1] for r in ratings})
    i2i = {b: k for k, b in enumerate(items)}
    user_items = {}
    for u, b, _ in ratings:
        user_items.setdefault(u, set()).add(b)

    heavy = [u for u in users if len(user_items[u]) >= 10]
    rng = random.Random(7)
    sample = rng.sample(heavy, 5)

    state = torch.load(os.path.join(CKPT_DIR, "ncf_neumf.pt"),
                       map_location="cpu", weights_only=False)
    model = NeuMF(len(users), len(items))
    model.load_state_dict(state["state_dict"])
    model.eval()

    item_t = torch.tensor(list(range(len(items))), dtype=torch.long)
    lists = {}
    with torch.no_grad():
        for u in sample:
            ui = users.index(u)
            U = torch.full((len(items),), ui, dtype=torch.long)
            scores = model(U, item_t)
            seen = {i2i[b] for b in user_items[u]}
            scores[list(seen)] = -1e9
            top = torch.topk(scores, k=10).indices.tolist()
            lists[u] = {items[k] for k in top}

    print("user(id)  history_n  top10_isbn")
    for u in sample:
        print(f"{u:>8}  {len(user_items[u]):>8}   {sorted(lists[u])[:3]} ...")
    all_items = [b for u in sample for b in lists[u]]
    uniq = len(set(all_items))
    print(f"5 users x 10 recs = {len(all_items)} 条，去重后 {uniq} 条，"
          f"重复率 {1 - uniq / len(all_items):.0%}")


if __name__ == "__main__":
    main()
