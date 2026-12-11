# -*- coding: utf-8 -*-
"""M5 建模公共模块：DB 连接、指标落库、数据加载。

运行环境：workspace 容器（python3 /lab/p_book/model/*.py）
数据口径：
  - 评分预测标签 = 本书显式评分均值（feat_books.avg_rating，显式评分 >=8 条的书，7,312 本）
  - 协同过滤交互 = bx_ratings_clean 全部显式评分（383,793 条，1-10）按隐式反馈协议使用
诚实性：所有指标来自真实训练/评估，无预填数字。
"""
import sys
import json
import random
import datetime

sys.path.insert(0, "/lab/app")
from db import connect  # noqa: E402

RUN_ID = datetime.datetime.now().strftime("m5_%Y%m%d_%H%M%S")

METRICS_DDL = """
CREATE TABLE IF NOT EXISTS model_metrics (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  run_id VARCHAR(32) NOT NULL,
  model_name VARCHAR(64) NOT NULL,
  model_version VARCHAR(16) NOT NULL DEFAULT 'v1',
  dataset_split VARCHAR(64) NOT NULL,
  ablation_tag VARCHAR(64) NOT NULL DEFAULT 'full',
  mae DECIMAL(6,4) NULL,
  rmse DECIMAL(6,4) NULL,
  recall_at_10 DECIMAL(6,4) NULL,
  ndcg_at_10 DECIMAL(6,4) NULL,
  hyperparams JSON NULL,
  trained_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_mm_name (model_name),
  INDEX idx_mm_time (trained_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def ensure_metrics_table():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(METRICS_DDL)
        conn.commit()


def write_metrics(model_name, dataset_split, ablation_tag="full",
                  mae=None, rmse=None, recall_at_10=None, ndcg_at_10=None,
                  hyperparams=None, model_version="v1"):
    sql = ("INSERT INTO model_metrics "
           "(run_id, model_name, model_version, dataset_split, ablation_tag, "
           " mae, rmse, recall_at_10, ndcg_at_10, hyperparams) "
           "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)")
    hp = json.dumps(hyperparams or {}, ensure_ascii=False)
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (RUN_ID, model_name, model_version, dataset_split,
                              ablation_tag, mae, rmse, recall_at_10, ndcg_at_10, hp))
        conn.commit()


def load_feat_books():
    """返回 [(isbn, pub_year, n_ratings, avg_rating, author_loo_mean,
              publisher_loo_mean, author, publisher, ol_subjects)]"""
    sql = ("SELECT isbn, pub_year, n_ratings, avg_rating, author_loo_mean, "
           "publisher_loo_mean, author, publisher, ol_subjects FROM feat_books")
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()


def load_ratings():
    """返回 [(user_id, isbn, rating)]，全量显式评分。"""
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id, isbn, rating FROM bx_ratings_clean")
            return cur.fetchall()


def mae_rmse(pairs):
    """pairs: [(pred, true)] -> (mae, rmse)"""
    n = len(pairs)
    se = 0.0
    ae = 0.0
    for p, t in pairs:
        e = p - t
        ae += abs(e)
        se += e * e
    return ae / n, (se / n) ** 0.5


def by_book_split(rows, test_ratio=0.2, seed=42):
    """按书划分（防泄漏）：isbn 为键的行随机 80/20。"""
    idx = list(range(len(rows)))
    random.Random(seed).shuffle(idx)
    cut = int(len(rows) * (1 - test_ratio))
    train = [rows[i] for i in idx[:cut]]
    test = [rows[i] for i in idx[cut:]]
    return train, test
