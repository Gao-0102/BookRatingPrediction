# -*- coding: utf-8 -*-
"""P4-2 执行前/后数据库结构快照（只读）。

用法:
  python p4_2_snapshot.py <输出路径.json>
输出: 每张表 SHOW CREATE TABLE + 行数 + 索引。不修改任何数据。
凭据从 bigdata-lab/.env 读取，不打印。
"""
import json
import os
import sys
from datetime import datetime, timezone

import pymysql

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
ENV_PATH = os.path.join(REPO, "bigdata-lab", ".env")


def load_env():
    env = {}
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
    return env


def main():
    out_path = os.path.abspath(sys.argv[1])
    env = load_env()
    conn = pymysql.connect(
        host="127.0.0.1", port=int(env.get("MYSQL_PORT", "13316")),
        user="student", password=env["MYSQL_PASSWORD"],
        database="practicum", charset="utf8mb4",
    )
    cur = conn.cursor()
    cur.execute("SHOW TABLES")
    tables = [r[0] for r in cur.fetchall()]
    snap = {
        "schema_version": "p4_2.db_snapshot.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "database": "practicum",
        "table_count": len(tables),
        "tables": {},
    }
    for t in sorted(tables):
        cur.execute(f"SHOW CREATE TABLE `{t}`")
        create_sql = cur.fetchone()[1]
        cur.execute(f"SELECT COUNT(*) FROM `{t}`")
        n = cur.fetchone()[0]
        cur.execute(f"SHOW INDEX FROM `{t}`")
        idx = [
            {"Key_name": r[2], "Non_unique": r[1], "Seq_in_index": r[3], "Column_name": r[4]}
            for r in cur.fetchall()
        ]
        snap["tables"][t] = {
            "row_count": n,
            "create_sql_sha256": __import__("hashlib").sha256(create_sql.encode("utf-8")).hexdigest(),
            "create_sql": create_sql,
            "indexes": idx,
        }
    conn.close()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)
    print("snapshot ok:", out_path, "tables:", snap["table_count"])


if __name__ == "__main__":
    main()
