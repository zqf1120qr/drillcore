# -*- coding: utf-8 -*-
"""为 120 万钻孔目录建立 FTS5 trigram 索引，支持中文关键词秒级检索。"""
import os
import sqlite3
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_d = Path(os.getenv("NDCP_DATA_DIR", "data"))
DB = (_d if _d.is_absolute() else HERE.parent / _d).resolve() / "ndcp_full.db"


def main():
    con = sqlite3.connect(DB)
    t0 = time.time()
    con.execute("DROP TABLE IF EXISTS catalog_fts")
    con.execute("CREATE VIRTUAL TABLE catalog_fts USING fts5(data_id UNINDEXED, text, tokenize='trigram')")
    con.execute("""INSERT INTO catalog_fts (data_id, text)
        SELECT data_id, coalesce(zkbh,'')||' '||coalesce(xmmc,'')||' '||coalesce(zkmc,'')||' '||
               coalesce(zkwz,'')||' '||coalesce(data_id,'')
        FROM ndcp_catalog""")
    con.commit()
    print("FTS rows", con.execute("SELECT COUNT(*) FROM catalog_fts").fetchone()[0], "sec", round(time.time() - t0, 1))
    r = con.execute("SELECT data_id FROM catalog_fts WHERE catalog_fts MATCH ? LIMIT 3", ('"茶洛"',)).fetchall()
    print("test 茶洛", len(r), r[:2])
    con.close()


if __name__ == "__main__":
    main()
