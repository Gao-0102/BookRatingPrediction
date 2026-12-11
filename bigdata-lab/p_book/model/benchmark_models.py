# -*- coding: utf-8 -*-
"""三级基准模型（M5-1）：全局均值 / 出版社历史均分 / 作者历史均分。

口径说明（与任务书 FR-06 的差异如实记录）：
  任务书基准为"全局均值 / 题材均值 / 作者历史均分"。实现时题材标签仅来自
  Open Library 富化（feat_books 内 26/7312 = 0.4% 覆盖），无法支撑可评估的
  "题材均值"基准，故以覆盖率 99.6% 的"出版社历史均分"替代，题材维度改在
  消融实验中体现（no_subject 组）。数据集：feat_books 7,312 本，按书 80/20
  划分（seed=42），聚合均值为 leave-one-out 口径（评分粒度聚合）。
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_common import (load_feat_books, by_book_split, mae_rmse,
                          write_metrics, ensure_metrics_table, RUN_ID)

SPLIT = "by_book_80_20_seed42"


def main():
    ensure_metrics_table()
    rows = load_feat_books()
    train, test = by_book_split(rows)
    label = lambda r: float(r[3])  # avg_rating
    y_train = [label(r) for r in train]
    global_mean = sum(y_train) / len(y_train)
    print(f"feat_books={len(rows)} train={len(train)} test={len(test)} "
          f"global_mean(train)={global_mean:.3f}")

    def evaluate(pred_fn, name, note):
        pairs = [(pred_fn(r), label(r)) for r in test]
        mae, rmse = mae_rmse(pairs)
        print(f"{name:24s} MAE={mae:.4f} RMSE={rmse:.4f}")
        write_metrics(model_name=name, dataset_split=SPLIT, ablation_tag="full",
                      mae=round(mae, 4), rmse=round(rmse, 4),
                      hyperparams={"note": note, "n_train": len(train), "n_test": len(test)})
        return mae, rmse

    evaluate(lambda r: global_mean, "bench_global_mean",
             "基准0：训练集标签全局均值")
    evaluate(lambda r: float(r[5]) if r[5] is not None else global_mean,
             "bench_publisher_hist_mean",
             "基准1：出版社 leave-one-out 历史均分（缺失回退全局均值；替代任务书题材均值，题材覆盖仅0.4%）")
    evaluate(lambda r: float(r[4]) if r[4] is not None else global_mean,
             "bench_author_hist_mean",
             "基准2：作者 leave-one-out 历史均分（缺失回退全局均值）")
    print(f"[BENCH_PASS] run_id={RUN_ID}")


if __name__ == "__main__":
    main()
