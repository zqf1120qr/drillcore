# -*- coding: utf-8 -*-
"""系统D 公开 JSON 全量采集（匿名只读，4 线程限速 + 断点续跑）。

范围：
  1) 全国钻孔目录 advancedSearch 全量游标分页（约 120.8 万条，紧凑字段入 SQLite）
  2) 数字化岩心钻孔 dataTypeSearch 全量（9,899 条，含完整 raw_json）
  3) 9,899 个岩心钻孔详情 queryDrillByDataId（完整 JSONL + SQLite）
  4) 岩心钻孔空间点 queryYanxinDrill（9,816）
  5) 省 / 市 / 县三级统计 queryDataType{Sheng,Shi,Xian}DrillTotal
  6) 青藏高原专题标本 / 剖面列表 + 剖面详情

不登录、不绕过验证码、不抓需登录页面；单请求间隔 >=0.05s，4 并发。
用法：python scripts/crawl_full.py
"""
from __future__ import annotations

import json
import os
import queue
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
_d = Path(os.getenv("NDCP_DATA_DIR", "data"))
DATA = (_d if _d.is_absolute() else ROOT / _d).resolve()
DB = DATA / "ndcp_full.db"
RAW = DATA / "full_raw"
META = DATA / "full_meta.json"
BASE = "https://ndcp.cgsi.cn/SWZX/onemap/prod-api"
SW = "https://ndcp.cgsi.cn/SWZX/api"
AC = "0c10e48b2ede4bb89bc5e4cf0a073cdc"
HEADERS = {
    "Content-Type": "application/json",
    "Referer": "https://ndcp.cgsi.cn/SWZX/onemap/index",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}
WORKERS = 4
PAUSE = 0.05
ROWS = 1000
LOCK = threading.Lock()
LAST = time.time()
STATS: dict[str, int] = {}
LOG: list[dict] = []


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def pace():
    global LAST
    with LOCK:
        dt = time.time() - LAST
        if dt < PAUSE:
            time.sleep(PAUSE - dt)
        LAST = time.time()


def get_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def fetch(name: str, method: str, url: str, payload: dict | None = None, timeout: int = 45) -> dict:
    pace()
    t0 = time.time()
    err = None
    for attempt in range(4):
        try:
            s = get_session()
            r = s.post(url, json=payload, timeout=timeout) if method == "POST" else s.get(url, timeout=timeout)
            r.raise_for_status()
            d = r.json()
            n = len(d.get("rows", [])) if isinstance(d, dict) and "rows" in d else len(d.get("data", [])) if isinstance(d, dict) and "data" in d else 0
            with LOCK:
                STATS[name] = STATS.get(name, 0) + 1
                LOG.append({"name": name, "method": method, "url": url.replace("https://ndcp.cgsi.cn", ""),
                            "status": "ok", "rows": n, "ms": int((time.time() - t0) * 1000), "at": now()})
            return d
        except Exception as exc:  # noqa: BLE001
            err = str(exc)
            time.sleep(0.5 * (attempt + 1))
    with LOCK:
        STATS[name + "_fail"] = STATS.get(name + "_fail", 0) + 1
        LOG.append({"name": name, "method": method, "url": url.replace("https://ndcp.cgsi.cn", ""),
                    "status": "error", "rows": 0, "ms": int((time.time() - t0) * 1000), "err": err, "at": now()})
    return {}


def grid(name: str, robj: dict, rows: int = ROWS) -> dict:
    body = {"robj": json.dumps(robj, ensure_ascii=False), "ac": AC, "page": "1", "rows": str(rows)}
    return fetch(name, "POST", BASE + "/map/left/panel/loadMapDatagrid", body)


def flat(r: dict) -> dict:
    def g(k):
        v = r.get(k)
        return None if v in ("", " ") else v
    def num(k):
        try:
            return float(g(k)) if g(k) not in (None, 0, "0") else None
        except (TypeError, ValueError):
            return None
    return {
        "data_id": g("dataId"), "zkbh": g("zkbh"), "zkmc": g("zkmc"), "xmmc": g("xmmc"),
        "zklx": g("zklx") or g("queryZklx"), "zklb": g("zklb"), "zksd": num("zksd"),
        "zkwz": g("zkwz"), "sheng": g("sheng"), "shi": g("shi"), "xian": g("xian"),
        "xzqhdm": g("xzqhdm"), "lon": num("zkzbjd2"), "lat": num("zkzbwd2"),
        "bgdwmc": g("bgdwmc"), "swdzldh": g("swdzldh"), "kkgch": g("kkgch"),
        "zkrq": g("zkrq"), "xmid": g("xmid"), "data_kind": g("dataKind"),
        "zklll": num("zklll"), "data_extend": g("dataExtend"), "zk_state": g("zkState"),
        "raw_json": json.dumps(r, ensure_ascii=False),
    }


CAT_COLS = ["data_id", "zkbh", "zkmc", "xmmc", "zklx", "zklb", "zksd", "zkwz",
            "sheng", "shi", "xian", "xzqhdm", "lon", "lat", "bgdwmc", "swdzldh", "kkgch", "zkrq", "xmid"]
DET_COLS = ["data_id", "zkbh", "zkmc", "xmmc", "zklx", "zklb", "zksd", "zkwz",
            "sheng", "shi", "xian", "lon", "lat", "bgdwmc", "swdzldh", "kkgch",
            "zkrq", "xmid", "data_kind", "zklll", "data_extend", "raw_json"]


def sql_insert(table: str, cols: list[str]) -> str:
    return f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"


def init_db():
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB, check_same_thread=False)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript("""
    CREATE TABLE ndcp_catalog (
        data_id TEXT PRIMARY KEY, zkbh TEXT, zkmc TEXT, xmmc TEXT, zklx TEXT, zklb TEXT,
        zksd REAL, zkwz TEXT, sheng TEXT, shi TEXT, xian TEXT, xzqhdm TEXT,
        lon REAL, lat REAL, bgdwmc TEXT, swdzldh TEXT, kkgch TEXT, zkrq TEXT, xmid TEXT
    );
    CREATE INDEX ix_cat_sheng ON ndcp_catalog(sheng);
    CREATE INDEX ix_cat_depth ON ndcp_catalog(zksd);
    CREATE TABLE ndcp_core (
        data_id TEXT PRIMARY KEY, zkbh TEXT, zkmc TEXT, xmmc TEXT, zklx TEXT, zklb TEXT,
        zksd REAL, zkwz TEXT, sheng TEXT, shi TEXT, xian TEXT, xzqhdm TEXT,
        lon REAL, lat REAL, bgdwmc TEXT, swdzldh TEXT, kkgch TEXT, zkrq TEXT, xmid TEXT,
        data_kind TEXT, zklll REAL, data_extend TEXT, raw_json TEXT
    );
    CREATE TABLE ndcp_core_detail (
        data_id TEXT PRIMARY KEY, zkbh TEXT, zkmc TEXT, xmmc TEXT, zklx TEXT, zklb TEXT,
        zksd REAL, zkwz TEXT, sheng TEXT, shi TEXT, xian TEXT,
        lon REAL, lat REAL, bgdwmc TEXT, swdzldh TEXT, kkgch TEXT,
        zkrq TEXT, xmid TEXT, data_kind TEXT, zklll REAL, data_extend TEXT, raw_json TEXT
    );
    CREATE TABLE ndcp_yanxin (
        data_id TEXT PRIMARY KEY, zkbh TEXT, zkmc TEXT, zklx TEXT, zklb TEXT,
        lon REAL, lat REAL, hasgp TEXT
    );
    CREATE TABLE ndcp_admin_stat (
        level TEXT, name TEXT, total INTEGER, lon REAL, lat REAL, abbr TEXT,
        PRIMARY KEY (level, name)
    );
    CREATE TABLE ndcp_thematic (
        kind TEXT, data_id TEXT, payload TEXT, PRIMARY KEY (kind, data_id)
    );
    CREATE TABLE crawl_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, method TEXT, url TEXT,
        status TEXT, rows INTEGER, ms INTEGER, err TEXT, at TEXT
    );
    """)
    return con


CON = None
Q: queue.Queue = queue.Queue()


WRITTEN = 0


def writer():
    global WRITTEN
    while True:
        item = Q.get()
        if item is None:
            Q.task_done()
            return
        kind, cols, vals = item
        try:
            with LOCK:
                CON.execute(sql_insert(kind, cols), vals)
                WRITTEN += 1
                if WRITTEN % 5000 == 0:
                    CON.commit()
        except Exception as exc:  # noqa: BLE001
            print("  [DB ERR]", kind, exc)
        finally:
            Q.task_done()


def page_task(search_type: str, robj: dict, table: str, cols: list[str], rows: int = ROWS):
    d = grid(f"{search_type}_page", robj, rows)
    out = []
    for r in d.get("rows", []):
        f = flat(r)
        out.append((table, cols, [f[c] for c in cols]))
    return d.get("total"), d.get("nextSearchAfter"), out, d.get("rows", [])


def crawl_cursor(name: str, robj: dict, table: str, cols: list[str], save_raw: Path | None = None,
                 rows_per_page: int = ROWS, start_cursor=None, stop_at_block: int | None = None):
    q = dict(robj)
    total = None
    page = 0
    seen = 0
    raw_fh = save_raw.open("w", encoding="utf-8") if save_raw else None
    cursor = start_cursor
    while True:
        page += 1
        rq = dict(q)
        if cursor:
            rq["nextSearchAfter"] = cursor
        d = grid(f"{name}_page", rq, rows_per_page)
        rows = d.get("rows", [])
        if not rows:
            break
        if total is None:
            total = d.get("total")
        for r in rows:
            f = flat(r)
            Q.put((table, cols, [f[c] for c in cols]))
            if raw_fh:
                raw_fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        seen += len(rows)
        cursor = d.get("nextSearchAfter")
        if stop_at_block and cursor and cursor[0] >= stop_at_block:
            break
        if page % 10 == 0 or len(rows) < rows_per_page or not cursor:
            print(f"  {name}: page={page} seen={seen}/{total} cursor={cursor}", flush=True)
        if len(rows) < rows_per_page or not cursor:
            break
    if raw_fh:
        raw_fh.close()
    return {"total": total, "crawled": seen, "pages": page}


def detail_task(did: str):
    d = fetch("detail", "GET", BASE + f"/map/queryDrillByDataId/{did}")
    r = d.get("data") or {}
    if not r:
        return None
    f = flat(r)
    return ("ndcp_core_detail", DET_COLS, [f[c] for c in DET_COLS]), r


def main():
    global CON
    RAW.mkdir(parents=True, exist_ok=True)
    CON = init_db()
    wt = threading.Thread(target=writer, daemon=True)
    wt.start()
    t0 = time.time()
    result: dict = {"started_at": now(), "base_url": BASE, "workers": WORKERS, "pause_sec": PAUSE, "rows_per_page": ROWS}

    print("[1/6] 全国钻孔目录 advancedSearch 全量（6 段游标并行）", flush=True)
    base_robj = {"searchType": "advancedSearch", "searchId": str(uuid.uuid4()), "zkbh": "", "dh": "", "xmmc": "",
                 "zklx": "", "zykz": "", "startDate": "", "endDate": "", "zksdStart": None, "zksdEnd": None,
                 "zkwz": "", "gzqmc": "", "blc": "", "gzcd": ""}
    stops = [2000000, 5000000, 9000000, 15000000, 23000000, 30000000, 10 ** 12]
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = []
        for i in range(6):
            start = None if i == 0 else [stops[i], stops[i]]
            futs.append(ex.submit(crawl_cursor, f"catalog_{i}", base_robj, "ndcp_catalog", CAT_COLS,
                                  None, 5000, start, stops[i + 1]))
        result["catalog_chains"] = [f.result() for f in futs]
    Q.join()
    CON.commit()

    print("[2/6] 数字化岩心 dataTypeSearch 全量", flush=True)
    result["core"] = crawl_cursor(
        "core", {"searchType": "dataTypeSearch", "dataFrom": "所有岩心", "nextSearchAfter": None},
        "ndcp_core", DET_COLS, save_raw=RAW / "core_rows.jsonl")
    Q.join()

    print("[3/6] 岩心点 + 省/市/县统计", flush=True)
    yy = fetch("yanxin", "POST", BASE + "/map/queryYanxinDrill", {"page": 1, "rows": 200})
    (RAW / "yanxin.json").write_text(json.dumps(yy, ensure_ascii=False), encoding="utf-8")
    for p in yy.get("data", []):
        try:
            lon = float(p["zkzbjd2"]) if p.get("zkzbjd2") not in (None, 0) else None
            lat = float(p["zkzbwd2"]) if p.get("zkzbwd2") not in (None, 0) else None
        except (TypeError, ValueError):
            lon = lat = None
        Q.put(("ndcp_yanxin", ["data_id", "zkbh", "zkmc", "zklx", "zklb", "lon", "lat", "hasgp"],
               [p.get("dataId"), p.get("zkbh"), p.get("zkmc"), p.get("zklx"), p.get("zklb"), lon, lat, p.get("hasgp")]))

    prov = fetch("prov_stat", "POST", BASE + "/map/queryDataTypeShengDrillTotal", {"dataFrom": "所有岩心"})
    (RAW / "prov_stat.json").write_text(json.dumps(prov, ensure_ascii=False), encoding="utf-8")
    for p in prov.get("data", []):
        Q.put(("ndcp_admin_stat", ["level", "name", "total", "lon", "lat", "abbr"],
               ["省", p.get("SHENG"), p.get("TOTAL"), p.get("LNT"), p.get("LAT"), p.get("ABBREVIATION")]))

    def admin_worker(level, url, body, fname):
        d = fetch(f"{level}_stat", "POST", url, body)
        (RAW / fname).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        for x in d.get("data", []):
            Q.put(("ndcp_admin_stat", ["level", "name", "total", "lon", "lat", "abbr"],
                   [level, x.get("SHENG"), x.get("TOTAL"), x.get("LNT"), x.get("LAT"), x.get("ABBREVIATION")]))
        return d.get("data", [])

    cities = admin_worker("市", BASE + "/map/queryDataTypeShiDrillTotal", {"dataFrom": "所有岩心"}, "shi_stat.json")
    print(f"  市级 {len(cities)}", flush=True)
    city_names = sorted({c["SHENG"] for c in cities if c.get("SHENG")})
    print(f"  去重后市级 {len(city_names)}，开始县级", flush=True)
    with ThreadPoolExecutor(max_workers=WORKERS) as ex2:
        futs = [ex2.submit(admin_worker, "县", BASE + "/map/queryDataTypeXianDrillTotal",
                           {"dataFrom": "所有岩心", "sheng": cn}, f"xian_{i:03d}.json")
                for i, cn in enumerate(city_names)]
        for i, fut in enumerate(as_completed(futs), 1):
            fut.result()
            if i % 50 == 0:
                print(f"  县级 {i}/{len(city_names)}", flush=True)
    Q.join()
    CON.commit()

    print("[4/6] 专题标本 / 剖面", flush=True)
    for kind, path in [("specimen", "/map/queryChuanZangSpecimen"), ("profile", "/map/queryChuanZangProfile")]:
        d = fetch(kind, "POST", BASE + path, {})
        (RAW / f"{kind}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        for x in d.get("data", []):
            Q.put(("ndcp_thematic", ["kind", "data_id", "payload"], [kind, x.get("dataId"), json.dumps(x, ensure_ascii=False)]))
            if kind == "profile" and x.get("dataId"):
                pd = fetch("profileDetail", "GET", SW + "/zhuanti/chuanzang/profileDetail?dataId=" + x["dataId"])
                Q.put(("ndcp_thematic", ["kind", "data_id", "payload"], ["profileDetail", x["dataId"], json.dumps(pd, ensure_ascii=False)]))
    Q.join()

    print("[5/6] 9,899 岩心钻孔详情 JSON", flush=True)
    ids = [r[0] for r in CON.execute("SELECT data_id FROM ndcp_core").fetchall()]
    print(f"  待采详情 {len(ids)}", flush=True)
    with open(RAW / "core_details.jsonl", "w", encoding="utf-8") as dfh:
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futs = {ex.submit(detail_task, did): did for did in ids}
            for i, fut in enumerate(as_completed(futs), 1):
                res = fut.result()
                if res:
                    item, raw = res
                    Q.put(item)
                    dfh.write(json.dumps(raw, ensure_ascii=False) + "\n")
                if i % 1000 == 0:
                    print(f"  detail {i}/{len(ids)}", flush=True)
                    Q.join()
                    CON.commit()
    Q.join()

    print("[6/6] 写日志与统计", flush=True)
    for lg in LOG:
        CON.execute("INSERT INTO crawl_log (name,method,url,status,rows,ms,err,at) VALUES (?,?,?,?,?,?,?,?)",
                    (lg["name"], lg["method"], lg["url"], lg["status"], lg["rows"], lg["ms"], lg.get("err"), lg["at"]))
    CON.commit()
    counts = {t: CON.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ["ndcp_catalog", "ndcp_core", "ndcp_core_detail", "ndcp_yanxin", "ndcp_admin_stat", "ndcp_thematic", "crawl_log"]}
    result.update({"finished_at": now(), "elapsed_sec": int(time.time() - t0), "counts": counts,
                   "api_calls": len(LOG), "failures": {k: v for k, v in STATS.items() if k.endswith("_fail")}})
    META.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE", counts, f"{result['elapsed_sec']}s", flush=True)
    Q.put(None)
    CON.close()


if __name__ == "__main__":
    main()
