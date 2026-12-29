#!/usr/bin/env python
"""Assemble p2_metadata.json from actual P2 outputs and environment."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage-dir", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    root = Path(args.stage_dir).resolve()
    out = Path(args.output).resolve()
    if out.exists():
        print("OUTPUT_EXISTS", out, file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    audit = json.loads((root / "results/p2_profile_audit.json").read_text(encoding="utf-8"))
    user_cov = json.loads((root / "results/semantic_user_coverage.json").read_text(encoding="utf-8"))
    top_stats = json.loads((root / "results/p2_top20_stats.json").read_text(encoding="utf-8"))
    cand_cov = json.loads((root / "results/semantic_candidate_coverage.json").read_text(encoding="utf-8"))
    val = json.loads((root / "results/p2_validation_report.json").read_text(encoding="utf-8"))
    p1_meta = json.loads((root / "results/embedding_metadata.json").read_text(encoding="utf-8"))
    model_manifest = json.loads((root / "results/model_download_manifest.json").read_text(encoding="utf-8"))

    import torch
    env = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "torch": torch.__version__,
        "torch_cuda_version": torch.version.cuda,
        "cuda_available": bool(torch.cuda.is_available()),
        "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "numpy": np.__version__,
        "host_ram_total_gb": round(psutil.virtual_memory().total / 1024**3, 3),
        "dependencies_changed": False,
        "new_packages_installed": [],
    }

    files = [
        "configs/p2_config.json",
        "embeddings/user_semantic_embeddings.npy",
        "mappings/user_semantic_mapping.csv",
        "predictions/semantic_recommendations_top20.csv",
        "results/semantic_user_coverage.json",
        "results/semantic_candidate_coverage.json",
        "results/semantic_eval_candidate_coverage.csv",
        "results/p2_profile_audit.json",
        "results/p2_top20_stats.json",
        "results/p2_validation_report.json",
    ]
    outputs = {}
    for rel in files:
        p = root / rel
        outputs[rel] = {"size_bytes": p.stat().st_size, "sha256": sha256_file(p)}

    metadata = {
        "experiment": config["experiment"],
        "status": "completed_p2_pending_human_acceptance",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "p1_model": {
            "repo_id": p1_meta["model"]["repo_id"],
            "resolved_commit": p1_meta["model"]["resolved_commit"],
            "model_manifest": str(root / "results/model_download_manifest.json"),
            "p1_embedding_metadata": str(root / "results/embedding_metadata.json"),
            "p1_book_embeddings": str(root / "embeddings/book_embeddings.npy"),
            "p1_book_embedding_sha256": audit["inputs"]["p1_embeddings"]["sha256"],
            "p1_book_mapping_sha256": audit["inputs"]["p1_mapping"]["sha256"],
            "p1_manifest_sha256": audit["inputs"]["p1_manifest"]["sha256"],
            "model_commit_from_download_manifest": model_manifest["resolved_commit"],
        },
        "config": config,
        "environment": env,
        "data_usage": {
            "profile_build_positive_source": "stage5_lightgcn/data/train_positive.csv (rating>=8)",
            "profile_build_excludes_validation_test": True,
            "train_interaction_exclusion_source": "stage4_ncf/data/interactions_train.csv (all ratings)",
            "validation_test_used_for": "fixed candidate coverage statistics only; not for profiles or metrics",
            "validation_test_candidates_modified": False,
            "negative_resampling_performed": False,
            "ranking_metrics_computed": False,
        },
        "input_files": audit["inputs"],
        "candidate_files": {
            "validation": {
                "path": cand_cov["fixed_stage5_candidate_sets"]["validation"]["candidate_file"],
                "sha256": cand_cov["fixed_stage5_candidate_sets"]["validation"]["candidate_file_sha256"],
                "protocol": "1 positive + 99 negatives = 100 candidates; unchanged",
            },
            "test": {
                "path": cand_cov["fixed_stage5_candidate_sets"]["test"]["candidate_file"],
                "sha256": cand_cov["fixed_stage5_candidate_sets"]["test"]["candidate_file_sha256"],
                "protocol": "1 positive + 99 negatives = 100 candidates; unchanged",
            },
        },
        "profile_summary": user_cov,
        "top20_summary": {
            "candidate_universe": top_stats["candidate_universe"],
            "exclusion": top_stats["exclusion"],
            "users": top_stats["users"],
            "recommendations": top_stats["recommendations"],
            "timing": top_stats["timing"],
            "memory": top_stats["memory"],
            "batch_size": top_stats["config"]["batch_size"],
            "device": top_stats["config"]["device"],
        },
        "candidate_coverage_summary": {
            "semantic_universe": cand_cov["semantic_universe"],
            "validation_all_users": cand_cov["fixed_stage5_candidate_sets"]["validation"]["all_users"],
            "test_all_users": cand_cov["fixed_stage5_candidate_sets"]["test"]["all_users"],
            "validation_warm_users": cand_cov["fixed_stage5_candidate_sets"]["validation"]["warm_users"],
            "test_warm_users": cand_cov["fixed_stage5_candidate_sets"]["test"]["warm_users"],
            "validation_cold_users": cand_cov["fixed_stage5_candidate_sets"]["validation"]["cold_users"],
            "test_cold_users": cand_cov["fixed_stage5_candidate_sets"]["test"]["cold_users"],
            "metrics_computed": False,
        },
        "validation": {
            "status": val["status"],
            "checks_total": val["checks_total"],
            "checks_passed": val["checks_passed"],
            "checks_failed": val["checks_failed"],
            "report_path": str(root / "results/p2_validation_report.json"),
        },
        "outputs": outputs,
        "notes": [
            "语义候选集为 36,044 本 P1 有简介图书，不等于全库 270,997 本，也不等于阶段四 149,734 本完整候选空间。",
            "全语义目录 Top-20 对 35,306 名有效画像用户全部生成 20 条；阶段五固定 100 候选集中有 1,056/5,197（验证）与 1,122/5,200（测试）名用户可用语义候选不足 20 本。",
            "P2 未计算 Recall/NDCG，未重抽负样本，未将语义候选与 LightGCN/Popularity 做最终对比；P3 需处理候选语义缺失与公平评估口径。",
            "未修改阶段一至阶段六、阶段七、数据库、API、前端、Docker 或 cinelab。",
        ],
    }
    with out.open("x", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    print("P2_METADATA_OK", out, out.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
