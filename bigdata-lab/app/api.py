from fastapi import FastAPI
from .db import connect

app = FastAPI(title="大数据实训 · 合成样本")


@app.get("/api/stats")
def stats():
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT city,n,total FROM batch_stats ORDER BY city")
            return [{"city": city, "n": n, "total": float(total)} for city, n, total in cursor.fetchall()]
