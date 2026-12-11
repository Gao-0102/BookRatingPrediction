import os
import pymysql


def connect():
    password = os.environ.get("MYSQL_PASSWORD")
    if not password:
        raise RuntimeError(
            "MYSQL_PASSWORD 未设置：请在 bigdata-lab/.env 中配置"
            "（参考 .env.example），容器环境变量由 compose 注入"
        )
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "mysql"),
        user=os.environ.get("MYSQL_USER", "student"),
        password=password,
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        # Demo server uses its automatically generated certificate. TLS enables
        # caching_sha2_password without a heavyweight client RSA dependency.
        ssl={"check_hostname": False},
    )
