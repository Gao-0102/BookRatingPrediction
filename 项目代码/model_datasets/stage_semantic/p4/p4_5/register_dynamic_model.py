# -*- coding: utf-8 -*-
"""P4-5：登记动态语义推荐模型 rec.semantic_dynamic（新行，不动既有 19 行）。

状态 registered（非 validated）——动态推荐链路尚未经过离线正式评估，
按 P4-1 纪律不自动升级状态；online_usable=0（Worker 离线生成，非在线推理）。
幂等：已存在则跳过。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "p4_3"))

from p4_3_common import connect, utcnow  # noqa: E402

MODEL = {
    "model_id": "rec.semantic_dynamic",
    "version": "v1.0.0-p4dynamic",
    "model_name": "动态语义推荐（行为驱动兴趣向量）",
    "model_family": "semantic",
    "algorithm": "behavior-weighted MiniLM cosine ranking",
    "stage": "stage_semantic/p4_5",
    "task_type": "topk_recommendation",
    "artifact_type": "data_product",
    "artifact_status": "complete",
    "config_path": "model_datasets/stage_semantic/p4/p4_5/worker_config.json",
    "training_data_version_json": json.dumps(
        ["p1_book_embeddings.npy", "behavior_events(t_behavior_event)",
         "t_user_interest(behavior_events)"]),
    "dependency_versions_json": json.dumps(
        {"numpy": "runtime", "pymysql": "runtime"}),
    "device_requirement": "cpu",
    "input_schema": "behavior events -> Top-K",
    "output_schema": "rec batch + items + reasons",
    "training_status": "not_applicable",
    "evaluation_status": "not_evaluated",
    "inference_status": "smoke_tested",
    "offline_usable": 1,
    "online_usable": 0,
    "model_status": "registered",
    "notes": "P4-5 动态推荐 Worker：基于真实行为事件构建兴趣向量（favorite/rating/view/click），"
             "复用 P1 图书语义向量与 P4-1 验证的余弦排序逻辑；冷启动回退 Popularity。"
             "未做离线正式评估（留待后续阶段），不得声称 validated。",
    "extra_json": json.dumps({
        "adapter_basis": "P4-1 DynamicSemanticAdapter（余弦/同分 bx_book_id 升序）",
        "reason_codes": ["semantic_interest", "popular_fallback"],
        "interest_source": "behavior_events",
    }),
}


def main():
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT model_status FROM t_model_registry "
                "WHERE model_id=%s AND version=%s",
                (MODEL["model_id"], MODEL["version"]))
    if cur.fetchone():
        print("already registered, skip")
        conn.close()
        return
    cols = ["model_id", "version", "model_name", "model_family", "algorithm",
            "stage", "task_type", "artifact_type", "artifact_status",
            "config_path", "training_data_version_json",
            "dependency_versions_json", "device_requirement", "input_schema",
            "output_schema", "training_status", "evaluation_status",
            "inference_status", "offline_usable", "online_usable",
            "model_status", "notes", "extra_json", "created_at", "updated_at"]
    vals = [MODEL[c] for c in cols[:-2]] + [utcnow(), utcnow()]
    cur.execute(
        "INSERT INTO t_model_registry (" + ",".join(cols) + ") "
        "VALUES (" + ",".join(["%s"] * len(cols)) + ")", vals)
    cur.execute(
        "INSERT INTO t_model_registry_event "
        "(model_id, version, event_type, event_detail_json, created_at) "
        "VALUES (%s,%s,'registered',%s,%s)",
        (MODEL["model_id"], MODEL["version"],
         json.dumps({"by": "p4_5_register_dynamic_model",
                     "reason": "P4-5 动态语义推荐接入（registered，未评估）"},
                    ensure_ascii=False), utcnow()))
    conn.commit()
    cur.execute("SELECT model_id, model_status, online_usable "
                "FROM t_model_registry WHERE model_id=%s",
                (MODEL["model_id"],))
    print("registered:", cur.fetchone())
    conn.close()


if __name__ == "__main__":
    main()
