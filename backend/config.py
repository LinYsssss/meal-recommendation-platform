from __future__ import annotations

import os
from urllib.parse import quote_plus


def build_mysql_url() -> str:
    """根据虚拟机/Docker环境变量生成 SQLAlchemy MySQL 连接串。"""
    explicit = os.getenv("MYSQL_URL")
    if explicit:
        return explicit
    user = quote_plus(os.getenv("MYSQL_USER", "mealrec"))
    password = quote_plus(os.getenv("MYSQL_PASSWORD", "mealrec123"))
    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = os.getenv("MYSQL_PORT", "3306")
    database = os.getenv("MYSQL_DATABASE", "meal_recommendation")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"


MYSQL_URL = build_mysql_url()
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "5000"))
