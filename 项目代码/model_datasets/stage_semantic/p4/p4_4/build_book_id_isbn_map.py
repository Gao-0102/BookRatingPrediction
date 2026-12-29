"""P4-4 生成 bx_book_id -> isbn 轻量映射文件（API 容器内可读）。

来源：项目代码/model_datasets/processed/unified_books.csv（只读）
输出：bigdata-lab/data/book_id_isbn_map.csv（270,997 行，仅 bx_book_id,isbn 两列）

生成一次即可；API 启动后懒加载缓存，只读不写。
"""
import csv
import os

def _repo_root():
    p = os.path.abspath(__file__)
    for _ in range(6):
        p = os.path.dirname(p)
    return p


SRC = os.path.join(_repo_root(), "项目代码", "model_datasets",
                   "processed", "unified_books.csv")
DST = os.path.join(_repo_root(), "bigdata-lab", "data",
                   "book_id_isbn_map.csv")

os.makedirs(os.path.dirname(DST), exist_ok=True)
n = 0
with open(SRC, encoding="utf-8-sig") as f, \
        open(DST, "w", encoding="utf-8", newline="") as out:
    w = csv.writer(out)
    w.writerow(["bx_book_id", "isbn"])
    for row in csv.DictReader(f):
        isbn = row.get("isbn") or row.get("isbn_norm") or ""
        if isbn:
            w.writerow([row["bx_book_id"], isbn])
            n += 1
print(f"written {n} rows -> {DST}")
