# -*- coding: utf-8 -*-
"""汇总全量库，生成可视化聚合 full_charts.json 与离线快照 full_data.js。"""
from __future__ import annotations

import collections
import json
import os
import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
_d = Path(os.getenv("NDCP_DATA_DIR", "data"))
DATA = (_d if _d.is_absolute() else HERE.parent / _d).resolve()
DB = DATA / "ndcp_full.db"


def main():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ["ndcp_catalog", "ndcp_core", "ndcp_core_detail", "ndcp_yanxin", "ndcp_admin_stat", "ndcp_thematic", "crawl_log"]}
    meta = json.loads((DATA / "full_meta.json").read_text(encoding="utf-8")) if (DATA / "full_meta.json").exists() else {}

    # 省级排行（优先统计表，否则按目录聚合）
    prov = [dict(r) for r in con.execute("SELECT name, total, lon, lat FROM ndcp_admin_stat WHERE level='省' ORDER BY total DESC")]
    if not prov:
        prov = [{"name": r[0] or "未知", "total": r[1]} for r in con.execute(
            "SELECT sheng, COUNT(*) FROM ndcp_catalog GROUP BY sheng ORDER BY 2 DESC LIMIT 40")]

    # 深度分布
    edges = [0, 50, 100, 200, 300, 500, 800, 1000, 1500, 2000, 5000, 100000]
    labels = ["0-50", "50-100", "100-200", "200-300", "300-500", "500-800", "800-1000", "1000-1500", "1500-2000", "2000-5000", "5000+"]
    hist = [0] * len(labels)
    for (d,) in con.execute("SELECT zksd FROM ndcp_catalog WHERE zksd IS NOT NULL AND zksd > 0"):
        for i in range(len(edges) - 1):
            if edges[i] <= d < edges[i + 1]:
                hist[i] += 1
                break

    # 类型 / 类别（来自详情表，字段非空）
    zklx = [{"name": r[0] or "未标注", "total": r[1]} for r in con.execute(
        "SELECT zklx, COUNT(*) FROM ndcp_core_detail GROUP BY zklx ORDER BY 2 DESC LIMIT 12")]
    zklb = [{"name": r[0] or "未标注", "total": r[1]} for r in con.execute(
        "SELECT zklb, COUNT(*) FROM ndcp_core_detail GROUP BY zklb ORDER BY 2 DESC LIMIT 8")]

    # 年份
    years = collections.Counter()
    for (s,) in con.execute("SELECT zkrq FROM ndcp_core_detail WHERE zkrq IS NOT NULL"):
        m = re.search(r"(19\d{2}|20\d{2})", str(s))
        if m:
            y = int(m.group(1))
            if 1950 <= y <= 2026:
                years[y] += 1
    year_list = [{"year": y, "total": years[y]} for y in sorted(years)]

    # 0.5° 网格聚合（地图气泡）
    bins = collections.Counter()
    for lon, lat in con.execute("SELECT lon,lat FROM ndcp_catalog WHERE lon BETWEEN 73 AND 135 AND lat BETWEEN 18 AND 54"):
        bins[(round(lon * 2) / 2, round(lat * 2) / 2)] += 1
    grid_bins = [{"lon": k[0], "lat": k[1], "total": v} for k, v in bins.most_common(1500)]

    # 地图点样本
    yanxin = [dict(r) for r in con.execute(
        "SELECT data_id,zkbh,zkmc,zklx,zklb,lon,lat FROM ndcp_yanxin WHERE lon BETWEEN 73 AND 135 AND lat BETWEEN 18 AND 54 LIMIT 4000")]
    core_pts = [dict(r) for r in con.execute(
        "SELECT data_id,zkbh,zkmc,zksd,sheng,lon,lat FROM ndcp_core WHERE lon BETWEEN 73 AND 135 AND lat BETWEEN 18 AND 54 LIMIT 4000")]

    # 表格样本（离线可看）
    cat_sample = [dict(r) for r in con.execute("SELECT * FROM ndcp_catalog LIMIT 300")]
    core_sample = [dict(r) for r in con.execute(
        "SELECT data_id,zkbh,zkmc,xmmc,zklx,zklb,zksd,zkwz,sheng,shi,xian,lon,lat,bgdwmc,kkgch,zkrq FROM ndcp_core LIMIT 300")]

    # 日志汇总
    log_sum = [dict(r) for r in con.execute(
        "SELECT name, status, COUNT(*) AS calls, SUM(rows) AS rows, ROUND(AVG(ms)) AS avg_ms FROM crawl_log GROUP BY name, status ORDER BY calls DESC LIMIT 30")]

    charts = {
        "counts": counts,
        "provinces": prov,
        "depth_labels": labels, "depth_hist": hist,
        "zklx": zklx, "zklb": zklb, "years": year_list,
        "grid_bins": grid_bins, "yanxin": yanxin, "core_pts": core_pts,
        "cat_sample": cat_sample, "core_sample": core_sample,
        "log_summary": log_sum, "meta": meta,
    }
    (DATA / "full_charts.json").write_text(json.dumps(charts, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    endpoints = [
        {"id": "grid", "method": "POST", "path": "/SWZX/onemap/prod-api/map/left/panel/loadMapDatagrid",
         "use": "地图检索：btnSearch / advancedSearch / dataTypeSearch / shapeSearch", "auth": "匿名", "state": "verified"},
        {"id": "detail", "method": "GET", "path": "/SWZX/onemap/prod-api/map/queryDrillByDataId/{dataId}",
         "use": "钻孔详情 JSON（70+ 字段）", "auth": "匿名", "state": "verified"},
        {"id": "prov", "method": "POST", "path": "/SWZX/onemap/prod-api/map/queryDataTypeShengDrillTotal",
         "use": "省级钻孔统计", "auth": "匿名", "state": "verified"},
        {"id": "shi", "method": "POST", "path": "/SWZX/onemap/prod-api/map/queryDataTypeShiDrillTotal",
         "use": "市级钻孔统计", "auth": "匿名", "state": "verified"},
        {"id": "xian", "method": "POST", "path": "/SWZX/onemap/prod-api/map/queryDataTypeXianDrillTotal",
         "use": "县级钻孔统计", "auth": "匿名", "state": "verified"},
        {"id": "yanxin", "method": "POST", "path": "/SWZX/onemap/prod-api/map/queryYanxinDrill",
         "use": "岩心钻孔空间点", "auth": "匿名", "state": "verified"},
        {"id": "specimen", "method": "POST", "path": "/SWZX/onemap/prod-api/map/queryChuanZangSpecimen",
         "use": "青藏高原专题标本", "auth": "匿名", "state": "verified"},
        {"id": "profile", "method": "POST", "path": "/SWZX/onemap/prod-api/map/queryChuanZangProfile",
         "use": "青藏高原专题剖面", "auth": "匿名", "state": "verified"},
        {"id": "profileDetail", "method": "GET", "path": "/SWZX/api/zhuanti/chuanzang/profileDetail?dataId=",
         "use": "专题剖面详情", "auth": "匿名", "state": "verified"},
        {"id": "login", "method": "GET", "path": "/SWZX/api/frontuser/login/isLogined",
         "use": "登录态检查", "auth": "匿名", "state": "verified"},
        {"id": "zkzzt", "method": "GET", "path": "/SWZX/front/zkzzt?dataId=",
         "use": "钻孔综合柱状图页面", "auth": "需登录", "state": "gated"},
        {"id": "ajinfo", "method": "GET", "path": "/SWZX/zyml/info/ajInfo?type=钻孔&zkid=",
         "use": "实物资料目录", "auth": "需登录", "state": "gated"},
        {"id": "spectra", "method": "GET", "path": "/SWZX/content/spectraDbl/spectra.jsp?zkId=",
         "use": "光谱曲线页", "auth": "需登录", "state": "gated"},
    ]
    out = dict(charts)
    out["endpoints"] = endpoints
    js = "window.NDCP_FULL=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (DATA / "full_data.js").write_text(js, encoding="utf-8")
    print("written full_charts.json / full_data.js", len(js), "bytes")
    con.close()


if __name__ == "__main__":
    main()
