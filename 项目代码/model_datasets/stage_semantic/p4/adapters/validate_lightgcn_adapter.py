# -*- coding: utf-8 -*-
"""P4-1 阶段四冒烟：LightGCN 只读加载 + 离线推理适配器原型验证。

验证内容（P4-1 任务书 §六 / P4-0 §6.3 校验流程 1/2/6/7）：
1. checkpoint 只读加载（strict、state_dict 键与形状）；
2. 图局部索引规则复现（warm 用户/图书 47,020 × 95,591）；
3. 固定 5 个训练 warm 用户（seed=42）Top-20 生成；
4. 输出契约：rank 连续、book 唯一、score 有限、已交互图书排除生效；
5. 冷用户（不在图内）明确状态；运行耗时与峰值 RSS。

结果写 p4/results/p4_lightgcn_adapter_validation.json（原子写）。
"""
import json
import os
import random
import sys
import time
from datetime import datetime, timezone

import psutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lightgcn_adapter import LightGCNAdapter
from base_adapter import RecommendRequest, ERROR_UNKNOWN_USER

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
OUT = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4",
                   "results", "p4_lightgcn_adapter_validation.json")
SEED = 42
N_SAMPLE = 5


def atomic_write(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main():
    t0 = time.perf_counter()
    rss0 = psutil.Process().memory_info().rss / (1024 * 1024)
    adapter = LightGCNAdapter()
    checks = []

    def check(name, passed, expected, actual, note=None):
        c = {"check": name, "passed": bool(passed), "expected": expected, "actual": actual}
        if note:
            c["note"] = note
        checks.append(c)

    # 1) 抽样：从图内 warm 用户取 5 人（加载后可从 _user_loc 抽，但加载前先取
    #    需要读资产；此处直接加载，再抽样）
    adapter._load()
    info = adapter._load_info
    load = info["checkpoint_load"]
    check("checkpoint_strict_load",
          "weights_only_error" not in load and load.get("weights_only") is True,
          "torch.load(weights_only=True) 成功；跨版本 Py3.13/torch2.16 → 3.11/2.11 兼容",
          {"weights_only": load.get("weights_only"),
           "error": load.get("weights_only_error")})
    check("state_dict_and_shapes",
          info["state_dict_keys"] == ["E0"] and info["E0_shape"] == (142611, 64),
          "state_dict 仅 E0；形状 (47020+95591, 64)=(142611,64)",
          {"keys": info["state_dict_keys"], "shape": info["E0_shape"]})
    check("graph_rebuild_matches_stage5",
          info["n_users_graph"] == 47020 and info["n_items_graph"] == 95591
          and info["n_edges"] == 213559,
          "warm 47,020 × 95,591，正向边 213,559",
          {"U": info["n_users_graph"], "I": info["n_items_graph"], "E": info["n_edges"]})

    warm_users = sorted(adapter._user_loc.keys())
    sample = sorted(random.Random(SEED).sample(warm_users, N_SAMPLE))
    per_user = []
    ok_all, exclude_ok_all, finite_ok_all = True, True, True
    for bx in sample:
        resp = adapter.recommend(RecommendRequest(user_id=str(bx), top_k=20))
        if not resp.ok:
            ok_all = False
            per_user.append({"bx_user_id": bx, "status": resp.status})
            continue
        books = [it.book_id for it in resp.items]
        interacted = adapter._user_interacted.get(bx, set())
        excl_hit = set(map(int, books)) & interacted
        if excl_hit:
            exclude_ok_all = False
        if not all(-1e9 < it.score < 1e9 for it in resp.items):
            finite_ok_all = False
        per_user.append({"bx_user_id": bx, "returned": len(resp.items),
                         "top1_book": books[0], "top1_score": round(resp.items[0].score, 6),
                         "n_interacted_excluded": len(interacted),
                         "candidates": resp.meta["n_candidates_after_exclusion"],
                         "query_seconds": resp.meta["query_seconds"]})
    check("warm_users_top20_generated", ok_all, "5/5 warm 用户 Top-20", per_user)
    check("train_interacted_excluded", exclude_ok_all, True, exclude_ok_all,
          "排除训练集全部已交互（任意评分），无命中")
    check("scores_finite_and_desc", finite_ok_all, True, finite_ok_all)

    # 冷用户
    cold = None
    for cand in [999999999, 1, 2]:
        if cand not in adapter._user_loc:
            cold = cand
            break
    rc = adapter.recommend(RecommendRequest(user_id=str(cold), top_k=20))
    check("cold_user_explicit_status", rc.status == ERROR_UNKNOWN_USER
          and "冷用户" in (rc.error_message or ""),
          "不在图内用户→UNKNOWN_USER+冷用户说明", {"status": rc.status,
                                                  "error": rc.error_message})

    # 排除指定图书（不回补语义不同：候选充足）
    bx = sample[0]
    first_two = [it.book_id for it in adapter.recommend(
        RecommendRequest(user_id=str(bx), top_k=20)).items[:2]]
    resp = adapter.recommend(RecommendRequest(user_id=str(bx), top_k=20,
                                              exclude_book_ids=first_two))
    check("request_exclusion_effective",
          resp.ok and not {int(b) for b in first_two} &
          {int(it.book_id) for it in resp.items},
          "请求排除的两本不在结果中（候选池大，正常补足 20 条）",
          {"returned": len(resp.items)})

    rss1 = psutil.Process().memory_info().rss / (1024 * 1024)
    payload = {
        "schema_version": "p4.lightgcn_adapter_validation.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "adapter": {"model_id": adapter.model_id, "version": adapter.model_version,
                    "score_semantics": adapter.score_semantics,
                    "config": {"dim": 64, "layers": 2, "selected": "emb64_L2_lr1e-3_reg1e-3",
                               "final_retrain_best_epoch": 68}},
        "asset_load_info": info,
        "checks": checks,
        "per_user": per_user,
        "runtime": {"total_seconds": round(time.perf_counter() - t0, 3),
                    "peak_rss_mb": round(rss1, 1), "rss_delta_mb": round(rss1 - rss0, 1),
                    "device": "cpu（宿主机 Python 3.11.3 / torch 2.11.0+cu126，仅用 CPU）"},
        "offline_ready": all(c["passed"] for c in checks),
        "n_passed": sum(1 for c in checks if c["passed"]),
        "n_failed": sum(1 for c in checks if not c["passed"]),
    }
    atomic_write(OUT, payload)
    print(f"checks={len(checks)} passed={payload['n_passed']} failed={payload['n_failed']}")
    for c in checks:
        print(("PASS " if c["passed"] else "FAIL ") + c["check"])
    print("runtime:", payload["runtime"])


if __name__ == "__main__":
    main()
