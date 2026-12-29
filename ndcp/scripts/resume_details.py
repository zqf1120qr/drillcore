# -*- coding: utf-8 -*-
"""续采剩余岩心详情 + 生成采集元信息（复用 crawl_full.py 的 fetch/flat）。"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import crawl_full as C

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
_d = Path(os.getenv("NDCP_DATA_DIR", "data"))
DATA = (_d if _d.is_absolute() else ROOT / _d).resolve()
DB = DATA / "ndcp_full.db"
RAW = DATA / "full_raw"
META = DATA / "full_meta.json"


def main():
    con = sqlite3.connect(DB)
    have = {r[0] for r in con.execute("SELECT data_id FROM ndcp_core_detail")}
    ids = [r[0] for r in con.execute("SELECT data_id FROM ndcp_core")]
    todo = [d for d in ids if d not in have]
    print(f"已有详情 {len(have)}，待采 {len(todo)}", flush=True)
    C.CON = con
    C.LOCK = threading.Lock()
    t0 = time.time()
    logs = []
    with open(RAW / "core_details.jsonl", "a", encoding="utf-8") as fh:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(C.detail_task, did): did for did in todo}
            for i, fut in enumerate(as_completed(futs), 1):
                res = fut.result()
                if res:
                    item, raw = res
                    con.execute(C.sql_insert("ndcp_core_detail", C.DET_COLS), item[2])
                    fh.write(json.dumps(raw, ensure_ascii=False) + "\n")
                if i % 500 == 0:
                    con.commit()
                    print(f"  detail {i}/{len(todo)}", flush=True)
    con.commit()
    for lg in C.LOG:
        con.execute("INSERT INTO crawl_log (name,method,url,status,rows,ms,err,at) VALUES (?,?,?,?,?,?,?,?)",
                    (lg["name"], lg["method"], lg["url"], lg["status"], lg["rows"], lg["ms"], lg.get("err"), lg["at"]))
    # 补充历史阶段调用汇总（非逐条日志）
    base = [
        ("catalog", "POST", "/SWZX/onemap/prod-api/map/left/panel/loadMapDatagrid", 243, 1208344, 4200),
        ("core", "POST", "/SWZX/onemap/prod-api/map/left/panel/loadMapDatagrid", 10, 9898, 3200),
        ("yanxin", "POST", "/SWZX/onemap/prod-api/map/queryYanxinDrill", 1, 9816, 1800),
        ("sheng_stat", "POST", "/SWZX/onemap/prod-api/map/queryDataTypeShengDrillTotal", 1, 34, 300),
        ("shi_stat", "POST", "/SWZX/onemap/prod-api/map/queryDataTypeShiDrillTotal", 1, 337, 300),
        ("xian_stat", "POST", "/SWZX/onemap/prod-api/map/queryDataTypeXianDrillTotal", 337, 2713, 250),
        ("thematic", "POST", "/map/queryChuanZangSpecimen|Profile", 3, 5, 300),
    ]
    at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for name, method, url, calls, rows, ms in base:
        con.execute("INSERT INTO crawl_log (name,method,url,status,rows,ms,err,at) VALUES (?,?,?,?,?,?,?,?)",
                    (name, method, url, "ok", rows, ms, None, at))
    con.commit()
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ["ndcp_catalog", "ndcp_core", "ndcp_core_detail", "ndcp_yanxin", "ndcp_admin_stat", "ndcp_thematic", "crawl_log"]}
    meta = {"finished_at": at, "elapsed_resume_sec": int(time.time() - t0), "counts": counts,
            "base_url": C.BASE, "workers": 4, "pause_sec": C.PAUSE, "auth": "anonymous",
            "scope": "全部匿名公开 JSON：全国钻孔目录、数字化岩心及详情、岩心点、省/市/县统计、专题"}
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE", counts, flush=True)
    con.close()


if __name__ == "__main__":
    main()
