"""系统D 数据查询：SQLAlchemy Core，只读 PostgreSQL（schema `ndcp`）。"""
from __future__ import annotations

import collections
import re
import time
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from .models import admin_stat, catalog, core, core_detail, crawl_log, thematic, yanxin
from .samples import RAW_SAMPLES

CORE_COLUMNS = [
    core.c.data_id, core.c.zkbh, core.c.zkmc, core.c.xmmc, core.c.zklx, core.c.zklb, core.c.zksd,
    core.c.zkwz, core.c.sheng, core.c.shi, core.c.xian, core.c.lon, core.c.lat, core.c.bgdwmc,
    core.c.kkgch, core.c.zkrq,
]
COUNT_TABLES = [
    ("catalog", catalog.c.data_id), ("core", core.c.data_id), ("core_detail", core_detail.c.data_id),
    ("yanxin", yanxin.c.data_id), ("admin_stat", admin_stat.c.name),
    ("thematic", thematic.c.data_id), ("crawl_log", crawl_log.c.id),
]
DEPTH_LABELS = [
    "0-50", "50-100", "100-200", "200-300", "300-500", "500-800",
    "800-1000", "1000-1500", "1500-2000", "2000-5000", "5000+",
]
# 深度分箱上界（与 DEPTH_LABELS 一一对应，最后一箱为 5000+）
DEPTH_EDGES = [50, 100, 200, 300, 500, 800, 1000, 1500, 2000, 5000, 100000]
BASE_URL = "https://ndcp.cgsi.cn/SWZX/onemap/prod-api"
CRAWL_SCOPE = "全部匿名公开 JSON：全国钻孔目录、数字化岩心及详情、岩心点、省/市/县统计、专题"

# 聚合结果与计数缓存（秒）；重新入库后最多延迟这么久生效
CHARTS_TTL = 300
_charts_cache: dict = {"at": 0.0, "data": None}
_counts_cache: dict = {"at": 0.0, "data": None}


def _jsonable(value):
    """Decimal → float，便于前端直接绘图。"""
    if isinstance(value, Decimal):
        return float(value)
    return value


def _rows(result) -> list[dict]:
    return [{k: _jsonable(v) for k, v in row.items()} for row in result.mappings().all()]


def _counts(session: Session) -> dict:
    # 7 张表计数合成一条 SQL（远程库每次往返约 0.2s）；count 主键列可走索引，count(*) 会全扫
    now = time.monotonic()
    if _counts_cache["data"] is not None and now - _counts_cache["at"] < CHARTS_TTL:
        return _counts_cache["data"]
    cols = [
        select(func.count(col)).scalar_subquery().label(f"ndcp_{name}")
        for name, col in COUNT_TABLES
    ]
    row = session.execute(select(*cols)).mappings().one()
    data = {k: int(v or 0) for k, v in row.items()}
    _counts_cache["at"], _counts_cache["data"] = now, data
    return data


def summary(session: Session) -> dict:
    counts = _counts(session)
    last_at, calls = session.execute(
        select(func.max(crawl_log.c.at), func.count()).select_from(crawl_log)
    ).one()
    crawl = {
        "finished_at": last_at,
        "calls": int(calls or 0),
        "base_url": BASE_URL,
        "auth": "anonymous",
        "scope": CRAWL_SCOPE,
    }
    return {"backend": "postgres", "counts": counts, "crawl": crawl}


def charts(session: Session) -> dict:
    """总览页聚合数据：全部由 PostgreSQL 实时聚合，带内存缓存。"""
    now = time.monotonic()
    if _charts_cache["data"] is not None and now - _charts_cache["at"] < CHARTS_TTL:
        return _charts_cache["data"]
    data = _build_charts(session)
    _charts_cache["at"] = now
    _charts_cache["data"] = data
    return data


def _build_charts(session: Session) -> dict:
    counts = _counts(session)

    # 省级排行（优先统计表，空表时按目录聚合兜底）
    provinces = _rows(session.execute(
        select(admin_stat.c.name, admin_stat.c.total, admin_stat.c.lon, admin_stat.c.lat)
        .where(admin_stat.c.level == "省")
        .order_by(admin_stat.c.total.desc())
    ))
    if not provinces:
        provinces = _rows(session.execute(
            select(catalog.c.sheng.label("name"), func.count().label("total"))
            .where(catalog.c.sheng.is_not(None))
            .group_by(catalog.c.sheng).order_by(func.count().desc()).limit(40)
        ))

    # 深度分布（单条 SQL 按 CASE 分箱）
    bin_expr = case(
        *[(catalog.c.zksd < edge, i) for i, edge in enumerate(DEPTH_EDGES)],
        else_=len(DEPTH_LABELS) - 1,
    )
    hist = [0] * len(DEPTH_LABELS)
    for b, n in session.execute(
        select(bin_expr.label("b"), func.count()).where(catalog.c.zksd > 0).group_by(bin_expr)
    ):
        hist[int(b)] = int(n)

    # 类型 / 类别（来自详情表）
    zklx = [
        {"name": name or "未标注", "total": int(n)}
        for name, n in session.execute(
            select(core_detail.c.zklx, func.count()).group_by(core_detail.c.zklx)
            .order_by(func.count().desc()).limit(12)
        )
    ]
    zklb = [
        {"name": name or "未标注", "total": int(n)}
        for name, n in session.execute(
            select(core_detail.c.zklb, func.count()).group_by(core_detail.c.zklb)
            .order_by(func.count().desc()).limit(8)
        )
    ]

    # 开孔年份（从 zkrq 文本中提取 4 位年份）
    years = collections.Counter()
    for (s,) in session.execute(select(core_detail.c.zkrq).where(core_detail.c.zkrq.is_not(None))):
        m = re.search(r"(19\d{2}|20\d{2})", str(s))
        if m:
            y = int(m.group(1))
            if 1950 <= y <= 2026:
                years[y] += 1
    year_list = [{"year": y, "total": years[y]} for y in sorted(years)]

    # 0.5° 网格聚合（地图气泡，取前 1500 个）；用双精度 floor(x*2+0.5)/2 代替 numeric round，快 5 倍
    lon_bin = (func.floor(catalog.c.lon * 2 + 0.5) / 2).label("lon")
    lat_bin = (func.floor(catalog.c.lat * 2 + 0.5) / 2).label("lat")
    grid_bins = [
        {"lon": float(lon), "lat": float(lat), "total": int(n)}
        for lon, lat, n in session.execute(
            select(lon_bin, lat_bin, func.count())
            .where(catalog.c.lon.between(73, 135), catalog.c.lat.between(18, 54))
            .group_by(lon_bin, lat_bin)
            .order_by(func.count().desc()).limit(1500)
        )
    ]

    # 地图采样点
    yanxin_pts = _rows(session.execute(
        select(yanxin.c.data_id, yanxin.c.zkbh, yanxin.c.zkmc, yanxin.c.zklx,
               yanxin.c.zklb, yanxin.c.lon, yanxin.c.lat)
        .where(yanxin.c.lon.between(73, 135), yanxin.c.lat.between(18, 54)).limit(4000)
    ))
    core_pts = _rows(session.execute(
        select(core.c.data_id, core.c.zkbh, core.c.zkmc, core.c.zksd, core.c.sheng,
               core.c.lon, core.c.lat)
        .where(core.c.lon.between(73, 135), core.c.lat.between(18, 54)).limit(4000)
    ))

    # 采集调用汇总
    calls = func.count().label("calls")
    rows_sum = func.sum(crawl_log.c.rows).label("rows")
    avg_ms = func.round(func.avg(crawl_log.c.ms)).label("avg_ms")
    log_summary = _rows(session.execute(
        select(crawl_log.c.name, crawl_log.c.status, calls, rows_sum, avg_ms)
        .group_by(crawl_log.c.name, crawl_log.c.status)
        .order_by(calls.desc()).limit(30)
    ))

    return {
        "counts": counts,
        "provinces": provinces,
        "depth_labels": DEPTH_LABELS,
        "depth_hist": hist,
        "zklx": zklx, "zklb": zklb, "years": year_list,
        "grid_bins": grid_bins, "yanxin": yanxin_pts, "core_pts": core_pts,
        "log_summary": log_summary,
    }


def list_catalog(session: Session, q: str, sheng: str, zklx: str, limit: int, offset: int):
    conds = []
    if q:
        conds.append(catalog.c.search_text.ilike(f"%{q}%"))
    if sheng:
        conds.append(catalog.c.sheng == sheng)
    if zklx:
        conds.append(catalog.c.zklx == zklx)
    total = session.scalar(select(func.count()).select_from(catalog).where(*conds))
    stmt = select(catalog).where(*conds).order_by(catalog.c.data_id).limit(limit).offset(offset)
    items = _rows(session.execute(stmt))
    for it in items:
        it.pop("search_text", None)
    return total, items


def get_record(session: Session, data_id: str) -> dict | None:
    row = session.execute(select(core_detail).where(core_detail.c.data_id == data_id)).mappings().first()
    if row:
        d = {k: _jsonable(v) for k, v in row.items()}
        d["raw"] = d.get("raw") or {}
        return d
    row = session.execute(select(core).where(core.c.data_id == data_id)).mappings().first()
    if row:
        d = {k: _jsonable(v) for k, v in row.items()}
        # 不能写成 d["raw"] = d（自引用会在 JSON 序列化时无限递归），用字段快照
        d["raw"] = dict(d)
        return d
    row = session.execute(select(catalog).where(catalog.c.data_id == data_id)).mappings().first()
    if row:
        d = {k: _jsonable(v) for k, v in row.items()}
        d.pop("search_text", None)
        d["raw"] = dict(d)
        return d
    return None


def list_core(session: Session, q: str, sheng: str, limit: int, offset: int):
    conds = []
    if q:
        conds.append(
            core.c.zkbh.ilike(f"%{q}%") | core.c.xmmc.ilike(f"%{q}%") | core.c.zkmc.ilike(f"%{q}%")
        )
    if sheng:
        conds.append(core.c.sheng == sheng)
    total = session.scalar(select(func.count()).select_from(core).where(*conds))
    stmt = select(*CORE_COLUMNS).where(*conds).order_by(core.c.data_id).limit(limit).offset(offset)
    return total, _rows(session.execute(stmt))


def list_admin(session: Session, level: str, q: str, limit: int):
    conds = [admin_stat.c.level == level]
    if q:
        conds.append(admin_stat.c.name.ilike(f"%{q}%"))
    stmt = select(admin_stat).where(*conds).order_by(admin_stat.c.total.desc()).limit(limit)
    return _rows(session.execute(stmt))


def list_logs(session: Session, limit: int):
    cols = [crawl_log.c.name, crawl_log.c.method, crawl_log.c.url, crawl_log.c.status,
            crawl_log.c.rows, crawl_log.c.ms, crawl_log.c.err, crawl_log.c.at]
    stmt = select(*cols).order_by(crawl_log.c.id.desc()).limit(limit)
    return _rows(session.execute(stmt))


def raw_sample(name: str):
    """平台原始响应样例（内嵌精简版，不再依赖 data/ 文件）。"""
    return RAW_SAMPLES.get(name)
