import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def database_url() -> URL:
    """使用现有配置构建 psycopg 连接地址，保留密码中的特殊字符。"""
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.environ["DB_NAME"],
        # 显式指定 UTF8：库若为 SQL_ASCII，psycopg 3 会把文本返回成 bytes，
        # 导致 SQLAlchemy 解析版本号时报错。此处强制按 UTF8 解码。
        query={"client_encoding": "utf8"},
    )


engine = create_engine(
    database_url(),
    pool_pre_ping=True,
    hide_parameters=True,
    # SQL_ASCII 库解析 JSONB 时无法将中文 Unicode 转义转换为服务端编码。
    json_serializer=lambda value: json.dumps(value, ensure_ascii=False),
)
SessionLocal = sessionmaker(engine)

