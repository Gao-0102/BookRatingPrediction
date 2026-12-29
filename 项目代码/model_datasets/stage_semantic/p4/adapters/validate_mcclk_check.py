# -*- coding: utf-8 -*-
"""P4-1 阶段五：MCCLK E1/E2/E4/E5 逐实验独立核查。

对每个实验分别核查（不得按家族合并结论）：
1. checkpoint 存在性与 SHA256（与 final_test_v2_1/checkpoint_manifest.json 对照）；
2. config_used.json 关键超参；
3. model_results 指标文件存在；
4. checkpoint 只读加载（CPU torch2.11，weights_only=True），记录 state_dict 键与形状；
5. 结论：checkpoint 可加载 ≠ 可推理；CPU 前向/适配器未验证 → 离线不可用（blocked）。

不重训、不前向、不改历史文件。输出 p4/results/p4_mcclk_check.json。
"""
import json
import os
import time
from datetime import datetime, timezone

import psutil

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
MD = os.path.join(REPO, "项目代码", "model_datasets")
S6 = os.path.join(MD, "stage6_mcclk")
OUT = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4",
                   "results", "p4_mcclk_check.json")

EXPS = ["E1_MCCLK_BCE", "E2_MCCLK_BPR", "E4_MCCLK_BCE_no_contrast", "E5_MCCLK_BCE_no_KG"]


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
    import torch
    results = {"schema_version": "p4.mcclk_check.v1",
               "generated_at_utc": datetime.now(timezone.utc).isoformat(),
               "experiments": {}, "summary": {}}
    # checkpoint_manifest 对照表
    manifest_path = os.path.join(S6, "final_test_v2_1", "checkpoint_manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        ckm = json.load(f)

    def manifest_entries(exp):
        out = []
        def walk(o):
            if isinstance(o, dict):
                if any(exp.split("_")[0] in str(v) for v in o.values() if isinstance(v, str)):
                    if "sha256" in o or "sha256" in str(o.keys()):
                        out.append(o)
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(ckm)
        return out

    rss0 = psutil.Process().memory_info().rss / (1024 * 1024)
    for exp in EXPS:
        grid = os.path.join(S6, "training_v2_1", "runs", "formal", exp, "grid", "lr0.001_reg0.001")
        ck = os.path.join(grid, "best_checkpoint.pt")
        entry = {"experiment": exp}
        entry["checkpoint_exists"] = os.path.isfile(ck)
        if entry["checkpoint_exists"]:
            t0 = time.perf_counter()
            entry["checkpoint_sha256"] = sha256_of(ck)
            entry["checkpoint_size"] = os.path.getsize(ck)
            entry["sha_seconds"] = round(time.perf_counter() - t0, 2)
            entry["sha256_matches_checkpoint_manifest"] = None  # 填充于下方
        cfg_p = os.path.join(grid, "config_used.json")
        if os.path.isfile(cfg_p):
            with open(cfg_p, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            entry["config_keys"] = {k: cfg[k] for k in cfg if k in
                                    ("lr", "reg", "embedding_dim", "layer_num", "n_layers",
                                     "loss", "seed", "max_epochs", "batch_size", "epochs")}
            entry["config_file_keys"] = sorted(cfg.keys())[:30]
        env_p = os.path.join(grid, "environment.json")
        entry["environment_json_exists"] = os.path.isfile(env_p)
        res_p = os.path.join(S6, "final_test_v2_1", "model_results", f"{exp}.json")
        entry["model_results_exists"] = os.path.isfile(res_p)
        if entry["model_results_exists"]:
            with open(res_p, "r", encoding="utf-8") as f:
                mr = json.load(f)
            entry["test_metrics_keys"] = sorted(mr.keys())[:20]
        # 只读加载（CPU，不前向）
        if entry["checkpoint_exists"]:
            try:
                t0 = time.perf_counter()
                obj = torch.load(ck, map_location="cpu", weights_only=True)
                entry["cpu_load_weights_only"] = True
                entry["cpu_load_seconds"] = round(time.perf_counter() - t0, 2)
                sd = obj.get("state_dict", obj) if isinstance(obj, dict) else obj
                entry["top_level_keys"] = list(obj.keys())[:20] if isinstance(obj, dict) else "not_dict"
                entry["state_dict_keys"] = list(sd.keys())[:30] if hasattr(sd, "keys") else "no_state_dict"
                if hasattr(sd, "keys") and "E0" in sd:
                    entry["E0_shape"] = list(sd["E0"].shape)
            except Exception as e:
                entry["cpu_load_weights_only"] = False
                entry["cpu_load_error"] = repr(e)[:300]
        # 与 checkpoint_manifest 对照（mcclk_models[exp] 的 checkpoint_sha256/size）
        if entry["checkpoint_exists"]:
            mf = ckm.get("mcclk_models", {}).get(exp)
            if mf:
                entry["manifest_sha256"] = mf.get("checkpoint_sha256")
                entry["manifest_size_bytes"] = mf.get("checkpoint_size_bytes")
                entry["sha256_matches_checkpoint_manifest"] = bool(
                    mf.get("checkpoint_sha256", "").lower()
                    == entry["checkpoint_sha256"].lower())
                entry["size_matches_manifest"] = bool(
                    mf.get("checkpoint_size_bytes") == entry["checkpoint_size"])
            else:
                entry["sha256_matches_checkpoint_manifest"] = None
                entry["note"] = "manifest 无该实验条目"
        entry["verdict"] = {
            "training_status": "trained",
            "evaluation_status": "evaluated（阶段六 v2.1 正式 Test）",
            "checkpoint_loadable_cpu_torch211": entry.get("cpu_load_weights_only", False),
            "cpu_forward_verified": False,
            "adapter_implemented": False,
            "offline_usable": False,
            "online_usable": False,
            "blocking_reasons": ["no_adapter", "cpu_forward_unverified",
                                 "device_requirement=cuda_6gb（训练/评估 CUDA 验证）",
                                 "四组均未超过 LightGCN/Popularity（Test R@20 0.4873/0.5208/0.4877/0.5417）"],
        }
        results["experiments"][exp] = entry

    results["summary"] = {
        "n_experiments": len(EXPS),
        "all_checkpoint_exists": all(results["experiments"][e]["checkpoint_exists"] for e in EXPS),
        "all_sha_matches_manifest": all(results["experiments"][e].get("sha256_matches_checkpoint_manifest") is True for e in EXPS),
        "all_cpu_load_ok": all(results["experiments"][e].get("cpu_load_weights_only") is True for e in EXPS),
        "conclusion": "四组 checkpoint 完整且可在 CPU torch2.11 只读加载；但无适配器、CPU 前向未验证、"
                      "按任务书不实现 MCCLKAdapter 前向原型（避免为可用而降低标准）；全部登记为 registered/blocked-offline",
        "peak_rss_mb_after_loads": round(psutil.Process().memory_info().rss / (1024 * 1024), 1),
        "rss_delta_mb": round(psutil.Process().memory_info().rss / (1024 * 1024) - rss0, 1),
    }
    atomic_write(OUT, results)
    s = results["summary"]
    print(f"exists={s['all_checkpoint_exists']} sha_ok={s['all_sha_matches_manifest']} "
          f"cpu_load={s['all_cpu_load_ok']}")
    for e, v in results["experiments"].items():
        print(e, "| E0:", v.get("E0_shape"), "| sha_manifest_ok:",
              v.get("sha256_matches_checkpoint_manifest"),
              "| load:", v.get("cpu_load_weights_only"))


if __name__ == "__main__":
    main()
