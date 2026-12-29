# -*- coding: utf-8 -*-
"""P4-1 阶段一：模型资产统一登记清单构建。

- 依据 P4-0 `p4_model_registry_design.md` §5 的 18 条登记建议逐模型核查；
- 任务书建议 model_id（rec.semantic_v1 / pred.bias_v1 / pred.ncf_v1 / pred.book_quality_v1）
  作为 `aliases` 记录，主 model_id 沿用 P4-0 已确立的 `<业务域>.<模型简称>` 命名；
- 所有哈希取自审计前快照（p4_1_snapshot_before.json），不重复读盘；
- 输出原子写：manifests/<model_id>/<version>.json、model_registry.json、
  model_asset_manifest.json、checks/p4_1_asset_existence_check.json。
"""
import json
import os
import sys
from datetime import datetime, timezone

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
MD = "项目代码/model_datasets"
P4 = os.path.join(REPO, MD, "stage_semantic", "p4")
SNAP = os.path.join(P4, "results", "p4_1_snapshot_before.json")

SNAP_FILES = None


def _load_snapshot():
    global SNAP_FILES
    with open(SNAP, "r", encoding="utf-8") as f:
        SNAP_FILES = {e["path"]: e for e in json.load(f)["files"] if "sha256" in e}


_load_snapshot()


def sha(rel):
    e = SNAP_FILES.get(rel)
    return e["sha256"] if e else None


def size(rel):
    e = SNAP_FILES.get(rel)
    return e["size"] if e else None


def art(role, rel, note=None):
    a = {"role": role, "path": rel, "size_bytes": size(rel), "sha256": sha(rel),
         "exists": rel in SNAP_FILES}
    if note:
        a["note"] = note
    return a


def dir_arts(role, rel_dir):
    out = []
    for p in SNAP_FILES:
        if p.startswith(rel_dir + "/") and os.path.isfile(os.path.join(REPO, p)):
            out.append(art(role, p))
    return sorted(out, key=lambda a: a["path"])


DEP = {
    "stage2_3_host": {"python": "3.11.3", "numpy": "2.2.6", "pandas": "2.2.2",
                      "scikit-learn": "1.7.0", "torch": "2.11.0+cu126"},
    "stage4_host": {"python": "3.11.3", "torch": "2.11.0+cu126", "numpy": "2.2.6"},
    "stage5_train": {"python": "3.13.14", "torch": "2.16.0+cpu", "numpy": "2.5.5"},
    "stage6_host": {"python": "3.11.3", "torch": "2.11.0+cu126", "numpy": "2.2.6",
                    "cuda": "12.6"},
    "semantic_host": {"python": "3.11.3", "torch": "2.11.0+cu126",
                      "transformers": "5.8.0", "numpy": "2.2.6",
                      "sentence-transformers": "未安装（直接使用 transformers BertModel）"},
}

U4M = f"{MD}/stage4_ncf/mappings/user_id_map.json"
B4M = f"{MD}/stage4_ncf/mappings/book_id_map.json"
S5M = f"{MD}/stage5_lightgcn/reports/metrics_summary.json"

MODELS = [
    {
        "model_id": "rec.popularity", "model_name": "Popularity（热度基线）",
        "aliases": ["rec.popularity（任务书建议同名）"],
        "model_family": "Popularity", "stage": "legacy_export/stage5_lightgcn",
        "algorithm": "Popularity", "task_type": "topk_recommendation",
        "artifact_type": "baseline", "version": "v1.0.0-legacy",
        "training_status": "implemented", "evaluation_status": "evaluated",
        "inference_status": "implemented_static",
        "offline_usable": True, "online_usable": False,
        "device_requirement": "none_static_import",
        "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
        "eval_protocol": "stage5_100cand_test_seed4242",
        "training_data_version": {
            "train_positive": {"path": f"{MD}/stage5_lightgcn/data/train_positive.csv",
                               "sha256": sha(f"{MD}/stage5_lightgcn/data/train_positive.csv")},
            "note": "离线评估热度仅由训练集正向交互统计；平台旧链路口径（评分人数≥25 前300本）不同，见 B5"},
        "feature_version": {"name": "rating>=8 interaction count", "scaler": "none_needed"},
        "id_mapping_version": {"user": "bx_user_id 原值", "book": "bx_book_id 原值"},
        "dependency_version": DEP["stage2_3_host"],
        "artifacts": [
            art("generation_code", "bigdata-lab/p_book/model/export_recommendations.py"),
            art("metrics_stage5", S5M),
            art("metrics_stage6", f"{MD}/stage6_mcclk/final_test_v2_1/model_results/Popularity.json"),
            art("stage5_impl", f"{MD}/stage5_lightgcn/models/popularity.py"),
        ],
        "checkpoint_path": None, "checkpoint_sha256": None,
        "config_path": "bigdata-lab/p_book/model/export_recommendations.py（口径内嵌，无独立 JSON）",
        "metrics_path": [S5M, f"{MD}/stage6_mcclk/final_test_v2_1/model_results/Popularity.json"],
        "known_limitations": ["零个性化", "旧链路候选口径与 API 兜底口径不一致（B5），新批次须按 P4-0 统一 300 本候选池",
                              "无批次/版本/理由管理"],
        "blocking_reasons": [],
        "source_evidence": ["P4-0 p4_model_registry_design.md §5", "stage5 metrics_summary.json",
                            "P4-1 存在性核查"],
    },
    {
        "model_id": "rec.lightgcn", "model_name": "LightGCN（阶段五）",
        "aliases": ["rec.lightgcn（任务书建议同名）"],
        "model_family": "LightGCN", "stage": "stage5_lightgcn",
        "algorithm": "LightGCN", "task_type": "topk_recommendation",
        "artifact_type": "model_checkpoint", "version": "v1.0.0-stage5",
        "training_status": "trained", "evaluation_status": "evaluated",
        "inference_status": "smoke_tested",
        "offline_usable": True, "online_usable": False,
        "device_requirement": "cpu_or_cuda",
        "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
        "eval_protocol": "stage5_100cand_test_seed4242",
        "training_data_version": {
            "train_positive": {"path": f"{MD}/stage5_lightgcn/data/train_positive.csv",
                               "sha256": sha(f"{MD}/stage5_lightgcn/data/train_positive.csv")}},
        "feature_version": {"name": "graph_implicit_rating>=8", "scaler": "none_needed"},
        "id_mapping_version": {
            "user_id_map": {"path": U4M, "sha256": sha(U4M)},
            "book_id_map": {"path": B4M, "sha256": sha(B4M)},
            "local_index_rule": "graph_builder.build_graph.v1（warm user/book 升序重编号 0..N-1）"},
        "dependency_version": {"trained_on": DEP["stage5_train"],
                               "host_smoke_env": DEP["stage4_host"]},
        "artifacts": [
            art("checkpoint_final", f"{MD}/stage5_lightgcn/checkpoints/lightgcn_final.pt"),
            art("checkpoint_best_val", f"{MD}/stage5_lightgcn/checkpoints/lightgcn_best_val.pt"),
            art("model_code", f"{MD}/stage5_lightgcn/models/lightgcn.py"),
            art("graph_builder", f"{MD}/stage5_lightgcn/graph_builder.py"),
            art("metrics", S5M),
        ],
        "checkpoint_path": f"{MD}/stage5_lightgcn/checkpoints/lightgcn_final.pt",
        "checkpoint_sha256": sha(f"{MD}/stage5_lightgcn/checkpoints/lightgcn_final.pt"),
        "config_path": S5M + "（配置内嵌，无独立 JSON）",
        "metrics_path": [S5M],
        "mapping_paths": [U4M, B4M],
        "known_limitations": ["仅覆盖图内 47,020 warm 用户 × 95,591 图书",
                              "冷用户/冷图书需回退 Popularity",
                              "训练环境 Py3.13/torch2.16 与宿主机 2.11 跨版本加载需冒烟（P4-1 已做，见 checks）",
                              "无在线服务；API 容器无 torch"],
        "blocking_reasons": [],
        "source_evidence": ["P4-0 p4_model_registry_design.md §5", "stage5 metrics_summary.json",
                            "P4-1 加载冒烟"],
    },
    {
        "model_id": "rec.bpr_mf", "model_name": "BPR-MF（阶段五基线）",
        "aliases": [], "model_family": "BPR-MF", "stage": "stage5_lightgcn",
        "algorithm": "BPR-MF", "task_type": "topk_recommendation",
        "artifact_type": "model_checkpoint", "version": "v1.0.0-stage5",
        "training_status": "trained", "evaluation_status": "evaluated",
        "inference_status": "implemented",
        "offline_usable": False, "online_usable": False,
        "device_requirement": "cpu",
        "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
        "eval_protocol": "stage5_100cand_test_seed4242",
        "training_data_version": {"train_positive": {"path": f"{MD}/stage5_lightgcn/data/train_positive.csv",
                                                     "sha256": sha(f"{MD}/stage5_lightgcn/data/train_positive.csv")}},
        "feature_version": {"name": "graph_implicit_rating>=8", "scaler": "none_needed"},
        "id_mapping_version": {"user_id_map": {"path": U4M, "sha256": sha(U4M)},
                               "book_id_map": {"path": B4M, "sha256": sha(B4M)}},
        "dependency_version": {"trained_on": DEP["stage5_train"]},
        "artifacts": [
            art("checkpoint_final", f"{MD}/stage5_lightgcn/checkpoints/bpr_mf_final.pt"),
            art("checkpoint_best_val", f"{MD}/stage5_lightgcn/checkpoints/bpr_mf_best_val.pt"),
            art("model_code", f"{MD}/stage5_lightgcn/models/bpr_mf.py"),
            art("metrics", S5M),
        ],
        "checkpoint_path": f"{MD}/stage5_lightgcn/checkpoints/bpr_mf_final.pt",
        "checkpoint_sha256": sha(f"{MD}/stage5_lightgcn/checkpoints/bpr_mf_final.pt"),
        "config_path": S5M + "（配置内嵌）",
        "metrics_path": [S5M],
        "mapping_paths": [U4M, B4M],
        "known_limitations": ["仅基线对照（Test R@20 0.4130 低于 LightGCN/Popularity）",
                              "P4-1 未实现适配器（不进入首批候选）"],
        "blocking_reasons": ["baseline_only_no_adapter_needed_for_first_batch"],
        "source_evidence": ["P4-0 p4_model_registry_design.md §5", "stage5 metrics_summary.json"],
    },
    {
        "model_id": "rec.itemknn", "model_name": "ItemKNN（阶段五基线，K=80）",
        "aliases": [], "model_family": "ItemKNN", "stage": "stage5_lightgcn",
        "algorithm": "ItemKNN", "task_type": "topk_recommendation",
        "artifact_type": "model_checkpoint", "version": "v1.0.0-stage5",
        "training_status": "trained", "evaluation_status": "evaluated",
        "inference_status": "implemented",
        "offline_usable": False, "online_usable": False,
        "device_requirement": "cpu",
        "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
        "eval_protocol": "stage5_100cand_test_seed4242",
        "training_data_version": {"train_positive": {"path": f"{MD}/stage5_lightgcn/data/train_positive.csv",
                                                     "sha256": sha(f"{MD}/stage5_lightgcn/data/train_positive.csv")}},
        "feature_version": {"name": "item-item cosine top-80", "scaler": "none_needed"},
        "id_mapping_version": {"user_id_map": {"path": U4M, "sha256": sha(U4M)},
                               "book_id_map": {"path": B4M, "sha256": sha(B4M)}},
        "dependency_version": {"trained_on": DEP["stage5_train"]},
        "artifacts": [
            art("similarity_npz", f"{MD}/stage5_lightgcn/models/itemknn_similarity_top80.npz"),
            art("model_code", f"{MD}/stage5_lightgcn/models/itemknn.py"),
            art("metrics", S5M),
        ],
        "checkpoint_path": f"{MD}/stage5_lightgcn/models/itemknn_similarity_top80.npz",
        "checkpoint_sha256": sha(f"{MD}/stage5_lightgcn/models/itemknn_similarity_top80.npz"),
        "config_path": S5M + "（配置内嵌）",
        "metrics_path": [S5M],
        "mapping_paths": [U4M, B4M],
        "known_limitations": ["仅基线对照（Test R@20 0.2953）", "冷图书 R@20 0.1848 但整体过低",
                              "P4-1 未实现适配器"],
        "blocking_reasons": ["baseline_only_no_adapter_needed_for_first_batch"],
        "source_evidence": ["P4-0 p4_model_registry_design.md §5", "stage5 metrics_summary.json"],
    },
]

MCCLK_BASE = f"{MD}/stage6_mcclk"
MCCLK_CODE = f"{MCCLK_BASE}/pretrain_review_v2/mcclk_model_v2_1.py"
for exp, rid, name, note in [
    ("E1_MCCLK_BCE", "rec.mcclk_e1", "MCCLK v2.1 E1（BCE 全视图）", ""),
    ("E2_MCCLK_BPR", "rec.mcclk_e2", "MCCLK v2.1 E2（BPR 全视图）",
     "E2 达 80 epoch 上限（训练预算截断须在评估中注明）"),
    ("E4_MCCLK_BCE_no_contrast", "rec.mcclk_e4", "MCCLK v2.1 E4（去对比损失消融）", ""),
    ("E5_MCCLK_BCE_no_KG", "rec.mcclk_e5", "MCCLK v2.1 E5（去 KG 消融，阶段六最佳）",
     "v2.1 项目适配版非原版；Test R@20 0.541650 仍低于 LightGCN 0.5942 / Popularity 0.6088"),
]:
    grid = f"{MCCLK_BASE}/training_v2_1/runs/formal/{exp}/grid/lr0.001_reg0.001"
    MODELS.append({
        "model_id": rid, "model_name": name, "aliases": [],
        "model_family": "MCCLK", "stage": "stage6_mcclk", "algorithm": "MCCLK",
        "task_type": "topk_recommendation", "artifact_type": "model_checkpoint",
        "version": f"v2.1.0-stage6-{exp.split('_')[0].lower()}",
        "training_status": "trained", "evaluation_status": "evaluated",
        "inference_status": "smoke_tested" if exp == "E5_MCCLK_BCE_no_KG" else "implemented",
        "offline_usable": False, "online_usable": False,
        "device_requirement": "cuda_6gb（训练/评估均 CUDA 验证；CPU 推理未验证，E5 已做 CPU 加载冒烟，见 checks）",
        "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
        "eval_protocol": "stage6_100cand_test_seed4242_v2_1",
        "training_data_version": {
            "train_positive": {"path": f"{MD}/stage5_lightgcn/data/train_positive.csv",
                               "sha256": sha(f"{MD}/stage5_lightgcn/data/train_positive.csv")},
            "kNN_view": "top-10,000 item-item（覆盖训练边 48.74%）",
            "KG_view": "作者关系（E5 无 KG）"},
        "feature_version": {"name": "multi_view_v2_1", "scaler": "none_needed"},
        "id_mapping_version": {"user_id_map": {"path": U4M, "sha256": sha(U4M)},
                               "book_id_map": {"path": B4M, "sha256": sha(B4M)},
                               "local_index_rule": "graph_builder.build_graph.v1"},
        "dependency_version": {"trained_on": DEP["stage6_host"]},
        "artifacts": [
            art("checkpoint_best", f"{grid}/best_checkpoint.pt"),
            art("config_used", f"{grid}/config_used.json"),
            art("environment", f"{grid}/environment.json"),
            art("summary", f"{grid}/summary.json"),
            art("model_code", MCCLK_CODE),
            art("metrics", f"{MCCLK_BASE}/final_test_v2_1/model_results/{exp}.json"),
        ],
        "checkpoint_path": f"{grid}/best_checkpoint.pt",
        "checkpoint_sha256": sha(f"{grid}/best_checkpoint.pt"),
        "config_path": f"{grid}/config_used.json",
        "metrics_path": [f"{MCCLK_BASE}/final_test_v2_1/model_results/{exp}.json"],
        "mapping_paths": [U4M, B4M],
        "known_limitations": [n for n in [note, "仅 CUDA 验证；CPU 推理未验证（除 E5 加载冒烟外）",
                                          "无适配器；不进入首批候选", "四组均未超过 LightGCN/Popularity"] if n],
        "blocking_reasons": ["no_adapter_cpu_inference_unverified"] if exp != "E5_MCCLK_BCE_no_KG" else ["no_adapter"],
        "source_evidence": ["P4-0 p4_model_registry_design.md §5",
                            f"{MCCLK_BASE}/final_test_v2_1/checkpoint_manifest.json",
                            "P4-1 存在性核查" + ("+E5 CPU 加载冒烟" if exp == "E5_MCCLK_BCE_no_KG" else "")],
    })

SS = f"{MD}/stage_semantic"
MODELS.append({
    "model_id": "rec.semantic_p2_top20", "model_name": "P2 用户语义 Top-20（离线静态数据产品）",
    "aliases": ["rec.semantic_v1（任务书建议 ID，指向本条目 + semantic.encoder_minilm 依赖）"],
    "model_family": "SemanticProfileTop20", "stage": "stage_semantic_p2",
    "algorithm": "SemanticProfileTop20", "task_type": "topk_recommendation",
    "artifact_type": "data_product", "version": "v1.0.0-p2",
    "training_status": "implemented", "evaluation_status": "evaluated",
    "inference_status": "smoke_tested",
    "offline_usable": True, "online_usable": False,
    "device_requirement": "none_static_import",
    "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
    "eval_protocol": "p3_e1a_e1b_e3_100cand_test_plus_p2_static",
    "training_data_version": {
        "user_profiles_source": "训练正交互（>=8）中具语义向量图书等权平均 + L2 归一化",
        "profile_audit": {"path": f"{SS}/results/p2_profile_audit.json",
                          "sha256": sha(f"{SS}/results/p2_profile_audit.json")}},
    "feature_version": {"name": "minilm_384_l2_user_mean", "scaler": "none_needed"},
    "id_mapping_version": {
        "user_semantic_mapping": {"path": f"{SS}/mappings/user_semantic_mapping.csv",
                                  "sha256": sha(f"{SS}/mappings/user_semantic_mapping.csv")},
        "book_embedding_mapping": {"path": f"{SS}/mappings/book_embedding_mapping.csv",
                                   "sha256": sha(f"{SS}/mappings/book_embedding_mapping.csv")}},
    "dependency_version": {"generated_on": DEP["semantic_host"]},
    "artifacts": [
        art("top20_csv", f"{SS}/predictions/semantic_recommendations_top20.csv"),
        art("user_embeddings", f"{SS}/embeddings/user_semantic_embeddings.npy"),
        art("p2_config", f"{SS}/configs/p2_config.json"),
        art("p2_stats", f"{SS}/results/p2_top20_stats.json"),
        art("p2_validation", f"{SS}/results/p2_validation_report.json"),
        art("p2_metadata", f"{SS}/results/p2_metadata.json"),
        art("p2_manifest", f"{SS}/results/p2_manifest.json"),
    ],
    "checkpoint_path": f"{SS}/predictions/semantic_recommendations_top20.csv",
    "checkpoint_sha256": sha(f"{SS}/predictions/semantic_recommendations_top20.csv"),
    "config_path": f"{SS}/configs/p2_config.json",
    "metrics_path": [f"{SS}/results/p2_top20_stats.json", f"{SS}/results/p2_validation_report.json"],
    "mapping_paths": [f"{SS}/mappings/user_semantic_mapping.csv",
                      f"{SS}/mappings/book_embedding_mapping.csv"],
    "known_limitations": ["离线静态结果（706,120 行 = 35,306 用户 × Top-20），非动态在线画像",
                          "仅覆盖 35,306 有画像用户；no_semantic_profile 11,714 / no_train_positive 21,140 走 Popularity 回退",
                          "仅覆盖 36,044 本有简介图书（全库 13.3005%）",
                          "依赖 semantic.encoder_minilm（仅登记，不用于在线编码）"],
    "blocking_reasons": [],
    "source_evidence": ["P2 校验报告 62/62", "P4-0 p4_model_registry_design.md §5",
                        "P4-1 StaticSemanticAdapter/DynamicSemanticAdapter 验证"],
})
MODELS.append({
    "model_id": "semantic.encoder_minilm", "model_name": "MiniLM 语义编码器（依赖登记）",
    "aliases": ["rec.semantic_v1 的编码器依赖"],
    "model_family": "MiniLM-encoder", "stage": "stage_semantic_p1",
    "algorithm": "sentence-transformers/all-MiniLM-L6-v2", "task_type": "text_embedding",
    "artifact_type": "encoder", "version": "v1.0.0-p1",
    "training_status": "planned_not_applicable", "evaluation_status": "validated_p1",
    "inference_status": "implemented_offline_only",
    "offline_usable": True, "online_usable": False,
    "device_requirement": "cuda_6gb（GPU 编码实测峰值 0.159 GB；CPU 编码未实测）",
    "input_schema": "text_input.v1", "output_schema": "embedding_384.v1",
    "eval_protocol": "p1_unsupervised_28checks",
    "training_data_version": {
        "encoding_corpus": {"path": f"{SS}/embeddings/encoding_corpus.jsonl",
                            "sha256": sha(f"{SS}/embeddings/encoding_corpus.jsonl")}},
    "feature_version": {"name": "title+author+cleaned_text; max_len=256; masked mean pooling; L2",
                        "truncation": "5,882 本（16.3189%）截断"},
    "id_mapping_version": {
        "book_embedding_mapping": {"path": f"{SS}/mappings/book_embedding_mapping.csv",
                                   "sha256": sha(f"{SS}/mappings/book_embedding_mapping.csv")}},
    "dependency_version": {"runtime": DEP["semantic_host"],
                           "model_commit": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"},
    "artifacts": dir_arts("encoder_files", f"{SS}/model/all-MiniLM-L6-v2") + [
        art("book_embeddings", f"{SS}/embeddings/book_embeddings.npy"),
        art("p1_config", f"{SS}/configs/model_e1_minilm.json"),
        art("embedding_metadata", f"{SS}/results/embedding_metadata.json"),
        art("file_manifest", f"{SS}/results/file_manifest.json"),
        art("download_manifest", f"{SS}/results/model_download_manifest.json"),
        art("corpus_audit", f"{SS}/results/corpus_alignment_audit.json"),
    ],
    "checkpoint_path": f"{SS}/model/all-MiniLM-L6-v2/model.safetensors",
    "checkpoint_sha256": sha(f"{SS}/model/all-MiniLM-L6-v2/model.safetensors"),
    "config_path": f"{SS}/configs/model_e1_minilm.json",
    "metrics_path": [f"{SS}/results/embedding_metadata.json"],
    "mapping_paths": [f"{SS}/mappings/book_embedding_mapping.csv"],
    "known_limitations": ["P4 阶段仅作依赖登记，不用于在线编码", "API 容器无 transformers/numpy/torch",
                          "sentence-transformers 未安装，P1 直接使用 transformers BertModel"],
    "blocking_reasons": [],
    "source_evidence": ["P1 编码报告 28/28", "file_manifest.json 31/31", "P4-0 §5"],
})

RP = "项目代码/model_experiments/rating_prediction"
S3 = f"{MD}/stage3_text"
MODELS += [
    {"model_id": "book_quality.ridge_b", "model_name": "Ridge 方案 B（阶段二口碑）", "aliases": ["pred.book_quality_v1（任务书建议 ID，指向 book_quality.* 家族）"],
     "model_family": "Ridge", "stage": "stage2", "algorithm": "Ridge", "task_type": "book_quality_regression",
     "artifact_type": "model_checkpoint", "version": "v1.0.0-stage2",
     "training_status": "trained", "evaluation_status": "evaluated", "inference_status": "implemented_unusable",
     "offline_usable": False, "online_usable": False, "device_requirement": "cpu",
     "input_schema": "book_quality_input.v1", "output_schema": "book_quality_output.v1",
     "eval_protocol": "stage1_book_split_test",
     "training_data_version": {"split": "阶段一口碑 split（by book）"},
     "feature_version": {"name": "22 维结构化（OOF 目标编码）", "scaler": "MISSING（StandardScaler 未保存）",
                         "target_encoder": "MISSING（OOF 编码中间产物未保存）"},
     "id_mapping_version": {"note": "书级模型，无用户映射"},
     "dependency_version": {"trained_on": DEP["stage2_3_host"]},
     "artifacts": [art("weights", f"{RP}/ridge/model_schemeB.joblib"),
                   art("config", f"{RP}/ridge/config.json"),
                   art("metrics", f"{RP}/ridge/metrics.json")],
     "checkpoint_path": f"{RP}/ridge/model_schemeB.joblib",
     "checkpoint_sha256": sha(f"{RP}/ridge/model_schemeB.joblib"),
     "config_path": f"{RP}/ridge/config.json", "metrics_path": [f"{RP}/ridge/metrics.json"],
     "mapping_paths": [],
     "known_limitations": ["特征 scaler/目标编码未保存，无法对新输入复现特征 → 不可推理",
                           "MAE 0.4826（Test）"],
     "blocking_reasons": ["scaler_missing", "target_encoder_missing"],
     "source_evidence": ["P4-0 p4_model_registry_design.md §5", "ridge/metrics.json"]},
    {"model_id": "book_quality.mlp_b", "model_name": "MLP 方案 B（阶段二口碑）", "aliases": [],
     "model_family": "MLP", "stage": "stage2", "algorithm": "MLP", "task_type": "book_quality_regression",
     "artifact_type": "model_checkpoint", "version": "v1.0.0-stage2",
     "training_status": "trained", "evaluation_status": "evaluated", "inference_status": "implemented_unusable",
     "offline_usable": False, "online_usable": False, "device_requirement": "cpu",
     "input_schema": "book_quality_input.v1", "output_schema": "book_quality_output.v1",
     "eval_protocol": "stage1_book_split_test",
     "training_data_version": {"split": "阶段一口碑 split（by book）"},
     "feature_version": {"name": "22 维结构化", "scaler": "MISSING", "target_encoder": "MISSING"},
     "id_mapping_version": {"note": "书级模型，无用户映射"},
     "dependency_version": {"trained_on": DEP["stage2_3_host"]},
     "artifacts": [art("weights", f"{RP}/mlp/model_schemeB.pt"),
                   art("config", f"{RP}/mlp/config.json"),
                   art("metrics", f"{RP}/mlp/metrics.json")],
     "checkpoint_path": f"{RP}/mlp/model_schemeB.pt",
     "checkpoint_sha256": sha(f"{RP}/mlp/model_schemeB.pt"),
     "config_path": f"{RP}/mlp/config.json", "metrics_path": [f"{RP}/mlp/metrics.json"],
     "mapping_paths": [],
     "known_limitations": ["scaler 未保存 → 不可推理", "MAE 0.4883（Test）"],
     "blocking_reasons": ["scaler_missing", "target_encoder_missing"],
     "source_evidence": ["P4-0 §5", "mlp/metrics.json"]},
    {"model_id": "book_quality.ridge_e1_strict", "model_name": "E1 Ridge（阶段三严格基线）", "aliases": [],
     "model_family": "Ridge", "stage": "stage3_text", "algorithm": "Ridge",
     "task_type": "book_quality_regression", "artifact_type": "model_checkpoint",
     "version": "v1.0.0-stage3", "training_status": "trained", "evaluation_status": "evaluated",
     "inference_status": "implemented_unusable", "offline_usable": False, "online_usable": False,
     "device_requirement": "cpu", "input_schema": "book_quality_input.v1",
     "output_schema": "book_quality_output.v1", "eval_protocol": "stage1_book_split_test",
     "training_data_version": {"split": "阶段一口碑 split（by book）"},
     "feature_version": {"name": "22 维结构化（OOF）", "scaler": "MISSING", "target_encoder": "MISSING"},
     "id_mapping_version": {"note": "书级模型，无用户映射"},
     "dependency_version": {"trained_on": DEP["stage2_3_host"]},
     "artifacts": [art("weights", f"{S3}/models/ridge_E1_strict.joblib"),
                   art("metrics_summary", f"{S3}/reports/experiments_summary.json")],
     "checkpoint_path": f"{S3}/models/ridge_E1_strict.joblib",
     "checkpoint_sha256": sha(f"{S3}/models/ridge_E1_strict.joblib"),
     "config_path": f"{S3}/reports/experiments_summary.json", "metrics_path": [f"{S3}/reports/experiments_summary.json"],
     "mapping_paths": [],
     "known_limitations": ["scaler 未保存 → 不可推理", "MAE 0.4828（Test）"],
     "blocking_reasons": ["scaler_missing", "target_encoder_missing"],
     "source_evidence": ["P4-0 §5", "experiments_summary.json"]},
    {"model_id": "book_quality.mlp_e1_strict", "model_name": "E1 MLP（阶段三）", "aliases": [],
     "model_family": "MLP", "stage": "stage3_text", "algorithm": "MLP",
     "task_type": "book_quality_regression", "artifact_type": "model_checkpoint",
     "version": "v1.0.0-stage3", "training_status": "trained", "evaluation_status": "evaluated",
     "inference_status": "implemented_unusable", "offline_usable": False, "online_usable": False,
     "device_requirement": "cpu", "input_schema": "book_quality_input.v1",
     "output_schema": "book_quality_output.v1", "eval_protocol": "stage1_book_split_test",
     "training_data_version": {"split": "阶段一口碑 split（by book）"},
     "feature_version": {"name": "22 维结构化（OOF）", "scaler": "MISSING", "target_encoder": "MISSING"},
     "id_mapping_version": {"note": "书级模型，无用户映射"},
     "dependency_version": {"trained_on": DEP["stage2_3_host"]},
     "artifacts": [art("weights", f"{S3}/models/mlp_E1_strict.pt"),
                   art("train_log", f"{S3}/models/mlp_E1_train_log.json"),
                   art("metrics_summary", f"{S3}/reports/experiments_summary.json")],
     "checkpoint_path": f"{S3}/models/mlp_E1_strict.pt",
     "checkpoint_sha256": sha(f"{S3}/models/mlp_E1_strict.pt"),
     "config_path": f"{S3}/reports/experiments_summary.json", "metrics_path": [f"{S3}/reports/experiments_summary.json"],
     "mapping_paths": [],
     "known_limitations": ["scaler 未保存 → 不可推理", "MAE 0.4794（Test）"],
     "blocking_reasons": ["scaler_missing", "target_encoder_missing"],
     "source_evidence": ["P4-0 §5", "experiments_summary.json"]},
    {"model_id": "book_quality.ridge_e2_tfidf", "model_name": "E2 Ridge+TF-IDF（阶段三最佳）", "aliases": [],
     "model_family": "Ridge", "stage": "stage3_text", "algorithm": "Ridge",
     "task_type": "book_quality_regression", "artifact_type": "model_checkpoint",
     "version": "v1.0.0-stage3", "training_status": "trained", "evaluation_status": "evaluated",
     "inference_status": "not_implemented", "offline_usable": False, "online_usable": False,
     "device_requirement": "cpu", "input_schema": "book_quality_input.v1",
     "output_schema": "book_quality_output.v1", "eval_protocol": "stage1_book_split_test",
     "training_data_version": {"split": "阶段一口碑 split（by book）"},
     "feature_version": {"name": "22 维 + TF-IDF(uni+bi,min_df=5,vocab=12359)",
                         "tfidf_vectorizer": {"path": f"{S3}/tfidf_features/tfidf_vectorizer.joblib",
                                              "sha256": sha(f"{S3}/tfidf_features/tfidf_vectorizer.joblib")},
                         "scaler": "MISSING", "target_encoder": "MISSING"},
     "id_mapping_version": {"note": "书级模型，无用户映射"},
     "dependency_version": {"trained_on": DEP["stage2_3_host"]},
     "artifacts": [art("tfidf_config", f"{S3}/tfidf_features/tfidf_config.json"),
                   art("tfidf_vectorizer", f"{S3}/tfidf_features/tfidf_vectorizer.joblib"),
                   art("metrics_summary", f"{S3}/reports/experiments_summary.json"),
                   art("predictions_only", f"{S3}/predictions/E2_ridge_tfidf.csv",
                       note="仅测试集预测 CSV，非模型权重")],
     "checkpoint_path": None, "checkpoint_sha256": None,
     "config_path": f"{S3}/tfidf_features/tfidf_config.json",
     "metrics_path": [f"{S3}/reports/experiments_summary.json"],
     "mapping_paths": [],
     "known_limitations": ["**主产物（模型权重）未保存**，仅有预测 CSV；不可推理",
                           "MAE 0.4755 / RMSE 0.6237 / R² 0.2159（Test，阶段三最佳）",
                           "若需可服务模型须另立训练任务，P4-1 禁止重训"],
     "blocking_reasons": ["weights_missing", "scaler_missing", "target_encoder_missing"],
     "source_evidence": ["P4-0 §5（明确记录权重未保存）", "experiments_summary.json"]},
    {"model_id": "book_quality.mlp_e2m_tfidf_svd", "model_name": "E2m MLP TF-IDF+SVD128（阶段三附加）", "aliases": [],
     "model_family": "MLP", "stage": "stage3_text", "algorithm": "MLP",
     "task_type": "book_quality_regression", "artifact_type": "model_checkpoint",
     "version": "v1.0.0-stage3", "training_status": "trained", "evaluation_status": "evaluated",
     "inference_status": "implemented_unusable", "offline_usable": False, "online_usable": False,
     "device_requirement": "cpu", "input_schema": "book_quality_input.v1",
     "output_schema": "book_quality_output.v1", "eval_protocol": "stage1_book_split_test",
     "training_data_version": {"split": "阶段一口碑 split（by book）"},
     "feature_version": {"name": "22 维 + TF-IDF-SVD128", "scaler": "MISSING",
                         "svd_transformer": "MISSING", "target_encoder": "MISSING",
                         "tfidf_vectorizer": {"path": f"{S3}/tfidf_features/tfidf_vectorizer.joblib",
                                              "sha256": sha(f"{S3}/tfidf_features/tfidf_vectorizer.joblib")}},
     "id_mapping_version": {"note": "书级模型，无用户映射"},
     "dependency_version": {"trained_on": DEP["stage2_3_host"]},
     "artifacts": [art("weights", f"{S3}/models/mlp_E2m_tfidf_svd.pt"),
                   art("metrics_summary", f"{S3}/reports/experiments_summary.json")],
     "checkpoint_path": f"{S3}/models/mlp_E2m_tfidf_svd.pt",
     "checkpoint_sha256": sha(f"{S3}/models/mlp_E2m_tfidf_svd.pt"),
     "config_path": f"{S3}/reports/experiments_summary.json", "metrics_path": [f"{S3}/reports/experiments_summary.json"],
     "mapping_paths": [],
     "known_limitations": ["SVD/scaler/目标编码未保存 → 不可推理", "MAE 0.4833（Test）"],
     "blocking_reasons": ["scaler_missing", "svd_missing", "target_encoder_missing"],
     "source_evidence": ["P4-0 §5", "experiments_summary.json"]},
    {"model_id": "rating.bias", "model_name": "Bias Model（阶段四评分预测 λ=5）", "aliases": ["pred.bias_v1（任务书建议 ID）"],
     "model_family": "Bias", "stage": "stage4_ncf", "algorithm": "Bias",
     "task_type": "rating_prediction", "artifact_type": "model_checkpoint",
     "version": "v1.0.0-stage4", "training_status": "trained", "evaluation_status": "evaluated",
     "inference_status": "not_implemented", "offline_usable": False, "online_usable": False,
     "device_requirement": "cpu", "input_schema": "rating_input.v1", "output_schema": "rating_output.v1",
     "eval_protocol": "stage4_leave_one_out_test",
     "training_data_version": {"interactions_train": {"path": f"{MD}/stage4_ncf/data/interactions_train.csv",
                                                      "sha256": sha(f"{MD}/stage4_ncf/data/interactions_train.csv")}},
     "feature_version": {"name": "global_mean + user_bias + item_bias（λ=5）",
                         "bias_arrays": "MISSING（user/item 偏置数组未保存）"},
     "id_mapping_version": {"user_id_map": {"path": U4M, "sha256": sha(U4M)},
                            "book_id_map": {"path": B4M, "sha256": sha(B4M)}},
     "dependency_version": {"trained_on": DEP["stage4_host"]},
     "artifacts": [art("baseline_params", f"{MD}/stage4_ncf/models/baseline_parameters.json"),
                   art("metrics", f"{MD}/stage4_ncf/reports/metrics_summary.json")],
     "checkpoint_path": None, "checkpoint_sha256": None,
     "config_path": f"{MD}/stage4_ncf/models/baseline_parameters.json",
     "metrics_path": [f"{MD}/stage4_ncf/reports/metrics_summary.json"],
     "mapping_paths": [U4M, B4M],
     "known_limitations": ["**bias 数组未保存**，仅存 global_mean=7.63093667726698 与 bias_lambda=5.0；当前不可还原用户/物品偏置",
                           "阶段四最佳评分预测（Test MAE 1.2703 < NCF 1.3040）；不得宣称 NCF 优于 Bias",
                           "不得从历史 MAE/RMSE 反推参数；若需可服务模型须另立训练任务"],
     "blocking_reasons": ["bias_arrays_missing"],
     "source_evidence": ["P4-0 §5", "baseline_parameters.json", "metrics_summary.json"]},
    {"model_id": "rating.ncf_neumf", "model_name": "NCF NeuMF（阶段四评分预测）", "aliases": ["pred.ncf_v1（任务书建议 ID）"],
     "model_family": "NeuMF(NCF)", "stage": "stage4_ncf", "algorithm": "NeuMF(NCF)",
     "task_type": "rating_prediction", "artifact_type": "model_checkpoint",
     "version": "v1.0.0-stage4", "training_status": "trained", "evaluation_status": "evaluated",
     "inference_status": "smoke_tested", "offline_usable": False, "online_usable": False,
     "device_requirement": "cpu_or_cuda", "input_schema": "rating_input.v1",
     "output_schema": "rating_output.v1", "eval_protocol": "stage4_leave_one_out_test",
     "training_data_version": {"interactions_train": {"path": f"{MD}/stage4_ncf/data/interactions_train.csv",
                                                      "sha256": sha(f"{MD}/stage4_ncf/data/interactions_train.csv")}},
     "feature_version": {"name": "GMF+MLP 用户/图书嵌入", "scaler": "none_needed"},
     "id_mapping_version": {"user_id_map": {"path": U4M, "sha256": sha(U4M)},
                            "book_id_map": {"path": B4M, "sha256": sha(B4M)}},
     "dependency_version": {"trained_on": DEP["stage4_host"]},
     "artifacts": [art("checkpoint", f"{MD}/stage4_ncf/models/ncf_best.pt"),
                   art("train_log", f"{MD}/stage4_ncf/models/ncf_train_log.json"),
                   art("model_code", f"{MD}/stage4_ncf/stage4_ncf.py"),
                   art("metrics", f"{MD}/stage4_ncf/reports/metrics_summary.json")],
     "checkpoint_path": f"{MD}/stage4_ncf/models/ncf_best.pt",
     "checkpoint_sha256": sha(f"{MD}/stage4_ncf/models/ncf_best.pt"),
     "config_path": f"{MD}/stage4_ncf/models/ncf_train_log.json",
     "metrics_path": [f"{MD}/stage4_ncf/reports/metrics_summary.json"],
     "mapping_paths": [U4M, B4M],
     "known_limitations": ["Test MAE 1.3040 劣于 Bias 1.2703；不得描述为最佳评分模型",
                           "评分预测模型，不参与 Top-K 推荐",
                           "API 容器无 torch；未实现推理接口"],
     "blocking_reasons": ["no_inference_adapter", "worse_than_bias_baseline"],
     "source_evidence": ["P4-0 §5", "metrics_summary.json", "P4-1 checkpoint 结构冒烟"]},
    {"model_id": "strategy.e3_hybrid", "model_name": "E3 混合策略（语义优先 + Popularity 补齐/回退）", "aliases": [],
     "model_family": "Strategy", "stage": "stage_semantic_p3", "algorithm": "rule_strategy",
     "task_type": "topk_recommendation", "artifact_type": "strategy",
     "version": "v1.0.0-p3", "training_status": "planned_not_applicable",
     "evaluation_status": "evaluated", "inference_status": "not_implemented",
     "offline_usable": False, "online_usable": False, "device_requirement": "cpu（规则）",
     "input_schema": "recommend_input.v1", "output_schema": "recommend_output.v1",
     "eval_protocol": "p3_e3_100cand_test",
     "training_data_version": {"note": "规则策略，无训练"},
     "feature_version": {"name": "semantic_slots + popularity_fill + popularity_fallback"},
     "id_mapping_version": {"user_semantic_mapping": {"path": f"{SS}/mappings/user_semantic_mapping.csv",
                                                      "sha256": sha(f"{SS}/mappings/user_semantic_mapping.csv")},
                            "book_embedding_mapping": {"path": f"{SS}/mappings/book_embedding_mapping.csv",
                                                       "sha256": sha(f"{SS}/mappings/book_embedding_mapping.csv")}},
     "dependency_version": {"runtime": DEP["semantic_host"]},
     "artifacts": [art("e3_results", f"{SS}/p3/results/p3_e3_results.json"),
                   art("e3_per_user_test", f"{SS}/p3/results/p3_e3_per_user_test.csv"),
                   art("p3_metadata", f"{SS}/p3/results/p3_metadata.json"),
                   art("report", f"{SS}/p3/reports/p3_evaluation_report.md")],
     "checkpoint_path": None, "checkpoint_sha256": None,
     "config_path": f"{SS}/p3/results/p3_metadata.json",
     "metrics_path": [f"{SS}/p3/results/p3_e3_results.json"],
     "mapping_paths": [f"{SS}/mappings/user_semantic_mapping.csv",
                       f"{SS}/mappings/book_embedding_mapping.csv"],
     "known_limitations": ["策略配置而非模型，不伪装成已训练模型；`strategy.e3_hybrid` 不作为 model_key 参与默认切换",
                           "is_pure_semantic=false、fallback_used=true；e3b 未执行",
                           "Test R@20 0.640911 高于 Popularity 但 N@20/MRR@20 更低"],
     "blocking_reasons": ["not_a_model_rule_only"],
     "source_evidence": ["P3 评估报告", "P4-0 §5"]},
]

# 任务书建议 ID → 实际登记条目映射（记录决策）
ALIAS_MAP = {
    "rec.popularity": ["rec.popularity"],
    "rec.lightgcn": ["rec.lightgcn"],
    "rec.semantic_v1": ["rec.semantic_p2_top20", "semantic.encoder_minilm（编码器依赖）"],
    "rec.mcclk_e1": ["rec.mcclk_e1"], "rec.mcclk_e2": ["rec.mcclk_e2"],
    "rec.mcclk_e4": ["rec.mcclk_e4"], "rec.mcclk_e5": ["rec.mcclk_e5"],
    "pred.bias_v1": ["rating.bias"], "pred.ncf_v1": ["rating.ncf_neumf"],
    "pred.book_quality_v1": ["book_quality.ridge_b", "book_quality.mlp_b",
                             "book_quality.ridge_e1_strict", "book_quality.mlp_e1_strict",
                             "book_quality.ridge_e2_tfidf", "book_quality.mlp_e2m_tfidf_svd"],
}


def atomic_write(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


# P4-1 初始登记状态（保守；冒烟验证通过后可申请 validated，更新见阶段八）
STATUS_AT_REG = {
    "rec.popularity": "registered",
    "rec.lightgcn": "registered",
    "rec.bpr_mf": "registered",
    "rec.itemknn": "registered",
    "rec.mcclk_e1": "registered",
    "rec.mcclk_e2": "registered",
    "rec.mcclk_e4": "registered",
    "rec.mcclk_e5": "registered",
    "rec.semantic_p2_top20": "registered",
    "semantic.encoder_minilm": "registered",
    "book_quality.ridge_b": "experimental",
    "book_quality.mlp_b": "experimental",
    "book_quality.ridge_e1_strict": "experimental",
    "book_quality.mlp_e1_strict": "experimental",
    "book_quality.ridge_e2_tfidf": "unavailable",
    "book_quality.mlp_e2m_tfidf_svd": "experimental",
    "rating.bias": "unavailable",
    "rating.ncf_neumf": "registered",
    "strategy.e3_hybrid": "experimental",
}
# 主产物/预处理缺失 → artifact_status=incomplete（P4-0 §4.3 规则：scaler MISSING 必须 incomplete）
INCOMPLETE_IDS = {
    "book_quality.ridge_b", "book_quality.mlp_b", "book_quality.ridge_e1_strict",
    "book_quality.mlp_e1_strict", "book_quality.ridge_e2_tfidf",
    "book_quality.mlp_e2m_tfidf_svd", "rating.bias",
}


def main():
    global SNAP_FILES
    _load_snapshot()

    now = datetime.now(timezone.utc).isoformat()
    reg_root = os.path.join(P4, "registry")
    problems = []
    manifests = []
    for m in MODELS:
        m["model_status_at_registration"] = STATUS_AT_REG[m["model_id"]]
        missing = [a["path"] for a in m["artifacts"] if not a["exists"]]
        if missing:
            m["artifact_status"] = "incomplete"
            problems.append({"model_id": m["model_id"], "missing_artifacts": missing})
        elif m["model_id"] in INCOMPLETE_IDS:
            m["artifact_status"] = "incomplete"
        else:
            m["artifact_status"] = "complete"
        m.setdefault("artifacts", [])
        manifest = {
            "schema_version": "p4.manifest.v1",
            "model_id": m["model_id"], "model_name": m["model_name"],
            "aliases": m.get("aliases", []),
            "algorithm": m["algorithm"], "stage": m["stage"],
            "version": m["version"], "artifact_type": m["artifact_type"],
            "created_at": now,
            "training_data_version": m["training_data_version"],
            "feature_version": m["feature_version"],
            "id_mapping_version": m["id_mapping_version"],
            "dependency_version": m["dependency_version"],
            "device_requirement": m["device_requirement"],
            "eval_protocol": m["eval_protocol"],
            "artifacts": m["artifacts"],
            "checkpoint_path": m.get("checkpoint_path"),
            "checkpoint_sha256": m.get("checkpoint_sha256"),
            "artifact_status": m["artifact_status"],
            "status_at_registration": m["model_status_at_registration"],
            "known_limitations": m["known_limitations"],
            "source_evidence": m["source_evidence"],
        }
        mdir = os.path.join(reg_root, "manifests", m["model_id"].replace(".", "__"))
        os.makedirs(mdir, exist_ok=True)
        mpath = os.path.join(mdir, f"{m['version']}.json")
        atomic_write(mpath, manifest)
        rel_manifest = os.path.relpath(mpath, REPO).replace("\\", "/")
        manifest["manifest_path"] = rel_manifest
        m["manifest_path"] = rel_manifest
        manifests.append(manifest)

    registry = {
        "schema_version": "p4.registry.v1",
        "generated_at_utc": now,
        "naming_note": "主 model_id 沿用 P4-0 已确立的 <业务域>.<模型简称> 命名（p4_model_registry_design.md §4.1）；"
                       "P4-1 任务书建议的 rec.semantic_v1/pred.bias_v1/pred.ncf_v1/pred.book_quality_v1 作为 aliases 记录。",
        "alias_map": ALIAS_MAP,
        "state_vocabulary": {
            "model_status": ["experimental", "registered", "validated", "deployed",
                             "deprecated", "unavailable", "archived"],
            "task_states": ["planned", "implemented", "smoke_tested", "trained",
                            "evaluated", "offline_ready", "deployable"],
            "note": "状态不自动递进；证据不足取更保守状态。smoke_tested 仅表示 P4-1 冒烟通过，不代表部署。"},
        "models": [
            {
                "model_id": m["model_id"], "model_name": m["model_name"],
                "aliases": m.get("aliases", []),
                "model_family": m["model_family"], "stage": m["stage"],
                "algorithm": m["algorithm"], "task_type": m["task_type"],
                "artifact_type": m["artifact_type"], "version": m["version"],
                "artifact_status": m["artifact_status"],
                "checkpoint_path": m.get("checkpoint_path"),
                "checkpoint_sha256": m.get("checkpoint_sha256"),
                "artifact_paths": [a["path"] for a in m["artifacts"]],
                "artifact_sha256": {a["path"]: a["sha256"] for a in m["artifacts"]},
                "config_path": m.get("config_path"),
                "config_sha256": None,
                "mapping_paths": m.get("mapping_paths", []),
                "mapping_sha256": {p: sha(p) for p in m.get("mapping_paths", [])},
                "training_data_version": m["training_data_version"],
                "feature_version": m["feature_version"],
                "id_mapping_version": m["id_mapping_version"],
                "dependency_versions": m["dependency_version"],
                "device_requirement": m["device_requirement"],
                "input_schema": m["input_schema"], "output_schema": m["output_schema"],
                "metrics_path": m["metrics_path"],
                "training_status": m["training_status"],
                "evaluation_status": m["evaluation_status"],
                "inference_status": m["inference_status"],
                "offline_usable": m["offline_usable"],
                "online_usable": m["online_usable"],
                "model_status": m["model_status_at_registration"],
                "blocking_reasons": m["blocking_reasons"],
                "known_limitations": m["known_limitations"],
                "eval_protocol": m["eval_protocol"],
                "manifest_path": m["manifest_path"],
                "source_evidence": m["source_evidence"],
            } for m in MODELS
        ],
    }
    atomic_write(os.path.join(reg_root, "model_registry.json"), registry)
    atomic_write(os.path.join(reg_root, "model_asset_manifest.json"),
                 {"schema_version": "p4.asset_manifest.v1", "generated_at_utc": now,
                  "source_snapshot": os.path.relpath(SNAP, REPO).replace("\\", "/"),
                  "models": [{"model_id": m["model_id"], "version": m["version"],
                              "artifact_status": m["artifact_status"],
                              "manifest_path": m["manifest_path"]} for m in MODELS]})
    checks = {"schema_version": "p4.existence_check.v1", "generated_at_utc": now,
              "n_models": len(MODELS),
              "complete": [m["model_id"] for m in MODELS if m["artifact_status"] == "complete"],
              "problems": problems}
    atomic_write(os.path.join(reg_root, "checks", "p4_1_asset_existence_check.json"), checks)
    print(f"models={len(MODELS)} complete={len(checks['complete'])} problems={len(problems)}")
    for p in problems:
        print("  PROBLEM", p["model_id"], p["missing_artifacts"])


if __name__ == "__main__":
    main()
