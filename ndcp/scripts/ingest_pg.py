# -*- coding: utf-8 -*-
"""把系统D全量数据（data/ndcp_full.db）导入服务器 PostgreSQL 的独立 schema `ndcp`。

- 复用 drillcore/.env 的连接配置（DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD）
- 不修改 public 下 drillcore 现有表；全部对象位于 schema `ndcp`
- 幂等：先 DROP 再 CREATE（仅限 ndcp schema）
- 安装 pg_trgm 并为目录搜索列建 GIN 索引

用法：python scripts/ingest_pg.py
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
_d = Path(os.getenv("NDCP_DATA_DIR", "data"))
DATA = (_d if _d.is_absolute() else ROOT / _d).resolve()
SQLITE = DATA / "ndcp_full.db"
_ENV_CANDIDATES = [
    os.getenv("NDCP_ENV_FILE"), ROOT / ".env", ROOT.parent / ".env", ROOT.parent / "drillcore" / ".env",
]


def env_cfg() -> dict:
    env_file = next((Path(p) for p in _ENV_CANDIDATES if p and Path(p).exists()), None)
    if env_file is None:
        raise SystemExit("未找到 .env")
    s = env_file.read_text(encoding="utf-8")
    cfg = {k: re.search(rf"^{k}=(.*)$", s, re.M).group(1).strip()
           for k in ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"]}
    cfg["dsn"] = (f"host={cfg['DB_HOST']} port={cfg['DB_PORT']} dbname={cfg['DB_NAME']} "
                  f"user={cfg['DB_USER']} password={cfg['DB_PASSWORD']} connect_timeout=20")
    return cfg


DDL = """
CREATE SCHEMA IF NOT EXISTS ndcp;

DROP TABLE IF EXISTS ndcp.catalog, ndcp.core, ndcp.core_detail, ndcp.yanxin,
                     ndcp.admin_stat, ndcp.thematic, ndcp.crawl_log;

CREATE TABLE ndcp.catalog (
    data_id  text PRIMARY KEY,
    zkbh     text,
    zkmc     text,
    xmmc     text,
    zklx     text,
    zklb     text,
    zksd     numeric(9,2),
    zkwz     text,
    sheng    text,
    shi      text,
    xian     text,
    xzqhdm   text,
    lon      double precision,
    lat      double precision,
    bgdwmc   text,
    swdzldh  text,
    kkgch    text,
    zkrq     text,
    xmid     text,
    search_text text
);

CREATE TABLE ndcp.core (
    data_id  text PRIMARY KEY,
    zkbh     text,
    zkmc     text,
    xmmc     text,
    zklx     text,
    zklb     text,
    zksd     numeric(9,2),
    zkwz     text,
    sheng    text,
    shi      text,
    xian     text,
    xzqhdm   text,
    lon      double precision,
    lat      double precision,
    bgdwmc   text,
    swdzldh  text,
    kkgch    text,
    zkrq     text,
    xmid     text,
    data_kind text,
    zklll    numeric(10,2),
    data_extend text
);

CREATE TABLE ndcp.core_detail (
    data_id  text PRIMARY KEY,
    zkbh     text,
    zkmc     text,
    xmmc     text,
    zklx     text,
    zklb     text,
    zksd     numeric(9,2),
    zkwz     text,
    sheng    text,
    shi      text,
    xian     text,
    lon      double precision,
    lat      double precision,
    bgdwmc   text,
    swdzldh  text,
    kkgch    text,
    zkrq     text,
    xmid     text,
    data_kind text,
    zklll    numeric(10,2),
    data_extend text,
    raw      jsonb NOT NULL
);

CREATE TABLE ndcp.yanxin (
    data_id text PRIMARY KEY,
    zkbh    text,
    zkmc    text,
    zklx    text,
    zklb    text,
    lon     double precision,
    lat     double precision,
    hasgp   text
);

CREATE TABLE ndcp.admin_stat (
    level   text NOT NULL,
    name    text NOT NULL,
    total   integer,
    lon     double precision,
    lat     double precision,
    abbr    text,
    PRIMARY KEY (level, name)
);

CREATE TABLE ndcp.thematic (
    kind    text NOT NULL,
    data_id text NOT NULL,
    payload jsonb,
    PRIMARY KEY (kind, data_id)
);

CREATE TABLE ndcp.crawl_log (
    id     bigserial PRIMARY KEY,
    name   text,
    method text,
    url    text,
    status text,
    rows   integer,
    ms     integer,
    err    text,
    at     text
);

"""


def copy_rows(pg: psycopg.Connection, sqlite_con: sqlite3.Connection, src_table: str, cols: list[str],
              target_table: str | None = None, target_cols: list[str] | None = None, transform=None):
    t0 = time.time()
    target_table = target_table or (src_table[5:] if src_table.startswith("ndcp_") else src_table)
    target_cols = target_cols or cols
    cur = sqlite_con.execute(f"SELECT {','.join(cols)} FROM {src_table}")
    with pg.cursor() as cur_pg:
        with cur_pg.copy(f"COPY ndcp.{target_table} ({','.join(target_cols)}) FROM STDIN") as cp:
            n = 0
            for row in cur:
                if transform:
                    row = transform(row)
                cp.write_row(row)
                n += 1
    print(f"COPY ndcp.{target_table}: {n:,} rows, {time.time()-t0:.1f}s", flush=True)
    return n


def main():
    cfg = env_cfg()
    print("connect", cfg["DB_HOST"], cfg["DB_PORT"], cfg["DB_NAME"], flush=True)
    pg = psycopg.connect(cfg["dsn"], autocommit=False)
    sqlite_con = sqlite3.connect(SQLITE)
    t0 = time.time()

    with pg.cursor() as cur:
        cur.execute(DDL)
        cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    pg.commit()
    print("DDL ok", round(time.time() - t0, 1), "s", flush=True)

    # catalog：追加 search_text
    cat_cols = ["data_id", "zkbh", "zkmc", "xmmc", "zklx", "zklb", "zksd", "zkwz", "sheng", "shi", "xian",
                "xzqhdm", "lon", "lat", "bgdwmc", "swdzldh", "kkgch", "zkrq", "xmid"]
    copy_rows(pg, sqlite_con, "ndcp_catalog", cat_cols, target_cols=cat_cols + ["search_text"],
              transform=lambda r: tuple(r) + (
                  " ".join(str(x) for x in (r[1], r[3], r[2], r[7], r[0]) if x is not None),))
    copy_rows(pg, sqlite_con, "ndcp_core",
              ["data_id", "zkbh", "zkmc", "xmmc", "zklx", "zklb", "zksd", "zkwz", "sheng", "shi", "xian",
               "xzqhdm", "lon", "lat", "bgdwmc", "swdzldh", "kkgch", "zkrq", "xmid", "data_kind", "zklll", "data_extend"])
    copy_rows(pg, sqlite_con, "ndcp_core_detail",
              ["data_id", "zkbh", "zkmc", "xmmc", "zklx", "zklb", "zksd", "zkwz", "sheng", "shi", "xian",
               "lon", "lat", "bgdwmc", "swdzldh", "kkgch", "zkrq", "xmid", "data_kind", "zklll", "data_extend", "raw_json"],
              target_table="core_detail",
              target_cols=["data_id", "zkbh", "zkmc", "xmmc", "zklx", "zklb", "zksd", "zkwz", "sheng", "shi", "xian",
                           "lon", "lat", "bgdwmc", "swdzldh", "kkgch", "zkrq", "xmid", "data_kind", "zklll", "data_extend", "raw"],
              transform=lambda r: tuple(r[:-1]) + (r[-1] or "{}",))
    copy_rows(pg, sqlite_con, "ndcp_yanxin",
              ["data_id", "zkbh", "zkmc", "zklx", "zklb", "lon", "lat", "hasgp"])
    copy_rows(pg, sqlite_con, "ndcp_admin_stat",
              ["level", "name", "total", "lon", "lat", "abbr"])
    copy_rows(pg, sqlite_con, "ndcp_thematic",
              ["kind", "data_id", "payload"])
    copy_rows(pg, sqlite_con, "crawl_log",
              ["name", "method", "url", "status", "rows", "ms", "err", "at"],
              target_table="crawl_log")
    pg.commit()

    print("build indexes...", flush=True)
    with pg.cursor() as cur:
        cur.execute("CREATE INDEX ix_catalog_sheng ON ndcp.catalog (sheng)")
        cur.execute("CREATE INDEX ix_catalog_zklx ON ndcp.catalog (zklx)")
        cur.execute("CREATE INDEX ix_catalog_zksd ON ndcp.catalog (zksd)")
        cur.execute("CREATE INDEX ix_catalog_trgm ON ndcp.catalog USING gin (search_text gin_trgm_ops)")
        cur.execute("CREATE INDEX ix_core_sheng ON ndcp.core (sheng)")
        cur.execute("CREATE INDEX ix_core_trgm ON ndcp.core USING gin ((coalesce(zkbh,'')||' '||coalesce(xmmc,'')||' '||coalesce(zkmc,'')) gin_trgm_ops)")
        cur.execute("CREATE INDEX ix_yanxin_lonlat ON ndcp.yanxin (lon, lat)")
    pg.commit()
    print("indexes ok", round(time.time() - t0, 1), "s", flush=True)

    with pg.cursor() as cur:
        cur.execute("ANALYZE ndcp.catalog; ANALYZE ndcp.core; ANALYZE ndcp.core_detail; ANALYZE ndcp.yanxin; ANALYZE ndcp.admin_stat;")
        cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname='ndcp' ORDER BY relname")
        print("counts:", cur.fetchall())
        cur.execute("SELECT pg_size_pretty(pg_total_relation_size('ndcp.catalog')), pg_size_pretty(pg_database_size(current_database()))")
        print("sizes:", cur.fetchone())
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) SELECT count(*) FROM ndcp.catalog WHERE search_text ILIKE '%上杭%'")
        print("EXPLAIN:", [r[0] for r in cur.fetchall()][-2:])
    pg.commit()
    print("TOTAL", round(time.time() - t0, 1), "s", flush=True)
    sqlite_con.close()
    pg.close()


if __name__ == "__main__":
    main()
