# -*- coding: utf-8 -*-
"""P4-1 阶段四：LightGCN 只读离线适配器原型。

- 历史资产只读：checkpoint / train_positive / stage4 映射均不修改；
- 不导入 stage5 历史源码目录（避免向历史 __pycache__ 写入 .pyc），
  在本文件内按 graph_builder.v1 规则**只读复现**相同逻辑：
  局部索引 = train_positive 中出现的全局索引升序重编号；A_hat=A+I，D^(-1/2) A_hat D^(-1/2)；
- 最终配置（metrics_summary.json）：emb64_L2_lr1e-3_reg1e-3，dim=64，layer_num=2；
- 排除规则：排除用户训练集全部已交互图书（interactions_train，任意评分）；
- Top-K：score 降序、同分 bx_book_id 升序；冷用户（不在图内）返回明确状态；
- score = 图内最终表示内积，**不可与语义余弦/Popularity 计数跨模型比较**。
"""
from __future__ import annotations

import csv
import json
import os
import time
from typing import Dict, List, Set

import numpy as np

from base_adapter import (AdapterResponse, RecommendationAdapter, RecommendRequest,
                          RecommendationResult, ERROR_UNKNOWN_USER)

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
MD = os.path.join(REPO, "项目代码", "model_datasets")
S5 = os.path.join(MD, "stage5_lightgcn")
STAGE4 = os.path.join(MD, "stage4_ncf")

CKPT = os.path.join(S5, "checkpoints", "lightgcn_final.pt")
TRAIN_POS = os.path.join(S5, "data", "train_positive.csv")
INTERACTIONS = os.path.join(STAGE4, "data", "interactions_train.csv")
USER_MAP = os.path.join(STAGE4, "mappings", "user_id_map.json")
BOOK_MAP = os.path.join(STAGE4, "mappings", "book_id_map.json")

MODEL_ID = "rec.lightgcn"
MODEL_VERSION = "v1.0.0-stage5"
DIM = 64
LAYERS = 2


class LightGCNAdapter(RecommendationAdapter):
    model_id = MODEL_ID
    model_version = MODEL_VERSION
    score_semantics = "graph_final_embedding_inner_product（无界，仅本模型内部可比）"

    def __init__(self):
        self._loaded = False
        self._load_info: Dict = {}
        self._warm_user_bx = None     # 局部 u -> bx_user_id（int）
        self._warm_item_bx = None     # 局部 i -> bx_book_id（int）
        self._user_loc: Dict[int, int] = {}   # bx_user -> 图内局部
        self._item_loc: Dict[int, int] = {}   # bx_book -> 图内局部
        self._user_interacted: Dict[int, Set[int]] = {}  # bx_user -> 已交互 bx_book 集合
        self._E = None                # 最终表示 (U+I, 64) float32

    # ---------------- 只读资产装载 ----------------
    def _load(self):
        if self._loaded:
            return
        import torch
        t0 = time.perf_counter()
        info: Dict = {}

        # 1) stage4 映射（只读；构建反向表）
        with open(USER_MAP, "r", encoding="utf-8") as f:
            user_map = json.load(f)              # bx_user(str) -> user_index
        with open(BOOK_MAP, "r", encoding="utf-8") as f:
            book_map = json.load(f)              # bx_book(str) -> {model_book_index}
        user_idx_to_bx = {int(v): int(k) for k, v in user_map.items()}
        book_idx_to_bx = {int(v["model_book_index"]): int(k) for k, v in book_map.items()}

        # 2) 训练正交互 → warm 节点与局部索引（graph_builder.v1 规则：升序重编号）
        pos_pairs = []
        with open(TRAIN_POS, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                pos_pairs.append((int(row["user_index"]), int(row["book_index"])))
        warm_users = sorted({u for u, _ in pos_pairs})
        warm_items = sorted({b for _, b in pos_pairs})
        self._warm_user_bx = np.array([user_idx_to_bx[u] for u in warm_users], dtype=np.int64)
        self._warm_item_bx = np.array([book_idx_to_bx[b] for b in warm_items], dtype=np.int64)
        self._user_loc = {int(bx): i for i, bx in enumerate(self._warm_user_bx.tolist())}
        self._item_loc = {int(bx): i for i, bx in enumerate(self._warm_item_bx.tolist())}
        info["n_users_graph"] = len(warm_users)
        info["n_items_graph"] = len(warm_items)
        info["n_edges"] = len(pos_pairs)

        # 3) 训练全部已交互（任意评分）→ 展示排除用（bx 空间）
        with open(INTERACTIONS, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                u = user_idx_to_bx.get(int(row["user_index"]))
                b = book_idx_to_bx.get(int(row["book_index"]))
                if u is not None and b is not None:
                    self._user_interacted.setdefault(u, set()).add(b)
        info["n_users_with_interacted"] = len(self._user_interacted)

        # 4) checkpoint 只读加载（strict=True；不写任何历史文件）
        load_attempt = {}
        try:
            ck = torch.load(CKPT, map_location="cpu", weights_only=True)
            load_attempt["weights_only"] = True
        except Exception as e1:
            load_attempt["weights_only_error"] = repr(e1)[:200]
            ck = torch.load(CKPT, map_location="cpu", weights_only=False)
            load_attempt["weights_only"] = False
        info["checkpoint_load"] = load_attempt
        if isinstance(ck, dict) and "state_dict" in ck:
            sd = ck["state_dict"]
            info["checkpoint_wrapper_keys"] = [k for k in ck.keys() if k != "state_dict"]
        else:
            sd = ck
        info["state_dict_keys"] = list(sd.keys())
        e0 = sd["E0"]
        info["E0_shape"] = tuple(e0.shape)
        expected = (len(warm_users) + len(warm_items), DIM)
        if tuple(e0.shape) != expected:
            raise RuntimeError(f"E0 shape {tuple(e0.shape)} != expected {expected}")
        if load_attempt.get("state_dict_keys") not in (None, ["E0"]):
            pass

        # 5) 稀疏归一化邻接（scipy）+ 传播（本地复现，不导入历史源码）
        import scipy.sparse as sp
        import torch as th
        U, I = len(warm_users), len(warm_items)
        us = np.array([self._user_loc[user_idx_to_bx[u]] for u, _ in pos_pairs], dtype=np.int64)
        its = np.array([self._item_loc[book_idx_to_bx[b]] for _, b in pos_pairs], dtype=np.int64)
        rows = np.concatenate([us, its + U])
        cols = np.concatenate([its + U, us])
        data = np.ones(len(rows), dtype=np.float32)
        A = sp.coo_matrix((data, (rows, cols)), shape=(U + I, U + I)).tocsr()
        A = A + sp.identity(A.shape[0], format="csr")
        deg = np.asarray(A.sum(axis=1)).ravel()
        dinv = (1.0 / np.sqrt(deg)).astype(np.float32)
        An = sp.diags(dinv) @ A @ sp.diags(dinv)
        An = An.tocoo()
        idx = th.tensor(np.vstack([An.row, An.col]), dtype=torch.long)
        val = th.tensor(An.data, dtype=torch.float32)
        An_t = th.sparse_coo_tensor(idx, val, tuple(An.shape)).coalesce()

        E0 = th.tensor(np.asarray(e0, dtype=np.float32))
        es = [E0]
        E = E0
        for _ in range(LAYERS):
            E = th.sparse.mm(An_t, E)
            es.append(E)
        self._E = th.stack(es).mean(0).numpy().astype(np.float32)   # (U+I, 64)
        info["propagation"] = {"layers": LAYERS, "mean_of": "E0..E2",
                               "E_shape": tuple(self._E.shape)}
        info["load_seconds"] = round(time.perf_counter() - t0, 3)
        self._load_info = info
        self._loaded = True

    # ---------------- 推理 ----------------
    def recommend(self, request: RecommendRequest) -> AdapterResponse:
        prep = self.validate_request(request)
        if prep is not None:
            return prep
        self._load()
        t0 = time.perf_counter()
        try:
            bx_user = int(str(request.user_id))
        except ValueError:
            return AdapterResponse(status="INVALID_INPUT",
                                   error_message=f"user_id not numeric: {request.user_id!r}",
                                   meta={"model_id": self.model_id})
        meta_base = {"mode": "offline_graph_inner_product", "load_info": self._load_info}
        u_loc = self._user_loc.get(bx_user)
        if u_loc is None:
            return AdapterResponse(status=ERROR_UNKNOWN_USER,
                                   error_message=f"bx_user_id {bx_user} 不在 LightGCN 训练图内（冷用户，按协议回退 Popularity）",
                                   meta=meta_base)
        U = self._load_info["n_users_graph"]
        e_u = self._E[u_loc]
        items_E = self._E[U:]                      # (I, 64)
        scores = items_E @ e_u                     # (I,)
        exclude: Set[int] = set(self._user_interacted.get(bx_user, set()))
        for b in (request.exclude_book_ids or []):
            try:
                exclude.add(int(str(b)))
            except ValueError:
                pass
        cand_idx = [i for i, bx in enumerate(self._warm_item_bx.tolist())
                    if bx not in exclude]
        if not cand_idx:
            return AdapterResponse(status="NO_CANDIDATES",
                                   error_message="all warm books excluded",
                                   meta=meta_base)
        cand_scores = scores[np.array(cand_idx, dtype=np.int64)]
        cand_books = self._warm_item_bx[np.array(cand_idx, dtype=np.int64)]
        order = np.lexsort((cand_books, -cand_scores))[: request.top_k]
        items = [RecommendationResult(
            model_id=self.model_id, model_version=self.model_version,
            user_id=str(bx_user), user_id_type="bx_user_id",
            book_id=str(int(cand_books[i])), book_id_type="bx_book_id",
            score=float(cand_scores[i]), rank=k + 1,
            candidate_source="lightgcn_graph_inner_product",
            recommendation_reason=f"lightgcn_emb64_L2; excluded_train_interacted={len(self._user_interacted.get(bx_user, set()))}")
            for k, i in enumerate(order)]
        meta = dict(meta_base)
        meta.update({
            "n_candidates_after_exclusion": int(len(cand_idx)),
            "excluded_train_interacted": len(self._user_interacted.get(bx_user, set())),
            "returned": len(items),
            "score_min": float(cand_scores.min()), "score_max": float(cand_scores.max()),
            "query_seconds": round(time.perf_counter() - t0, 4),
        })
        return self.finalize(items, meta)
