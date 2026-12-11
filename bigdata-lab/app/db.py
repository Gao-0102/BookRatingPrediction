import os
import pymysql


def connect():
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "mysql"),
        user=os.environ.get("MYSQL_USER", "student"),
        password=os.environ.get("MYSQL_PASSWORD", "lab_student_only_2026"),
        database=os.environ.get("MYSQL_DATABASE", "practicum"),
        charset="utf8mb4", autocommit=False,
        # Demo server uses its automatically generated certificate. TLS enables
        # caching_sha2_password without a heavyweight client RSA dependency.
        ssl={"check_hostname": False},
    )
