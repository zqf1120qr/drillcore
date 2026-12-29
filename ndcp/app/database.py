"""PostgreSQL 连接：与 drillcore 相同的配置变量与 UTF8 处理方式。"""
from __future__ import annotations

import json
import os

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

from .config import SCHEMA


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.environ["DB_NAME"],
        # 库为 SQL_ASCII 时显式按 UTF8 解码
        query={"client_encoding": "utf8"},
    )


engine = create_engine(
    database_url(),
    pool_pre_ping=True,
    hide_parameters=True,
    json_serializer=lambda value: json.dumps(value, ensure_ascii=False),
)
SessionLocal = sessionmaker(engine)
