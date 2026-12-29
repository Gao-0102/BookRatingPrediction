# -*- coding: utf-8 -*-
"""P4-1 阶段八：统一验证汇总 + 注册表状态更新。

1. 聚合各验证 JSON → p4/results/p4_adapter_smoke_results.json；
2. 依据冒烟证据更新 p4/registry/model_registry.json 的状态
   （manifest 保持登记时状态不动，状态变更只发生在注册表，符合 P4-0 事件化设计）；
3. 输出 17 个验收问题的答案数据（acceptance_answers）供报告引用。
"""
import json
import os
from datetime import datetime, timezone

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
P4 = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4")
RES = os.path.join(P4, "results")
REG = os.path.join(P4, "registry", "model_registry.json")


def load(name):
    with open(os.path.join(RES, name), "r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main():
    sem = load("p4_semantic_adapter_validation.json")
    lg = load("p4_lightgcn_adapter_validation.json")
    mc = load("p4_mcclk_check.json")
    pr = load("p4_popularity_rating_check.json")

    smoke = {
        "schema_version": "p4.adapter_smoke_results.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": "宿主机 Python 3.11.3 / torch 2.11.0+cu126（本轮全部仅 CPU）",
        "adapters": {
            "StaticSemanticAdapter": {
                "model_id": "rec.semantic_p2_top20",
                "checks_file": "p4_semantic_adapter_validation.json",
                "passed": sem["n_passed"], "failed": sem["n_failed"],
                "key_results": {
                    "static_matches_p2_original_exact": "30/30 用户逐行全等（rank/顺序/book/score）",
                    "exclusion_no_backfill": "排除后如实标注 short_of_top_k，不凑数",
                    "unknown_user": "UNKNOWN_USER", "no_profile": "NO_SEMANTIC_PROFILE",
                    "topk_boundaries": "1/20/100 边界与 0/101 拒绝均正确"},
                "verdict": "passed"},
            "DynamicSemanticAdapter": {
                "model_id": "rec.semantic_p2_top20+dynamic_cosine",
                "key_results": {
                    "profile_rebuild": "5/5 用户画像向量复现 cos>0.99999",
                    "top20_set_match": "30/30 集合一致",
                    "top20_order_match": "29/30 顺序全等；1 用户（202729）rank6/7 近同分翻转",
                    "root_cause": "P2 分差 5.96e-8 < float32 ULP(≈1.19e-7)，GPU/CPU 求和顺序差异；不判定 P2 有错；P2 顺序仍为权威",
                    "candidates/exclusion": "候选 36,044 与排除协议、同分规则与 P2 一致"},
                "verdict": "passed_with_documented_float_tie_analysis"},
            "LightGCNAdapter": {
                "model_id": "rec.lightgcn",
                "checks_file": "p4_lightgcn_adapter_validation.json",
                "passed": lg["n_passed"], "failed": lg["n_failed"],
                "key_results": {
                    "checkpoint_load": "Py3.13/torch2.16 保存 → Py3.11/torch2.11 weights_only=True 加载成功",
                    "graph_rebuild": "warm 47,020 × 95,591、边 213,559 与阶段五一致",
                    "smoke_users": "5/5 warm 用户 Top-20 生成，排除与契约校验全部通过",
                    "runtime": lg["runtime"]},
                "verdict": "passed"},
            "PopularityAdapter（生成能力冒烟）": {
                "model_id": "rec.popularity",
                "key_results": {
                    "generation": "train_positive 213,559 行计数 → Top-20/300 池，确定性生成，秒级",
                    "口径": "仅训练正向交互；与旧链路 t_recommendation 口径不同，不得混用"},
                "verdict": "passed（生成能力验证；P4-3 才写库）"},
            "MCCLKAdapter": {
                "model_id": "rec.mcclk_e1/e2/e4/e5",
                "key_results": {
                    "checkpoint": "4 组存在且 SHA256 与 checkpoint_manifest.json 全部一致",
                    "cpu_load": "4 组均 weights_only=True 加载成功（含 config/model_state_dict/knn_state）",
                    "forward": "未实现（避免为可用而降低标准；CPU 前向未验证）"},
                "verdict": "registered_blocked_offline（无适配器）"},
            "RatingAdapters": {
                "model_id": "rating.bias / rating.ncf_neumf",
                "key_results": {
                    "bias": "bias 数组未保存 → 不可推理（blocked）",
                    "ncf": "checkpoint CPU 加载成功（GMF/MLP + 内嵌 config）；无适配器；劣于 Bias"},
                "verdict": "bias=blocked; ncf=registered_no_adapter"},
            "BookQualityAdapters": {
                "model_id": "book_quality.*",
                "key_results": {
                    "weights": "阶段二/三 5 个权重文件存在；E2 Ridge 权重未保存",
                    "preprocess": "scaler/目标编码/SVD 均未保存"},
                "verdict": "blocked（全部）"},
        },
        "score_comparability": {
            "rec.lightgcn": "图内表示内积（无界）",
            "rec.semantic_p2_top20": "语义余弦相似度 [0,1]",
            "rec.popularity": "训练正向交互计数（整数）",
            "rating.bias / rating.ncf_neumf": "1–10 评分预测值",
            "rule": "不同模型 score 含义不同，本阶段不实现跨模型分数融合，禁止混合排序",
        },
    }
    atomic_write(os.path.join(RES, "p4_adapter_smoke_results.json"), smoke)

    # ---------- 注册表状态更新（仅注册表；manifest 不改） ----------
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    updates = {
        "rec.popularity": {"model_status": "validated", "offline_usable": True,
                           "inference_status": "smoke_tested",
                           "note": "P4-1 生成能力冒烟通过（仅训练交互口径）；写库属 P4-3"},
        "rec.lightgcn": {"model_status": "validated", "offline_usable": True,
                         "inference_status": "smoke_tested",
                         "note": "P4-1 只读加载冒烟 8/8 通过；跨版本兼容已验证；全量导出属 P4-3"},
        "rec.semantic_p2_top20": {"model_status": "validated", "offline_usable": True,
                                  "inference_status": "smoke_tested",
                                  "note": "StaticSemanticAdapter 30/30 与 P2 逐行全等；DynamicSemanticAdapter 集合一致、29/30 顺序全等（1 例浮点近同分翻转已归因）"},
        "rec.mcclk_e1": {"model_status": "registered",
                         "note": "checkpoint SHA 与 manifest 一致、CPU 只读加载成功；无适配器、CPU 前向未验证"},
        "rec.mcclk_e2": {"model_status": "registered",
                         "note": "同 E1；另注 E2 达 80 epoch 上限"},
        "rec.mcclk_e4": {"model_status": "registered", "note": "同 E1"},
        "rec.mcclk_e5": {"model_status": "registered", "note": "同 E1；阶段六最佳但低于 LightGCN/Popularity"},
        "rating.ncf_neumf": {"model_status": "registered",
                             "note": "checkpoint CPU 加载成功；无适配器；评分预测模型；劣于 Bias"},
    }
    now = datetime.now(timezone.utc).isoformat()
    events = []
    for m in reg["models"]:
        mid = m["model_id"]
        if mid in updates:
            u = updates[mid]
            old = m["model_status"]
            for k, v in u.items():
                if k != "note":
                    m[k] = v
            m["p4_1_update_note"] = u["note"]
            m["p4_1_updated_at"] = now
            if old != m["model_status"]:
                events.append({"model_id": mid, "event_type": "status_change",
                               "from": old, "to": m["model_status"],
                               "evidence": "P4-1 冒烟验证", "at_utc": now})
    reg["p4_1_status_update_at_utc"] = now
    reg["p4_1_status_events"] = events
    atomic_write(REG, reg)
    print("registry updated; events:", len(events))
    for m in reg["models"]:
        print(f"  {m['model_id']:<32} {m['model_status']:<13} offline={m['offline_usable']} "
              f"artifact={m['artifact_status']}")


if __name__ == "__main__":
    main()
