# -*- coding: utf-8 -*-
"""P4-3 · 批次一：Popularity 全局热门 Top-20 生成并写入 MySQL。

数据来源：阶段五训练集正向交互（rating>=8，train_positive.csv，213,559 条）。
- 只读训练交互；不读验证/测试集；不用测试集标签。
- 排序：图书正向交互数降序，同分 bx_book_id 升序（确定性）。
- 用户范围：训练集中出现过的 BX 用户（warm），不伪造不存在的用户。
- 明确标记：全局热门推荐（global_popularity），非个性化，是冷启动回退来源。
- 分块事务写入（5,000 行/事务），幂等 request_id 保护，失败置 failed 不留残缺 ready 批次。
"""
import csv
import json
import logging
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p4_3_common import (BatchWriter, REPO, connect, load_config,  # noqa: E402
                         sha256_file, utcnow)

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "logs", "popularity_batch.log")
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
STATS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "results", "popularity_batch_stats.json")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8"), logging.StreamHandler()],
)
log = logging.getLogger("p4_3.popularity")


def main():
    cfg = load_config("popularity_batch.json")
    src = os.path.join(REPO, cfg["source_file"])
    log.info("校验输入文件哈希 ...")
    actual_sha = sha256_file(src)
    if actual_sha != cfg["expected_source_sha256"]:
        log.error("输入文件 SHA256 不匹配：actual=%s expected=%s，停止",
                  actual_sha, cfg["expected_source_sha256"])
        return 2
    log.info("输入 SHA256 校验通过：%s", actual_sha)

    # 加载 stage4 映射（P4-1 已核验哈希；此处只读）
    with open(os.path.join(REPO, cfg["user_mapping"]), "r", encoding="utf-8") as f:
        user_map = json.load(f)  # bx_user_id -> user_index
    with open(os.path.join(REPO, cfg["book_mapping"]), "r", encoding="utf-8") as f:
        book_map = json.load(f)  # bx_book_id -> book_index
    user_idx_to_bx = {v: k for k, v in user_map.items()}
    # book_id_map 值为 {model_book_index, isbn, work_key}；stage5 book_index 即 model_book_index
    book_idx_to_bx = {v["model_book_index"]: k for k, v in book_map.items()}
    log.info("映射加载：users=%d books=%d", len(user_idx_to_bx), len(book_idx_to_bx))

    # 流式统计：图书计数 + 去重用户（不读验证/测试集）
    book_count = {}
    warm_user_idx = set()
    n_inter = 0
    with open(src, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ui = int(row["user_index"])
            bi = int(row["book_index"])
            book_count[bi] = book_count.get(bi, 0) + 1
            warm_user_idx.add(ui)
            n_inter += 1
    if n_inter != cfg["expected_interactions"]:
        log.error("交互数 %d != 预期 %d，停止", n_inter, cfg["expected_interactions"])
        return 2
    log.info("训练交互 %d 条；warm 用户 %d；候选图书 %d",
             n_inter, len(warm_user_idx), len(book_count))

    # 全局热门 Top-20（count 降序，bx_book_id 升序）
    ranked = sorted(
        ((bi, c) for bi, c in book_count.items() if bi in book_idx_to_bx),
        key=lambda x: (-x[1], int(book_idx_to_bx[x[0]])),  # bx_book_id 数值升序
    )
    top20 = [(book_idx_to_bx[bi], c) for bi, c in ranked[: cfg["top_k"]]]
    log.info("全局 Top-%d：%s", cfg["top_k"],
             [(b, c) for b, c in top20])

    # 用户集合：仅训练集中存在的 BX 用户
    missing = [i for i in warm_user_idx if i not in user_idx_to_bx]
    if missing:
        log.error("%d 个 user_index 无 bx 映射，停止", len(missing))
        return 2
    warm_users = sorted(user_idx_to_bx[i] for i in warm_user_idx)
    if len(warm_users) != cfg["expected_warm_users"]:
        log.error("warm 用户数 %d != 预期 %d，停止",
                  len(warm_users), cfg["expected_warm_users"])
        return 2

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
        "user_count": len(warm_users),
        "source_data_version": (
            f"{cfg['source_file']}:sha256={actual_sha};"
            f"user_id_map.json;book_id_map.json(stage4, P4-1 已核验)"
        ),
        "generation_config": {
            "ranking_rule": cfg["ranking_rule"],
            "tie_break": cfg["tie_break"],
            "score_type": cfg["score_type"],
            "reason_code": cfg["reason_code"],
            "note": cfg["note"],
            "input_interactions": n_inter,
            "candidate_books": len(book_count),
            "chunk_size": 5000,
        },
        "model_snapshot": {
            "source_file": cfg["source_file"],
            "source_sha256": actual_sha,
            "global": True,
            "personalized": False,
            "fallback_source": True,
        },
    }
    writer = None
    try:
        writer = BatchWriter(conn, batch_meta)
        log.info("批次 %s 开始写入（generating）...", batch_meta["batch_id"])
        rank = 0
        for bx_book, cnt in top20:
            rank += 1
            for uid in warm_users:
                writer.add_item(
                    (uid, cfg["user_id_type"], rank, str(bx_book),
                     cfg["book_id_type"], cnt, cfg["score_type"],
                     cfg["model_id"], cfg["model_version"],
                     cfg["candidate_source"], cfg["recommendation_type"],
                     0, None, 1, None),
                    cfg["reason_code"],
                    "训练集中正向交互数量较高（全局热门，非个性化）",
                    "rule",
                    json.dumps({"train_positive_count": cnt}, ensure_ascii=False),
                )
        res = writer.finish(extra_snapshot={
            "top20_books": [{"bx_book_id": b, "train_positive_count": c}
                            for b, c in top20],
        })
        log.info("写入完成：%s", res)
        stats = {
            "batch_id": batch_meta["batch_id"],
            "request_id": cfg["request_id"],
            "model_id": cfg["model_id"],
            "model_version": cfg["model_version"],
            "source_file": cfg["source_file"],
            "source_sha256": actual_sha,
            "input_interactions": n_inter,
            "warm_users": len(warm_users),
            "candidate_books": len(book_count),
            "top_k": cfg["top_k"],
            "items_written": res["item_count"],
            "db_count": res["db_count"],
            "reasons_written": writer.n_reasons,
            "top20": [{"bx_book_id": b, "count": c} for b, c in top20],
            "finished_at_utc": utcnow().isoformat() + "Z",
        }
        from p4_3_common import atomic_json
        atomic_json(STATS_PATH, stats)
        log.info("统计已写入 %s", STATS_PATH)
        return 0
    except Exception as e:
        if writer is not None:
            writer.fail("P4_3_WRITE_ERROR", e)
        log.exception("写入失败，批次已置 failed：%s", e)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
