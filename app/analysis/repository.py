from collections import defaultdict

from sqlalchemy import func, select

from app.data_management.models import Analysis, Mineral, MineralStatistic
from app.data_management.repository import _analysis_query, filter_analyses


def records(session, filters, *, ids=None, exclude_id=None, version=None):
    """复用解译筛选并批量取统计，无列表分页。"""
    query = filter_analyses(_analysis_query(), filters)
    if ids is not None:
        query = query.where(Analysis.analysis_id.in_(ids))
    if exclude_id is not None:
        query = query.where(Analysis.analysis_id != exclude_id)
    if version is not None:
        query = query.where(Analysis.analysis_version == version)
    rows = [dict(row) for row in session.execute(
        query.order_by(Analysis.depth_from, Analysis.depth_to, Analysis.analysis_id)
    ).mappings()]
    stats = defaultdict(dict)
    # 标准矿物可能由同一记录中的多个原始类别组成。
    values = session.execute(
        select(MineralStatistic.analysis_id, Mineral.mineral_id, Mineral.mineral_name,
               func.sum(MineralStatistic.area_pct), func.sum(MineralStatistic.pixel_count))
        .join(Mineral)
        .where(MineralStatistic.analysis_id.in_([row["analysis_id"] for row in rows]))
        .group_by(MineralStatistic.analysis_id, Mineral.mineral_id, Mineral.mineral_name)
    )
    for analysis_id, mineral_id, name, pct, pixels in values:
        stats[analysis_id][mineral_id] = {"mineral_id": mineral_id, "name": name, "area_pct": float(pct),
                                          "pixel_count": int(pixels)}
    for row in rows:
        row["composition"] = stats[row["analysis_id"]]
        row["unclassified_pct"] = row["unclassified_pixels"] * 100 / row["core_pixels"] if row["core_pixels"] else None
    return rows

