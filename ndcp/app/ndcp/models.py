"""系统D 数据表定义（只读，表结构由 scripts/ingest_pg.py 建立）。"""
from sqlalchemy import BigInteger, Column, Float, Integer, MetaData, Numeric, Table, Text
from sqlalchemy.dialects.postgresql import JSONB

from ..config import SCHEMA

metadata = MetaData(schema=SCHEMA)


def _base_columns(with_xzqhdm: bool = True):
    cols = [
        Column("data_id", Text, primary_key=True),
        Column("zkbh", Text),
        Column("zkmc", Text),
        Column("xmmc", Text),
        Column("zklx", Text),
        Column("zklb", Text),
        Column("zksd", Numeric(9, 2)),
        Column("zkwz", Text),
        Column("sheng", Text),
        Column("shi", Text),
        Column("xian", Text),
    ]
    if with_xzqhdm:
        cols.append(Column("xzqhdm", Text))
    cols += [
        Column("lon", Float),
        Column("lat", Float),
        Column("bgdwmc", Text),
        Column("swdzldh", Text),
        Column("kkgch", Text),
        Column("zkrq", Text),
        Column("xmid", Text),
    ]
    return cols


catalog = Table(
    "catalog", metadata,
    *_base_columns(),
    Column("search_text", Text),
)

core = Table(
    "core", metadata,
    *_base_columns(),
    Column("data_kind", Text),
    Column("zklll", Numeric(10, 2)),
    Column("data_extend", Text),
)

core_detail = Table(
    "core_detail", metadata,
    *_base_columns(with_xzqhdm=False),
    Column("data_kind", Text),
    Column("zklll", Numeric(10, 2)),
    Column("data_extend", Text),
    Column("raw", JSONB),
)

yanxin = Table(
    "yanxin", metadata,
    Column("data_id", Text, primary_key=True),
    Column("zkbh", Text),
    Column("zkmc", Text),
    Column("zklx", Text),
    Column("zklb", Text),
    Column("lon", Float),
    Column("lat", Float),
    Column("hasgp", Text),
)

admin_stat = Table(
    "admin_stat", metadata,
    Column("level", Text, primary_key=True),
    Column("name", Text, primary_key=True),
    Column("total", Integer),
    Column("lon", Float),
    Column("lat", Float),
    Column("abbr", Text),
)

thematic = Table(
    "thematic", metadata,
    Column("kind", Text, primary_key=True),
    Column("data_id", Text, primary_key=True),
    Column("payload", JSONB),
)

crawl_log = Table(
    "crawl_log", metadata,
    Column("id", BigInteger, primary_key=True),
    Column("name", Text),
    Column("method", Text),
    Column("url", Text),
    Column("status", Text),
    Column("rows", Integer),
    Column("ms", Integer),
    Column("err", Text),
    Column("at", Text),
)

ALL_TABLES = {
    "catalog": catalog,
    "core": core,
    "core_detail": core_detail,
    "yanxin": yanxin,
    "admin_stat": admin_stat,
    "thematic": thematic,
    "crawl_log": crawl_log,
}
