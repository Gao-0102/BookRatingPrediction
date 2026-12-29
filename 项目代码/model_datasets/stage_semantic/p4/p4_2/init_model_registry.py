# -*- coding: utf-8 -*-
"""P4-2 · 模型登记信息初始化脚本。

从 P4-1 注册表 JSON（只读）导入 19 条模型记录到 t_model_registry，
并写入 19 条 register 事件 + P4-1 状态变更事件到 t_model_registry_event。

- 幂等：ON DUPLICATE KEY UPDATE 仅刷新元数据与状态（以 P4-1 注册表为唯一事实源，
  不自动升级状态）；重复执行不产生重复行。
- 只写新表；不修改任何文件资产；不输出密码。
"""
import json
import os
import sys
from datetime import datetime, timezone

import pymysql

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
REGISTRY_JSON = os.path.join(REPO, "项目代码", "model_datasets", "stage_semantic", "p4",
                              "registry", "model_registry.json")
ENV_PATH = os.path.join(REPO, "bigdata-lab", ".env")

VALID_MODEL_STATUS = {
    "experimental", "registered", "validated", "deployed",
    "deprecated", "unavailable", "archived",
}


def load_env():
    env = {}
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def connect():
    env = load_env()
    return pymysql.connect(
        host="127.0.0.1", port=int(env.get("MYSQL_PORT", "13316")),
        user="student", password=env["MYSQL_PASSWORD"],
        database="practicum", charset="utf8mb4", autocommit=False,
    )


def dt(s):
    """P4-1 ISO 时间字符串 → datetime（naive UTC，存 DATETIME(6)）。"""
    if not s:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    s = s.replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    if d.tzinfo is not None:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return d


def main():
    with open(REGISTRY_JSON, "r", encoding="utf-8") as f:
        reg = json.load(f)
    models = reg["models"]
    assert len(models) == 19, f"expected 19 models, got {len(models)}"

    conn = connect()
    cur = conn.cursor()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    n_ins, n_upd = 0, 0

    for m in models:
        model_status = m["model_status"]
        assert model_status in VALID_MODEL_STATUS, (m["model_id"], model_status)

        # 主产物哈希：checkpoint 优先，否则取 artifact_sha256 映射中第一条产物路径
        main_sha = m.get("checkpoint_sha256")
        if not main_sha:
            sha_map = m.get("artifact_sha256") or {}
            for p in (m.get("artifact_paths") or []):
                if p in sha_map:
                    main_sha = sha_map[p]
                    break

        row = (
            m["model_id"], m["version"], m["model_name"],
            m.get("model_family"), m["algorithm"], m["stage"], m["task_type"],
            m["artifact_type"], m["artifact_status"],
            m.get("checkpoint_path"), m.get("checkpoint_sha256"),
            m.get("config_path"), m.get("config_sha256"),
            json.dumps(m.get("metrics_path"), ensure_ascii=False) if m.get("metrics_path") else None,
            json.dumps(m.get("training_data_version"), ensure_ascii=False) if m.get("training_data_version") else None,
            json.dumps(m.get("feature_version"), ensure_ascii=False) if m.get("feature_version") else None,
            json.dumps(m.get("id_mapping_version"), ensure_ascii=False) if m.get("id_mapping_version") else None,
            json.dumps(m.get("dependency_versions"), ensure_ascii=False) if m.get("dependency_versions") else None,
            m["device_requirement"],
            m.get("input_schema"), m.get("output_schema"), m.get("eval_protocol"),
            m["training_status"], m["evaluation_status"], m["inference_status"],
            1 if m.get("offline_usable") else 0,
            1 if m.get("online_usable") else 0,
            model_status,
            main_sha, None,
            m.get("manifest_path"),
            None, "p4_1_pipeline",
            json.dumps(m.get("known_limitations"), ensure_ascii=False) if m.get("known_limitations") else None,
            json.dumps({
                "aliases": m.get("aliases"),
                "artifact_paths": m.get("artifact_paths"),
                "artifact_sha256_map": m.get("artifact_sha256"),
                "mapping_paths": m.get("mapping_paths"),
                "mapping_sha256_map": m.get("mapping_sha256"),
                "blocking_reasons": m.get("blocking_reasons"),
                "known_limitations": m.get("known_limitations"),
                "source_evidence": m.get("source_evidence"),
                "offline_usable": m.get("offline_usable"),
                "online_usable": m.get("online_usable"),
                "p4_1_update_note": m.get("p4_1_update_note"),
                "registry_json_version": reg.get("schema_version"),
            }, ensure_ascii=False),
            now, now,
        )
        cur.execute(
            """
            INSERT INTO t_model_registry
            (model_id, version, model_name, model_family, algorithm, stage,
             task_type, artifact_type, artifact_status,
             checkpoint_path, checkpoint_sha256, config_path, config_sha256,
             metrics_path_json, training_data_version_json, feature_version_json,
             id_mapping_version_json, dependency_versions_json,
             device_requirement, input_schema, output_schema, eval_protocol,
             training_status, evaluation_status, inference_status,
             offline_usable, online_usable, model_status,
             artifact_sha256, artifact_size_bytes, artifact_manifest_path,
             code_path, owner, notes, extra_json, created_at, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON DUPLICATE KEY UPDATE
              model_name=VALUES(model_name), model_family=VALUES(model_family),
              algorithm=VALUES(algorithm), stage=VALUES(stage),
              task_type=VALUES(task_type), artifact_type=VALUES(artifact_type),
              artifact_status=VALUES(artifact_status),
              checkpoint_path=VALUES(checkpoint_path),
              checkpoint_sha256=VALUES(checkpoint_sha256),
              config_path=VALUES(config_path), config_sha256=VALUES(config_sha256),
              metrics_path_json=VALUES(metrics_path_json),
              training_data_version_json=VALUES(training_data_version_json),
              feature_version_json=VALUES(feature_version_json),
              id_mapping_version_json=VALUES(id_mapping_version_json),
              dependency_versions_json=VALUES(dependency_versions_json),
              device_requirement=VALUES(device_requirement),
              input_schema=VALUES(input_schema), output_schema=VALUES(output_schema),
              eval_protocol=VALUES(eval_protocol),
              training_status=VALUES(training_status),
              evaluation_status=VALUES(evaluation_status),
              inference_status=VALUES(inference_status),
              offline_usable=VALUES(offline_usable),
              online_usable=VALUES(online_usable),
              model_status=VALUES(model_status),
              artifact_sha256=VALUES(artifact_sha256),
              artifact_manifest_path=VALUES(artifact_manifest_path),
              notes=VALUES(notes), extra_json=VALUES(extra_json),
              updated_at=VALUES(updated_at)
            """,
            row,
        )
        if cur.rowcount == 1:
            n_ins += 1
        elif cur.rowcount == 2:
            n_upd += 1

        # register 事件（幂等：同 model/version/type 已存在则跳过）
        cur.execute(
            """
            SELECT COUNT(*) FROM t_model_registry_event
            WHERE model_id=%s AND version=%s AND event_type='register'
              AND created_by='p4_2_init'
            """,
            (m["model_id"], m["version"]),
        )
        if cur.fetchone()[0] == 0:
            cur.execute(
                """
                INSERT INTO t_model_registry_event
                (model_id, version, event_type, from_status, to_status,
                 evidence, event_detail_json, created_by, created_at)
                VALUES (%s,%s,'register',NULL,%s,%s,NULL,'p4_2_init',%s)
                """,
                (m["model_id"], m["version"], model_status,
                 "P4-2 初始化：来自 P4-1 注册表 " + (m.get("manifest_path") or ""),
                 now),
            )

    # P4-1 状态变更事件（幂等：按 model+from+to+时间 去重）
    n_ev = 0
    for e in reg.get("p4_1_status_events", []):
        cur.execute(
            """
            SELECT COUNT(*) FROM t_model_registry_event
            WHERE model_id=%s AND event_type='status_change'
              AND from_status=%s AND to_status=%s AND created_by='p4_1_import'
            """,
            (e["model_id"], e.get("from"), e.get("to")),
        )
        if cur.fetchone()[0] == 0:
            # 找到该模型当前版本
            cur.execute(
                "SELECT version FROM t_model_registry WHERE model_id=%s LIMIT 1",
                (e["model_id"],),
            )
            r = cur.fetchone()
            if r:
                cur.execute(
                    """
                    INSERT INTO t_model_registry_event
                    (model_id, version, event_type, from_status, to_status,
                     evidence, created_by, created_at)
                    VALUES (%s,%s,'status_change',%s,%s,%s,'p4_1_import',%s)
                    """,
                    (e["model_id"], r[0], e.get("from"), e.get("to"),
                     e.get("evidence"), dt(e.get("at_utc"))),
                )
                n_ev += 1

    conn.commit()

    # 校验
    cur.execute("SELECT COUNT(*) FROM t_model_registry")
    n_reg = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM t_model_registry_event")
    n_evt = cur.fetchone()[0]
    cur.execute(
        "SELECT model_status, COUNT(*) FROM t_model_registry GROUP BY model_status"
    )
    by_status = dict(cur.fetchall())
    conn.close()
    result = {
        "inserted": n_ins, "updated_existing": n_upd,
        "p4_1_status_events_inserted": n_ev,
        "registry_rows": n_reg, "event_rows": n_evt,
        "rows_by_model_status": by_status,
    }
    out = os.path.join(HERE, "results", "p4_2_registry_init_result.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out)
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
