# -*- coding: utf-8 -*-
"""P4-1 阶段二：统一推荐适配器接口（RecommendationAdapter）。

设计要点（对应 P4-1 任务书 §四 / P4-0 p4_model_registry_design.md §6.3 校验流程）：

1. 统一输入契约 RecommendRequest / 统一输出契约 RecommendationResult；
2. 用户 ID 与图书 ID 必须显式携带类型（bx_user_id / platform_user_id；bx_book_id），
   禁止把局部索引（user_index / semantic_profile_index / embedding_index /
   model_book_index）当作对外 ID；
3. 不同模型的 score 含义不同（LightGCN/MCCLK 内积、语义余弦相似度、Popularity 计数、
   NCF/Bias 评分预测值），**禁止跨模型混合排序或融合**；本阶段不实现跨模型分数融合；
4. 异常处理 fail-closed：适配器内部错误返回明确错误状态，不静默回退、不伪造结果；
5. 所有历史资产只读；验证/测试集标签不参与任何适配器逻辑。

本模块只定义接口与校验逻辑，不加载任何模型。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# ID 空间常量（P4-0 问题 6 / 设计说明书 §6）
# ---------------------------------------------------------------------------
USER_ID_TYPES = ("bx_user_id", "platform_user_id")
BOOK_ID_TYPES = ("bx_book_id",)
# 以下为模型内部索引空间，禁止作为适配器对外输入/输出 ID
INTERNAL_INDEX_SPACES = (
    "user_index", "semantic_profile_index", "embedding_index", "model_book_index",
)

ERROR_OK = "OK"
ERROR_UNKNOWN_USER = "UNKNOWN_USER"
ERROR_NO_PROFILE = "NO_SEMANTIC_PROFILE"
ERROR_MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
ERROR_INVALID_INPUT = "INVALID_INPUT"
ERROR_INTERNAL = "INTERNAL_ERROR"


@dataclass
class RecommendRequest:
    """统一输入。user_id/book_id 必须携带类型；内部索引一律拒绝。"""
    user_id: str
    user_id_type: str = "bx_user_id"
    top_k: int = 20
    exclude_book_ids: Optional[List[str]] = None
    recommendation_context: Dict = field(default_factory=dict)

    def validate(self) -> Optional[str]:
        if self.user_id_type not in USER_ID_TYPES:
            return f"invalid user_id_type={self.user_id_type!r}; allowed={USER_ID_TYPES}"
        if not str(self.user_id):
            return "user_id is empty"
        if self.user_id_type != "bx_user_id":
            # platform_user_id 体系尚未建立（P4-0 问题 6）：当前一律拒绝，不猜测映射
            return "platform_user_id space not established yet; only bx_user_id supported in P4-1"
        if not isinstance(self.top_k, int) or self.top_k < 1 or self.top_k > 100:
            return f"top_k must be int in [1,100], got {self.top_k!r}"
        if self.exclude_book_ids is not None and not isinstance(self.exclude_book_ids, list):
            return "exclude_book_ids must be a list of bx_book_id strings"
        return None


@dataclass
class RecommendationResult:
    """统一输出（一条推荐）。score 语义随模型不同，必须与 model_id 一起解读。"""
    model_id: str
    model_version: str
    user_id: str
    user_id_type: str
    book_id: str
    book_id_type: str = "bx_book_id"
    score: Optional[float] = None
    rank: Optional[int] = None
    candidate_source: str = ""          # e.g. static_p2_top20 / dynamic_cosine / popularity_train_counts
    recommendation_reason: str = ""     # 人类可读理由（如 semantic_cosine, popularity_count）
    is_fallback: bool = False
    fallback_reason: Optional[str] = None


@dataclass
class AdapterResponse:
    """适配器统一返回：items + 状态。失败时 items 为空且 status != OK。"""
    status: str = ERROR_OK
    error_message: Optional[str] = None
    items: List[RecommendationResult] = field(default_factory=list)
    meta: Dict = field(default_factory=dict)   # 运行耗时、来源版本、注意事项等

    @property
    def ok(self) -> bool:
        return self.status == ERROR_OK


class RecommendationAdapter:
    """推荐适配器统一接口。所有具体适配器必须实现 recommend()。

    子类契约：
    - 只读使用历史资产；不得修改任何历史文件；
    - 不得读取验证/测试集交互来生成推荐（热度/画像只允许来自训练交互）；
    - score 不可跨模型比较：实现必须在 meta.score_semantics 中写明分数含义；
    - 异常 fail-closed：捕获内部异常后返回 ERROR_INTERNAL，不抛裸异常给调用方。
    """

    model_id: str = "unknown"
    model_version: str = "unknown"
    # score 语义说明（必填）：例如 "cosine_similarity_[-1,1]" / "interaction_count" /
    # "inner_product_unbounded"
    score_semantics: str = "UNDEFINED"

    def recommend(self, request: RecommendRequest) -> AdapterResponse:
        raise NotImplementedError

    # ------------------------------------------------------------------
    # 公共校验/工具（子类复用）
    # ------------------------------------------------------------------
    def validate_request(self, request: RecommendRequest) -> Optional[AdapterResponse]:
        err = request.validate()
        if err is not None:
            return AdapterResponse(status=ERROR_INVALID_INPUT, error_message=err,
                                   meta={"model_id": self.model_id})
        return None

    @staticmethod
    def check_scores_finite(results: List[RecommendationResult]) -> Optional[str]:
        for r in results:
            if r.score is not None and not math.isfinite(r.score):
                return f"non-finite score for book {r.book_id}"
        return None

    @staticmethod
    def check_ranks(results: List[RecommendationResult]) -> Optional[str]:
        ranks = [r.rank for r in results if r.rank is not None]
        if ranks and sorted(ranks) != list(range(1, len(ranks) + 1)):
            return f"ranks not contiguous from 1: {ranks[:10]}..."
        return None

    @staticmethod
    def check_book_unique(results: List[RecommendationResult]) -> Optional[str]:
        ids = [r.book_id for r in results]
        if len(ids) != len(set(ids)):
            return "duplicate book_id in results"
        return None

    def finalize(self, results: List[RecommendationResult], meta: Dict) -> AdapterResponse:
        """统一输出校验（rank 连续、book 唯一、score 有限），失败返回 ERROR_INTERNAL。"""
        for check_name, fn in (("ranks", self.check_ranks),
                               ("book_unique", self.check_book_unique),
                               ("scores_finite", self.check_scores_finite)):
            err = fn(results)
            if err is not None:
                return AdapterResponse(status=ERROR_INTERNAL, error_message=err,
                                       meta={"model_id": self.model_id,
                                             "failed_check": check_name})
        meta = dict(meta)
        meta["model_id"] = self.model_id
        meta["model_version"] = self.model_version
        meta["score_semantics"] = self.score_semantics
        return AdapterResponse(status=ERROR_OK, items=results, meta=meta)
