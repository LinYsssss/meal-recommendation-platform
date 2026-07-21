from __future__ import annotations

from typing import Any

import pandas as pd
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection, Engine

from backend import config

_ENGINE: Engine | None = None


def get_engine(database_url: str | None = None) -> Engine:
    """返回连接池化 SQLAlchemy Engine；Web 进程内复用同一连接池。"""
    global _ENGINE
    if database_url:
        return create_engine(database_url, pool_pre_ping=True, future=True)
    if _ENGINE is None:
        _ENGINE = create_engine(config.MYSQL_URL, pool_pre_ping=True, future=True)
    return _ENGINE


def connect(database_url: str | None = None) -> Connection:
    """从 MySQL 连接池取得一个连接，支持 ``with connect() as conn``。"""
    return get_engine(database_url).connect()


def _statement(sql: str, params: tuple[Any, ...]) -> tuple[Any, dict[str, Any]]:
    """把旧查询中的 ``?`` 占位符转换为 SQLAlchemy 命名参数。"""
    chunks = sql.split("?")
    if len(chunks) - 1 != len(params):
        raise ValueError("SQL placeholder count does not match parameter count")
    if not params:
        return text(sql), {}
    rendered = chunks[0]
    bound: dict[str, Any] = {}
    for index, value in enumerate(params):
        name = f"p{index}"
        rendered += f":{name}{chunks[index + 1]}"
        bound[name] = value
    return text(rendered), bound


def rows(conn: Connection, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    statement, bound = _statement(sql, params)
    return [dict(row) for row in conn.execute(statement, bound).mappings().all()]


def one(conn: Connection, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    statement, bound = _statement(sql, params)
    row = conn.execute(statement, bound).mappings().first()
    return dict(row) if row else None


def table_exists(conn: Connection, table: str) -> bool:
    return inspect(conn).has_table(table)


def dataframe(conn: Connection, sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    statement, bound = _statement(sql, params)
    return pd.read_sql_query(statement, conn, params=bound)
