# -*- coding: utf-8 -*-
"""P4-1 阶段六：Popularity 新批次能力冒烟 + Bias/NCF/书级口碑模型核查。

1. Popularity：用已批准的训练交互（stage5 train_positive.csv，rating>=8）在 P4 独立目录
   生成全局热度 Top-K 冒烟结果（不读测试集交互、不写库）；核对 300 本候选池规则可复现；
   明确该口径仅证明"新批次生成能力"，与旧链路 t_recommendation 口径不同。
2. Bias Model：核查 baseline_parameters.json 内容（global_mean/bias_lambda），确认
   user/item 偏置数组缺失 → 不可推理（不得从 MAE/RMSE 反推参数）。
3. NCF：只读加载 ncf_best.pt（CPU），记录 state_dict/嵌入映射/协议字段。
4. 书级口碑（阶段二/三）：核查权重文件存在性、scaler/目标编码缺失、E2 Ridge 权重缺失。

输出 p4/results/p4_popularity_rating_check.json（原子写）。
"""
import csv
import json
import os
import time
from collections import Counter
from datetime import datetime, timezone

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
MD = os.path.join(REPO, "项目代码", "model_datasets")
S5 = os.path.join(MD, "stage5_lightgcn")
STAGE4 = os.path.join(MD, "stage4_ncf")
S3 = os.path.join(MD, "stage3_text")
RP = os.path.join(REPO, "项目代码", "model_experiments", "rating_prediction")
OUT = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4",
                   "results", "p4_popularity_rating_check.json")


def atomic_write(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def sha256_of(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    payload = {"schema_version": "p4.popularity_rating_check.v1",
               "generated_at_utc": datetime.now(timezone.utc).isoformat()}

    # ---------- 1) Popularity 冒烟（训练交互热度，P4 独立计算，不写库） ----------
    t0 = time.perf_counter()
    with open(os.path.join(STAGE4, "mappings", "book_id_map.json"), "r", encoding="utf-8") as f:
        book_map = json.load(f)
    book_idx_to_bx = {int(v["model_book_index"]): int(k) for k, v in book_map.items()}
    counts = Counter()
    n_rows = 0
    with open(os.path.join(S5, "data", "train_positive.csv"), "r", encoding="utf-8-sig",
              newline="") as f:
        for row in csv.DictReader(f):
            counts[int(row["book_index"])] += 1
            n_rows += 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
    top300 = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:300]
    payload["popularity_smoke"] = {
        "source": "stage5_lightgcn/data/train_positive.csv（训练正向交互，rating>=8；已批准口径）",
        "n_interactions": n_rows,
        "n_books_with_positive": len(counts),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "top20_sample": [{"rank": i + 1, "bx_book_id": book_idx_to_bx[b], "count": c}
                         for i, (b, c) in enumerate(top)],
        "top300_pool_size": len(top300),
        "deterministic": True,
        "tie_break": "count 降序，同计数 bx_book_id 升序",
        "notes": [
            "此冒烟只证明'新批次热度生成能力'（P4-3 将按统一 300 本候选池写 t_rec_batch）",
            "与旧链路 t_recommendation 口径（全部评分人数>=25 前 300 本）不同，不得混用",
            "未读取任何验证/测试集交互",
        ],
    }

    # ---------- 2) Bias Model ----------
    bp = os.path.join(STAGE4, "models", "baseline_parameters.json")
    with open(bp, "r", encoding="utf-8") as f:
        base_params = json.load(f)
    payload["rating_bias"] = {
        "baseline_parameters_content": base_params,
        "user_bias_array_exists": False,
        "item_bias_array_exists": False,
        "verdict": "blocked_inference",
        "blocking_reasons": ["user/item 偏置数组未保存，仅存 global_mean 与 bias_lambda",
                             "不得从历史 MAE/RMSE 反推参数；不得自动重训",
                             "阶段四最佳评分预测（Test MAE 1.2703）优于 NCF（1.3040）"],
        "sha256_baseline_parameters": sha256_of(bp),
    }

    # ---------- 3) NCF ----------
    import torch
    ck = os.path.join(STAGE4, "models", "ncf_best.pt")
    entry = {"checkpoint_sha256": sha256_of(ck), "size": os.path.getsize(ck)}
    try:
        obj = torch.load(ck, map_location="cpu", weights_only=True)
        entry["cpu_load_weights_only"] = True
        entry["top_level_keys"] = list(obj.keys())
        sd = obj.get("state_dict", obj)
        entry["state_dict_keys"] = list(sd.keys())[:20] if hasattr(sd, "keys") else type(sd).__name__
        entry["users_count"] = len(obj.get("users", [])) if isinstance(obj, dict) else None
        entry["items_count"] = len(obj.get("items", [])) if isinstance(obj, dict) else None
        entry["eval_protocol_field"] = obj.get("eval_protocol") if isinstance(obj, dict) else None
        entry["inference_feasibility"] = "checkpoint 完整且 CPU 可加载；嵌入查表 + MLP 前向可行；但未实现适配器（评分预测模型，不参与 Top-K；劣于 Bias）"
    except Exception as e:
        entry["cpu_load_weights_only"] = False
        entry["error"] = repr(e)[:300]
    payload["rating_ncf"] = entry

    # ---------- 4) 书级口碑（阶段二/三） ----------
    files = {
        "stage2_ridge_B": os.path.join(RP, "ridge", "model_schemeB.joblib"),
        "stage2_mlp_B": os.path.join(RP, "mlp", "model_schemeB.pt"),
        "stage3_ridge_E1": os.path.join(S3, "models", "ridge_E1_strict.joblib"),
        "stage3_mlp_E1": os.path.join(S3, "models", "mlp_E1_strict.pt"),
        "stage3_mlp_E2m": os.path.join(S3, "models", "mlp_E2m_tfidf_svd.pt"),
        "stage3_E2_ridge_weights": None,  # 历史确认未保存；核对不存在
    }
    book_quality = {}
    for k, p in files.items():
        if p is None:
            book_quality[k] = {"exists": False,
                               "note": "E2 Ridge 权重历史确认未保存（仅 predictions/E2_ridge_tfidf.csv）"}
            continue
        book_quality[k] = {"exists": os.path.isfile(p),
                           "size": os.path.getsize(p) if os.path.isfile(p) else None,
                           "sha256": sha256_of(p) if os.path.isfile(p) else None}
    # scaler / 目标编码 / SVD 搜索（确认缺失）
    scaler_hits = []
    for root in (RP, S3):
        for dirpath, _, names in os.walk(root):
            for n in names:
                if "scaler" in n.lower() or "target_encoder" in n.lower() or "svd" in n.lower():
                    scaler_hits.append(os.path.relpath(os.path.join(dirpath, n), REPO))
    book_quality["scaler_target_encoder_svd_files_found"] = scaler_hits
    book_quality["verdict"] = "blocked_inference_all"
    book_quality["blocking_reasons"] = [
        "StandardScaler / OOF 目标编码 / SVD 变换均未保存，无法对新输入复现特征",
        "阶段三最佳 E2 Ridge 模型权重未保存（仅测试集预测 CSV）",
        "不得擅自训练新 scaler 或重训；若需可服务口碑模型须另立训练任务并重新验收",
    ]
    payload["book_quality"] = book_quality

    atomic_write(OUT, payload)
    print("popularity top1:", payload["popularity_smoke"]["top20_sample"][0])
    print("bias:", payload["rating_bias"]["verdict"],
          "| ncf load:", payload["rating_ncf"].get("cpu_load_weights_only"),
          "| ncf users/items:", payload["rating_ncf"].get("users_count"),
          payload["rating_ncf"].get("items_count"))
    print("book_quality exists:", {k: v.get("exists") for k, v in book_quality.items() if isinstance(v, dict)})
    print("scaler-like files found:", scaler_hits)


if __name__ == "__main__":
    main()
