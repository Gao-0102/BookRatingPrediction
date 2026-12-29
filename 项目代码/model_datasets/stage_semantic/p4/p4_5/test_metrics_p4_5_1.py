# -*- coding: utf-8 -*-
"""P4-5.1 修复五：离线评估指标单元测试（防分母错误复发）。

验证 evaluate_dynamic.metrics_at_k 的定义：
- Precision@K = Top-K 命中数 / K（分母恒为 K）；
- Precision@20 宏平均 == 平均命中数 / 20（v1 报告曾把平均命中数写成 10 倍）；
- HitRate@20、Recall@20、MRR@20 边界行为。
运行：python test_metrics_p4_5_1.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from evaluate_dynamic import metrics_at_k  # noqa: E402

RESULTS = []


def ok(name, passed, detail=""):
    RESULTS.append(bool(passed))
    print(("PASS " if passed else "FAIL ") + name + (" | " + str(detail) if detail else ""))


def approx(a, b, eps=1e-12):
    return abs(a - b) < eps


def main():
    k = 20
    # M1：无命中 → 全零
    m = metrics_at_k(["1", "2", "3"], set(), k)
    ok("M1.no_hit_all_zero", m["hit"] == 0 and m["hits"] == 0
       and m["precision"] == 0.0 and m["recall"] == 0.0
       and m["reciprocal_rank"] == 0.0)

    # M2：3 本命中（排名 2/5/18）→ precision=3/20，MRR=1/2，recall=3/6
    m = metrics_at_k(["x", "a", "y", "z", "b", "c", "d", "e", "f", "g",
                      "h", "i", "j", "k", "l", "m", "n", "o", "p", "q"],
                     {"a", "b", "c", "r", "s", "t"}, k)
    ok("M2.precision_denominator_is_k", approx(m["precision"], 3 / 20),
       f"precision={m['precision']}")
    ok("M2.mrr_first_hit_rank2", approx(m["reciprocal_rank"], 0.5))
    ok("M2.recall_over_holdout_size", approx(m["recall"], 3 / 6),
       f"recall={m['recall']}")
    ok("M2.hit_flag", m["hit"] == 1 and m["hits"] == 3)

    # M3：20 本全命中 → precision=1.0
    m = metrics_at_k([str(i) for i in range(20)], {str(i) for i in range(20)}, k)
    ok("M3.full_hit_precision_one", approx(m["precision"], 1.0))

    # M4：命中数超出 Top-K 截断（留出 30 本，Top-20 全命中）→ hits=20
    m = metrics_at_k([str(i) for i in range(20)],
                     {str(i) for i in range(30)}, k)
    ok("M4.hits_capped_at_k", m["hits"] == 20 and approx(m["precision"], 1.0)
       and approx(m["recall"], 20 / 30))

    # M5：宏平均一致性——平均命中/20 == 平均 Precision@20（分母一致性核心断言）
    per_user_hits = [3, 0, 7, 1]
    precisions = []
    for h in per_user_hits:
        ranked = [f"hit{i}" for i in range(h)] + \
                 [f"fill{i}" for i in range(k - h)]
        hits_set = {f"hit{i}" for i in range(h)}
        precisions.append(metrics_at_k(ranked, hits_set, k)["precision"])
    avg_p = sum(precisions) / len(precisions)
    avg_h = sum(per_user_hits) / len(per_user_hits)
    ok("M5.macro_precision_equals_avg_hits_over_k",
       approx(avg_p, avg_h / k), f"avgP={avg_p} avgH/20={avg_h / k}")
    # 反例锚点：若分母误用 200，P@20 会比正确值小 10 倍（v1 报告错误形态）
    ok("M5b.not_tenfold_smaller", not approx(avg_p, avg_h / 200),
       "guard against v1 report bug (avg hits mis-scaled x10)")

    # M6：reciprocal_rank 无命中为 0、首位命中为 1
    ok("M6.rr_bounds",
       metrics_at_k(["a", "b"], {"a"}, k)["reciprocal_rank"] == 1.0
       and metrics_at_k(["x", "a"], {"a"}, k)["reciprocal_rank"] == 0.5)

    print(f"\n== {sum(RESULTS)} passed / {len(RESULTS) - sum(RESULTS)} failed ==")
    import json as _json
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    with open(os.path.join(HERE, "results", "p4_5_1_metrics_test_results.json"),
              "w", encoding="utf-8") as f:
        _json.dump({"schema_version": "p4_5_1.metrics_tests.v1",
                    "passed": sum(RESULTS), "total": len(RESULTS),
                    "all_passed": all(RESULTS)}, f, indent=1)
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
