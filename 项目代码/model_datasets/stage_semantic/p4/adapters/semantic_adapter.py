# -*- coding: utf-8 -*-
"""P4-1 阶段三：语义推荐适配器（StaticSemanticAdapter / DynamicSemanticAdapter）。

模式 A StaticSemanticAdapter：
    只读读取 P2 已保存 Top-20 CSV，按 bx_user_id 查询，保留 P2 原始排序，
    支持 Top-K 截取与排除指定图书；不重算相似度；排除后不足 K 条如实返回，
    不引入其他算法凑数；对不存在/无画像用户返回明确状态。

模式 B DynamicSemanticAdapter：
    使用 P1 图书语义向量 + P2 用户语义画像 + 映射，现场计算余弦相似度；
    候选=全部 36,044 本语义图书，排除用户训练集全部已交互图书（与 P2 协议一致，
    来源 stage4_ncf/data/interactions_train.csv），按相似度降序、同分 bx_book_id
    升序取 Top-K；不重训 MiniLM、不修改 P1/P2/P3 任何产物、不使用验证/测试行为。

两者都不是动态在线画像服务；score 为语义余弦相似度，仅在本模型内部可比。
所有历史资产只读。
"""
from __future__ import annotations

import csv
import json
import os
import time
from typing import Dict, List, Optional, Set

import numpy as np

from base_adapter import (AdapterResponse, RecommendationAdapter, RecommendRequest,
                          RecommendationResult, ERROR_NO_PROFILE, ERROR_UNKNOWN_USER)

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
SS = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic")
STAGE4 = os.path.join(REPO, "项目代码", "model_datasets", "stage4_ncf")

TOP20_CSV = os.path.join(SS, "predictions", "semantic_recommendations_top20.csv")
USER_MAP_CSV = os.path.join(SS, "mappings", "user_semantic_mapping.csv")
BOOK_MAP_CSV = os.path.join(SS, "mappings", "book_embedding_mapping.csv")
USER_EMB_NPY = os.path.join(SS, "embeddings", "user_semantic_embeddings.npy")
BOOK_EMB_NPY = os.path.join(SS, "embeddings", "book_embeddings.npy")
TRAIN_INTERACTIONS_CSV = os.path.join(STAGE4, "data", "interactions_train.csv")

MODEL_ID_STATIC = "rec.semantic_p2_top20"
MODEL_ID_DYNAMIC = "rec.semantic_p2_top20+dynamic_cosine"
MODEL_VERSION = "v1.0.0-p2"


class StaticSemanticAdapter(RecommendationAdapter):
    """模式 A：只读 P2 Top-20 文件。score=P2 已保存余弦相似度（不重算）。"""

    model_id = MODEL_ID_STATIC
    model_version = MODEL_VERSION
    score_semantics = "p2_saved_cosine_similarity_float64（仅本模型内部可比）"

    def __init__(self):
        self._loaded = False
        self._user_rows: Dict[int, slice] = {}
        self._profile_status: Dict[int, str] = {}
        self._bx = None          # bx_user_id 数组（每行）
        self._rank = None
        self._book = None
        self._score = None
        self._emb_index = None
        self._n_rows = 0

    def _load(self):
        if self._loaded:
            return
        t0 = time.perf_counter()
        # 只读解析 CSV（标准库，避免 pandas 对象列开销）
        users, statuses = [], []
        with open(USER_MAP_CSV, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                users.append(int(row["bx_user_id"]))
                statuses.append(row["status"])
        self._profile_status = dict(zip(users, statuses))

        bx_list, rank_list, book_list, score_list, emb_list = [], [], [], [], []
        with open(TOP20_CSV, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                bx_list.append(int(row["bx_user_id"]))
                rank_list.append(int(row["rank"]))
                book_list.append(str(row["bx_book_id"]))
                score_list.append(float(row["cosine_similarity"]))
                emb_list.append(int(row["embedding_index"]))
        self._bx = np.asarray(bx_list, dtype=np.int64)
        self._rank = np.asarray(rank_list, dtype=np.int32)
        self._book = np.asarray(book_list, dtype=object)
        self._score = np.asarray(score_list, dtype=np.float64)
        self._emb_index = np.asarray(emb_list, dtype=np.int64)
        self._n_rows = len(bx_list)
        # 行已按 user 分组连续（P2 生成顺序），建立 user -> 行区间
        order = np.argsort(self._bx, kind="stable")
        if not np.array_equal(order, np.arange(self._n_rows)):
            # 若文件并非按用户连续分组则退化为索引字典
            self._user_rows = {int(u): np.where(self._bx == u)[0]
                               for u in np.unique(self._bx)}
        self._load_seconds = time.perf_counter() - t0
        self._loaded = True

    def _rows_for(self, bx_user: int) -> Optional[np.ndarray]:
        if self._user_rows:
            idx = self._user_rows.get(bx_user)
            return idx
        # 连续分组：searchsorted 边界
        lo = np.searchsorted(self._bx, bx_user, side="left")
        hi = np.searchsorted(self._bx, bx_user, side="right")
        if lo >= hi:
            return None
        return np.arange(lo, hi)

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
        meta_base = {"mode": "static", "source_file": os.path.relpath(TOP20_CSV, REPO)}
        if bx_user not in self._profile_status:
            return AdapterResponse(status=ERROR_UNKNOWN_USER,
                                   error_message=f"bx_user_id {bx_user} not in user_semantic_mapping.csv",
                                   meta=meta_base)
        status = self._profile_status[bx_user]
        if status != "has_semantic_profile":
            return AdapterResponse(status=ERROR_NO_PROFILE,
                                   error_message=f"bx_user_id {bx_user} status={status}; no P2 Top-20 exists",
                                   meta=meta_base)
        rows = self._rows_for(bx_user)
        if rows is None or len(rows) == 0:
            return AdapterResponse(status=ERROR_UNKNOWN_USER,
                                   error_message=f"bx_user_id {bx_user} has status but no Top-20 rows",
                                   meta=meta_base)
        rows = rows[np.argsort(self._rank[rows], kind="stable")]  # 保留 P2 原始排序
        exclude: Set[str] = {str(b) for b in (request.exclude_book_ids or [])}
        items: List[RecommendationResult] = []
        excluded_hit = 0
        for r in rows:
            book = str(self._book[r])
            if book in exclude:
                excluded_hit += 1
                continue
            items.append(RecommendationResult(
                model_id=self.model_id, model_version=self.model_version,
                user_id=str(bx_user), user_id_type="bx_user_id",
                book_id=book, book_id_type="bx_book_id",
                score=float(self._score[r]), rank=len(items) + 1,
                candidate_source="static_p2_top20",
                recommendation_reason="semantic_profile_top20_saved_rank"))
            if len(items) >= request.top_k:
                break
        meta = dict(meta_base)
        meta.update({
            "n_source_rows": int(len(rows)),
            "excluded_by_request": excluded_hit,
            "returned": len(items),
            "short_of_top_k": max(0, request.top_k - len(items)),
            "short_reason": "exclusion_only_no_backfill" if excluded_hit else None,
            "p2_original_order_preserved": True,
            "load_seconds": round(self._load_seconds, 3),
            "query_seconds": round(time.perf_counter() - t0, 6),
        })
        return self.finalize(items, meta)


class DynamicSemanticAdapter(RecommendationAdapter):
    """模式 B：P1 图书向量 + P2 用户画像现场余弦 Top-K（协议与 P2 一致）。"""

    model_id = MODEL_ID_DYNAMIC
    model_version = MODEL_VERSION
    score_semantics = "cosine_similarity_float32_dot_of_l2_vectors（与 P2 同协议现场重算）"

    def __init__(self):
        self._loaded = False
        self._book_emb = None            # (36044, 384) float32
        self._user_emb = None            # (35306, 384) float32
        self._book_ids = None            # bx_book_id 数组（按 embedding_index 升序）
        self._profile_index_of_user: Dict[int, int] = {}
        self._profile_status: Dict[int, str] = {}
        self._interacted: Dict[int, Set[int]] = {}   # bx_user -> 训练已交互语义图书集合
        self._checks: Dict = {}

    def _load(self):
        if self._loaded:
            return
        t0 = time.perf_counter()
        self._book_emb = np.load(BOOK_EMB_NPY, mmap_mode="r")
        self._user_emb = np.load(USER_EMB_NPY, mmap_mode="r")
        # 书映射：embedding_index -> bx_book_id（文件已按 embedding_index 升序）
        emb_idx, book_ids = [], []
        with open(BOOK_MAP_CSV, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                emb_idx.append(int(row["embedding_index"]))
                book_ids.append(int(row["bx_book_id"]))
        emb_idx = np.asarray(emb_idx, dtype=np.int64)
        book_ids = np.asarray(book_ids, dtype=np.int64)
        order = np.argsort(emb_idx, kind="stable")
        self._book_ids = book_ids[order]  # 行 i = embedding_index i
        # 用户映射
        sem_rows = 0
        with open(USER_MAP_CSV, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                bx = int(row["bx_user_id"])
                self._profile_status[bx] = row["status"]
                if row["status"] == "has_semantic_profile":
                    self._profile_index_of_user[bx] = int(row["semantic_profile_index"])
                    sem_rows += 1
        # 训练已交互（全部评分交互，含 <8 与 0 分；与 P2 协议一致）。
        # interactions_train.csv 使用局部索引（user_index / book_index=model_book_index），
        # 需经 stage4 映射换回 bx_user_id / bx_book_id（只读加载映射并构建反向表）。
        with open(os.path.join(STAGE4, "mappings", "user_id_map.json"), "r",
                  encoding="utf-8") as f:
            user_map = json.load(f)          # bx_user_id(str) -> user_index(int)
        with open(os.path.join(STAGE4, "mappings", "book_id_map.json"), "r",
                  encoding="utf-8") as f:
            book_map = json.load(f)          # bx_book_id(str) -> {model_book_index,...}
        user_index_to_bx = {int(v): int(k) for k, v in user_map.items()}
        book_index_to_bx = {int(v["model_book_index"]): int(k) for k, v in book_map.items()}
        semantic_books = set(self._book_ids.tolist())
        n_pairs = 0
        unmapped = 0
        with open(TRAIN_INTERACTIONS_CSV, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                u = user_index_to_bx.get(int(row["user_index"]))
                b = book_index_to_bx.get(int(row["book_index"]))
                n_pairs += 1
                if u is None or b is None:
                    unmapped += 1
                    continue
                if b in semantic_books:
                    self._interacted.setdefault(u, set()).add(b)
        self._n_semantic_books = int(self._book_emb.shape[0])
        self._checks = {
            "book_emb_shape": tuple(self._book_emb.shape),
            "user_emb_shape": tuple(self._user_emb.shape),
            "n_book_mapping_rows": int(len(self._book_ids)),
            "n_has_semantic_profile_users": sem_rows,
            "emb_rows_match_profile_users": bool(
                self._user_emb.shape[0] == sem_rows),
            "train_interaction_pairs": n_pairs,
            "train_pairs_unmapped": unmapped,
            "users_with_semantic_interacted": len(self._interacted),
            "semantic_interacted_pairs_total": sum(len(s) for s in self._interacted.values()),
        }
        self._load_seconds = time.perf_counter() - t0
        self._loaded = True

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
        meta_base = {"mode": "dynamic", "protocol": "p2_same_candidates_exclusion_tiebreak"}
        if bx_user not in self._profile_status:
            return AdapterResponse(status=ERROR_UNKNOWN_USER,
                                   error_message=f"bx_user_id {bx_user} not in user_semantic_mapping.csv",
                                   meta=meta_base)
        status = self._profile_status[bx_user]
        if status != "has_semantic_profile":
            return AdapterResponse(status=ERROR_NO_PROFILE,
                                   error_message=f"bx_user_id {bx_user} status={status}",
                                   meta=meta_base)
        pi = self._profile_index_of_user[bx_user]
        uvec = np.asarray(self._user_emb[pi], dtype=np.float32)
        uvec = uvec / max(float(np.linalg.norm(uvec)), 1e-12)  # 冗余 L2（P2 已归一）
        # 余弦 = 点积（向量已 L2 归一化）；float32 与 P2 GPU 同精度
        scores = np.asarray(self._book_emb, dtype=np.float32) @ uvec  # (36044,)
        interacted = self._interacted.get(bx_user, set())
        exclude_ids: Set[int] = set(interacted)
        for b in (request.exclude_book_ids or []):
            try:
                exclude_ids.add(int(str(b)))
            except ValueError:
                pass
        candidate_mask = np.ones(self._n_semantic_books, dtype=bool)
        if exclude_ids:
            book_pos = {int(b): i for i, b in enumerate(self._book_ids.tolist())}
            for b in exclude_ids:
                if b in book_pos:
                    candidate_mask[book_pos[b]] = False
        cand_idx = np.nonzero(candidate_mask)[0]
        cand_scores = scores[cand_idx]
        cand_books = self._book_ids[cand_idx]
        # 相似度降序；同分 bx_book_id 升序（= embedding_index 升序）
        order = np.lexsort((cand_books, -cand_scores))[: request.top_k]
        items = [RecommendationResult(
            model_id=self.model_id, model_version=self.model_version,
            user_id=str(bx_user), user_id_type="bx_user_id",
            book_id=str(int(cand_books[i])), book_id_type="bx_book_id",
            score=float(cand_scores[i]), rank=k + 1,
            candidate_source="dynamic_cosine_p1p2",
            recommendation_reason=f"semantic_cosine; excluded_train_interacted={len(interacted)}")
            for k, i in enumerate(order)]
        meta = dict(meta_base)
        meta.update({
            "n_candidates_after_exclusion": int(len(cand_idx)),
            "excluded_train_interacted": len(interacted),
            "excluded_by_request": len(exclude_ids) - len(interacted),
            "returned": len(items),
            "score_min": float(cand_scores.min()) if len(cand_scores) else None,
            "score_max": float(cand_scores.max()) if len(cand_scores) else None,
            "asset_checks": self._checks,
            "load_seconds": round(self._load_seconds, 3),
            "query_seconds": round(time.perf_counter() - t0, 6),
        })
        return self.finalize(items, meta)
