# -*- coding: utf-8 -*-
"""P4-Admin-2 评估资产摘要生成脚本（API 设计文档 §4.4 方案 B）。

背景（设计文档实测结论）：
- t_model_registry.metrics_path_json 指向的评估文件位于宿主机 `项目代码/` 下，
  **未挂载进 API 容器**，容器内无法直接读取；
- 登记路径相对根不统一（19 条以 `项目代码/` 开头，rec.semantic_dynamic 以
  `model_datasets/` 开头）——设计文档明确：不得在 API 层猜测拼接。

本脚本（宿主机运行）是唯一的路径解析点：
1. 读 t_model_registry（20 行），解析每行 metrics_path_json；
2. 按「先 workspace 根、后 项目代码/」顺序尝试定位源文件（确定性双根策略，
   实际使用的根写入输出，便于审计）；
3. 对每个源文件计算 sha256 / bytes（资产完整性证据）；
4. 按 model_id 提取核心指标（只保留指标数字与元信息，不复制源文件全文）；
5. 写出 assets/eval_summaries.json（幂等覆盖），供 API 只读。

本脚本只读源文件与登记表，只写 assets/ 目录，不触任何业务表。
"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ADMIN_DIR = os.path.normpath(os.path.join(HERE, ".."))
ENV_PATH = os.path.normpath(os.path.join(ADMIN_DIR, "..", "..", ".env"))
WORKSPACE = os.path.normpath(os.path.join(ADMIN_DIR, "..", "..", ".."))
CODE_DIR = os.path.join(WORKSPACE, "项目代码")
ASSETS_DIR = os.path.join(ADMIN_DIR, "assets")
OUT_PATH = os.path.join(ASSETS_DIR, "eval_summaries.json")
SCHEMA_VERSION = "1.0.0"

# 候选根：相对根不统一（设计文档 §4.4 已预警），按序尝试，命中即停并记录
ROOT_CANDIDATES = [WORKSPACE, CODE_DIR]


def load_env():
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def db():
    import pymysql
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "13316")),
        user=os.environ.get("MYSQL_USER", "student"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        ssl={"check_hostname": False},
        cursorclass=pymysql.cursors.DictCursor)


def resolve_source(raw_path):
    """双根确定性解析，返回 (绝对路径或 None, 命中的根描述)。"""
    rel = raw_path.replace("\\", "/").lstrip("/")
    for base in ROOT_CANDIDATES:
        cand = os.path.join(base, rel)
        if os.path.isfile(cand):
            return cand, "workspace_root" if base == WORKSPACE else "code_dir"
    return None, None


def sha256_of(path):
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def jload(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def r6(x):
    return round(float(x), 6) if isinstance(x, (int, float)) else x


def pick_test(d):
    return {k: r6(v) for k, v in (d.get("test") or {}).items()}


# ---- 每个 model_id 的指标提取规则（显式映射，不做启发式猜测） ----

def ext_stage3(exp, model):
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "experiments_summary.json")
        if not data:
            return None
        for item in data.get("results", []):
            if item.get("exp") == exp and item.get("model") == model:
                return {"val": _r6d(item.get("val")),
                        "test": _r6d(item.get("test")),
                        "features": item.get("features")}
        return None
    return _fn


def ext_stage2(scheme):
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "metrics.json")
        if not data:
            return None
        for item in data.get("rows", []):
            if item.get("scheme") == scheme:
                return {"val": _r6d(item.get("val")),
                        "test": _r6d(item.get("test"))}
        return None
    return _fn


def ext_stage4(name):
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "metrics_summary.json")
        if not data:
            return None
        m = (data.get("metrics") or {}).get(name)
        if not m:
            return None
        return {"val": _r6d(m.get("val")), "test": _r6d(m.get("test"))}
    return _fn


def ext_stage5(key):
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "metrics_summary.json")
        if not data:
            return None
        m = data.get(key)
        if not m or "test" not in m:
            return None
        return {"test": _r6d(m["test"]), "val": _r6d(m.get("val"))}
    return _fn


def ext_stage6():
    def _fn(rows_by_path, row):
        data = _stage6(rows_by_path)
        if not data:
            return None
        return {"test_warm_user": _r6d(data.get("warm_user_metrics")),
                "eval_split": data.get("eval_split"),
                "best_epoch": data.get("best_epoch"),
                "objective": data.get("objective"),
                "use_contrast": data.get("use_contrast"),
                "use_kg": data.get("use_kg")}
    return _fn


def ext_popularity():
    def _fn(rows_by_path, row):
        out = {}
        s5 = _first(rows_by_path, "metrics_summary.json")
        if s5 and s5.get("Popularity"):
            out["stage5_test"] = _r6d(s5["Popularity"].get("test"))
        s6 = _stage6(rows_by_path)
        if s6:
            out["stage6_final_test_warm"] = _r6d(s6.get("warm_user_metrics"))
        return out or None
    return _fn


def ext_dynamic():
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "p4_5_dynamic_eval.json")
        if not data:
            return None
        m = data.get("metrics") or {}
        return {"protocol": data.get("protocol"),
                "dynamic_semantic": _r6d(m.get("dynamic_semantic")),
                "popularity_baseline": _r6d(m.get("popularity_baseline")),
                "verdict": data.get("verdict"),
                "source_generated_at": data.get("generated_at")}
    return _fn


def ext_p2():
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "p2_top20_stats.json")
        if not data:
            return None
        return {"users": data.get("users"), "recommendations": data.get("recommendations"),
                "candidate_universe": data.get("candidate_universe"),
                "created_at_utc": data.get("created_at_utc")}
    return _fn


def ext_minilm():
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "embedding_metadata.json")
        if not data:
            return None
        ds = data.get("dataset") or {}
        enc = data.get("encoding") or {}
        model = data.get("model") or {}
        return {"model_repo": model.get("repo_id"),
                "model_class": model.get("model_class"),
                "encoded_books": ds.get("encoded_books"),
                "encoding": {"pooling": enc.get("pooling"),
                             "normalization": enc.get("normalization"),
                             "max_seq_length": enc.get("max_seq_length")},
                "created_at_utc": data.get("created_at_utc")}
    return _fn


def ext_e3():
    def _fn(rows_by_path, row):
        data = _first(rows_by_path, "p3_e3_results.json")
        if not data:
            return None
        e3 = data.get("E3") or {}
        splits = e3.get("splits") or {}
        test = splits.get("test") or {}
        return {"protocol_id": e3.get("protocol_id"),
                "strategy_rule": e3.get("strategy_rule"),
                "test_metrics": _r6d(test.get("metrics") or test),
                "source_generated_at": data.get("generated_at")}
    return _fn


def _r6d(d):
    return {k: r6(v) for k, v in d.items()} if isinstance(d, dict) else d


def _first_key(files_by_path, suffix):
    for p in files_by_path:
        if p.endswith(suffix):
            return files_by_path[p]
    return None


def _first(rows_by_path, suffix):
    for p in rows_by_path:
        if p.endswith(suffix):
            return rows_by_path[p]
    return None


def _stage6(rows_by_path):
    for p, d in rows_by_path.items():
        if "final_test_v2_1" in p and isinstance(d, dict) and d.get("kind", "").startswith("mcclk"):
            return d
        if "final_test_v2_1" in p and isinstance(d, dict) and d.get("kind") == "baseline_popularity":
            return d
    return None


EXTRACTORS = {
    "book_quality.mlp_b": ext_stage2("B"),
    "book_quality.ridge_b": ext_stage2("B"),
    "book_quality.mlp_e1_strict": ext_stage3("E1", "MLP"),
    "book_quality.ridge_e1_strict": ext_stage3("E1", "Ridge"),
    "book_quality.mlp_e2m_tfidf_svd": ext_stage3("E2m", "MLP"),
    "book_quality.ridge_e2_tfidf": ext_stage3("E2", "Ridge"),
    "rating.bias": ext_stage4("Bias Model"),
    "rating.ncf_neumf": ext_stage4("NCF Regression"),
    "rec.popularity": ext_popularity(),
    "rec.itemknn": ext_stage5("ItemKNN"),
    "rec.bpr_mf": ext_stage5("BPR-MF"),
    "rec.lightgcn": ext_stage5("LightGCN"),
    "rec.mcclk_e1": ext_stage6(),
    "rec.mcclk_e2": ext_stage6(),
    "rec.mcclk_e4": ext_stage6(),
    "rec.mcclk_e5": ext_stage6(),
    "rec.semantic_dynamic": ext_dynamic(),
    "rec.semantic_p2_top20": ext_p2(),
    "semantic.encoder_minilm": ext_minilm(),
    "strategy.e3_hybrid": ext_e3(),
}


def main():
    load_env()
    conn = db()
    cur = conn.cursor()
    cur.execute("SELECT model_id, version, task_type, metrics_path_json "
                "FROM t_model_registry ORDER BY model_id")
    rows = cur.fetchall()
    conn.commit()
    conn.close()

    models = {}
    missing_sources = []
    all_contents = {}   # path -> parsed data（供静态口径提取）
    all_sources = {}    # resolved_rel -> source 记录（供静态口径标注来源）
    for row in rows:
        paths = json.loads(row["metrics_path_json"]) if row["metrics_path_json"] else []
        sources, contents = [], {}
        for raw in paths:
            resolved, base_used = resolve_source(raw)
            if resolved is None:
                sources.append({"raw_path": raw, "status": "missing"})
                missing_sources.append(f"{row['model_id']}: {raw}")
                continue
            digest, nbytes = sha256_of(resolved)
            rel = os.path.relpath(resolved, WORKSPACE).replace("\\", "/")
            sources.append({"raw_path": raw, "resolved_rel": rel,
                            "base": base_used, "sha256": digest,
                            "bytes": nbytes, "status": "ok"})
            all_sources[rel] = sources[-1]
            try:
                contents[resolved] = jload(resolved)
                all_contents[resolved] = contents[resolved]
            except Exception as e:  # JSON 解析失败 → 摘要标错，API 层读时 502 语义由源保证
                contents[resolved] = None
                sources[-1]["parse_error"] = f"{type(e).__name__}: {e}"
        fn = EXTRACTORS.get(row["model_id"])
        metrics = fn(contents, row) if fn else None
        models[row["model_id"]] = {
            "version": row["version"], "task_type": row["task_type"],
            "metrics": metrics,
            "metrics_status": "ok" if metrics is not None else "not_extracted",
            "sources": sources,
        }

    # 静态口径（C4 的 NCF audit 与 LightGCN 图空间，库内不可直接计算，
    # 来源为已登记评估文件，随摘要记录来源与哈希）
    static = {}
    for suffix, key in [("stage4_ncf/reports/metrics_summary.json", "stage4_ncf_audit"),
                        ("stage5_lightgcn/reports/metrics_summary.json", "stage5_lightgcn_graph")]:
        data = _first_key(all_contents, suffix)
        src = next((all_sources[p] for p in all_sources if p.endswith(suffix)), None)
        if data and src:
            if key == "stage4_ncf_audit":
                a = data.get("audit") or {}
                static[key] = {"n_users": a.get("n_users"), "n_books": a.get("n_books"),
                               "linked_ratings": a.get("linked_to_unified_books"),
                               "matrix_shape": a.get("matrix_shape"),
                               "density": a.get("density"), "sparsity": a.get("sparsity"),
                               "source": {"resolved_rel": src["resolved_rel"], "sha256": src["sha256"]}}
            else:
                g = data.get("graph") or {}
                static[key] = {"n_users_graph": g.get("n_users_graph"),
                               "n_items_graph": g.get("n_items_graph"),
                               "n_edges": g.get("n_edges"), "density": g.get("density"),
                               "source": {"resolved_rel": src["resolved_rel"], "sha256": src["sha256"]}}

    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generator": "gen_eval_assets.py (P4-Admin-2, 设计文档 §4.4 方案 B)",
        "root_candidates": ["<workspace>", "<workspace>/项目代码"],
        "registry_rows": len(rows),
        "static": static,
        "models": models,
    }
    os.makedirs(ASSETS_DIR, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    ok_cnt = sum(1 for m in models.values() if m["metrics_status"] == "ok")
    print(f"registry rows: {len(rows)}; models extracted ok: {ok_cnt}")
    if missing_sources:
        print("MISSING SOURCES:")
        for s in missing_sources:
            print("  -", s)
    print("written:", OUT_PATH)
    return 1 if missing_sources or ok_cnt != len(rows) else 0


if __name__ == "__main__":
    sys.exit(main())
