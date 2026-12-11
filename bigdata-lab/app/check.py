import argparse
import json
from db import connect

parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["batch", "stream"])
parser.add_argument("run_id", nargs="?")
args = parser.parse_args()
with connect() as conn:
    with conn.cursor() as cursor:
        if args.mode == "batch":
            cursor.execute("SELECT city,n,total FROM batch_stats ORDER BY city")
            rows = cursor.fetchall()
            actual = {city: (n, float(total)) for city, n, total in rows}
            assert actual == {"北京": (2, 25.0), "上海": (1, 20.0), "广州": (1, 5.0)}, actual
        else:
            assert args.run_id
            cursor.execute("SELECT city,n,window_start FROM stream_stats WHERE run_id=%s", (args.run_id,))
            rows = cursor.fetchall()
            actual = {(str(start), city): n for city, n, start in rows}
            assert actual == {("2026-01-01 00:00:00", "北京"): 2,
                              ("2026-01-01 00:00:00", "上海"): 1,
                              ("2026-01-01 00:00:10", "广州"): 1}, actual
print(json.dumps({"mode": args.mode, "actual_rows": len(rows), "rows": rows}, ensure_ascii=False, default=str))
