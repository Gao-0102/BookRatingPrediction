# -*- coding: utf-8 -*-
"""P4-3 · 批次二：Semantic Static（P2 Top-20）导入 MySQL。

- 只读流式读取 P2 原始 Top-20 CSV（StaticSemanticAdapter 等价读取逻辑：
  保留原始 bx_user_id / bx_book_id / cosine / rank / 顺序，不重算、不改写）。
- 无 P2 结果的用户不生成任何伪造数据（CSV 里没有的用户自然不会出现）。
- 分块事务写入（5,000 行/事务），幂等 request_id 保护，失败置 failed。
- 不修改 P1/P2/P3 任何历史文件。
"""
import csv
import json
import logging
import math
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p4_3_common import (BatchWriter, REPO, connect, load_config,  # noqa: E402
                         sha256_file, utcnow, atomic_json)

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "logs", "semantic_static_import.log")
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
STATS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "results", "semantic_static_stats.json")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8"), logging.StreamHandler()],
)
log = logging.getLogger("p4_3.semantic_static")


def main():
    cfg = load_config("semantic_static_batch.json")
    src = os.path.join(REPO, cfg["source_file"])
    log.info("校验输入文件哈希 ...")
    actual_sha = sha256_file(src)
    if actual_sha != cfg["expected_source_sha256"]:
        log.error("P2 CSV SHA256 不匹配：actual=%s expected=%s，停止",
                  actual_sha, cfg["expected_source_sha256"])
        return 2
    log.info("P2 CSV SHA256 校验通过：%s", actual_sha)

    conn = connect()
    batch_meta = {
        "batch_id": str(uuid.uuid4()),
        "request_id": cfg["request_id"],
        "target_scope": cfg["target_scope"],
        "user_id_type": cfg["user_id_type"],
        "model_id": cfg["model_id"],
        "model_version": cfg["model_version"],
        "candidate_source": cfg["candidate_source"],
        "recommendation_type": cfg["recommendation_type"],
        "top_k": cfg["top_k"],
        "user_count": None,  # 流式统计后回填
        "source_data_version": f"{cfg['source_file']}:sha256={actual_sha}",
        "generation_config": {
            "mode": "static_import",
            "recalculated_cosine": False,
            "regenerated_profile": False,
            "score_decimal_places": cfg["score_decimal_places"],
            "note": cfg["note"],
            "chunk_size": 5000,
        },
        "model_snapshot": {
            "source_file": cfg["source_file"],
            "source_sha256": actual_sha,
            "adapter": "StaticSemanticAdapter-equivalent (P4-1 validated)",
            "online_usable": False,
        },
    }
    writer = None
    try:
        writer = BatchWriter(conn, batch_meta)
        log.info("批次 %s 开始导入（generating）...", batch_meta["batch_id"])

        n_rows = 0
        n_users = 0
        n_universe0 = 0
        score_min, score_max = math.inf, -math.inf
        with open(src, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                uid = row["bx_user_id"].strip()
                bid = row["bx_book_id"].strip()
                rank = int(row["rank"])
                cos = float(row["cosine_similarity"])
                if not uid or not bid:
                    raise ValueError(f"空 ID 行：{row}")
                if not (1 <= rank <= cfg["top_k"]):
                    raise ValueError(f"rank 越界：{row}")
                if not math.isfinite(cos):
                    raise ValueError(f"score 非有限值：{row}")
                if row.get("in_stage4_book_universe") == "0":
                    n_universe0 += 1
                score = round(cos, cfg["score_decimal_places"])
                score_min = min(score_min, score)
                score_max = max(score_max, score)
                if rank == 1:
                    n_users += 1
                n_rows += 1
                writer.add_item(
                    (uid, cfg["user_id_type"], rank, bid,
                     cfg["book_id_type"], score, cfg["score_type"],
                     cfg["model_id"], cfg["model_version"],
                     cfg["candidate_source"], cfg["recommendation_type"],
                     0, None, 1, rank),
                    cfg["reason_code"],
                    "来自 MiniLM 用户语义画像与图书向量的余弦相似度排序"
                    "（P2 静态导入，未重算）",
                    "model",
                    json.dumps({"source": "p2_top20_csv",
                                "p2_sha256_prefix": actual_sha[:16]}),
                )
        if n_users != cfg["expected_users"] or n_rows != cfg["expected_items"]:
            raise RuntimeError(
                f"规模不符：users={n_users}(expect {cfg['expected_users']}) "
                f"rows={n_rows}(expect {cfg['expected_items']})")
        batch_meta["user_count"] = n_users
        res = writer.finish(extra_snapshot={
            "imported_rows": n_rows,
            "imported_users": n_users,
            "score_min": score_min,
            "score_max": score_max,
            "rows_outside_stage4_universe": n_universe0,
        })
        log.info("导入完成：%s", res)
        stats = {
            "batch_id": batch_meta["batch_id"],
            "request_id": cfg["request_id"],
            "model_id": cfg["model_id"],
            "model_version": cfg["model_version"],
            "source_file": cfg["source_file"],
            "source_sha256": actual_sha,
            "imported_users": n_users,
            "imported_rows": n_rows,
            "reasons_written": writer.n_reasons,
            "score_min": score_min,
            "score_max": score_max,
            "rows_outside_stage4_universe": n_universe0,
            "db_count": res["db_count"],
            "finished_at_utc": utcnow().isoformat() + "Z",
        }
        atomic_json(STATS_PATH, stats)
        log.info("统计已写入 %s", STATS_PATH)
        return 0
    except Exception as e:
        if writer is not None:
            writer.fail("P4_3_IMPORT_ERROR", e)
        log.exception("导入失败，批次已置 failed：%s", e)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
