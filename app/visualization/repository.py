from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.data_management.models import Analysis, Borehole, Mineral, MineralStatistic
from app.data_management.repository import filter_analyses


def coverage_query():
    """PostgreSQL 数值多区间合并重叠、相邻区间以及不同版本的重复区间。"""
    return (
        select(
            Analysis.borehole_id, func.count().label("analysis_count"),
            func.min(Analysis.depth_from).label("first_depth"),
            func.range_agg(func.numrange(Analysis.depth_from, Analysis.depth_to, "[)")).label("coverage"),
        )
        .group_by(Analysis.borehole_id)
        .cte("coverage")
    )


def overview_summary(session: Session):
    coverage = coverage_query()
    span = func.unnest(coverage.c.coverage).column_valued("span", joins_implicitly=True)
    return {
        "borehole_count": session.scalar(select(func.count()).select_from(Borehole)),
        "analysis_count": session.scalar(select(func.count()).select_from(Analysis)),
        "mineral_count": session.scalar(select(func.count()).select_from(Mineral)),
        "scanned_length": float(session.scalar(
            select(func.coalesce(func.sum(func.upper(span) - func.lower(span)), 0)).select_from(coverage)
        )),
        "source_scopes": list(session.scalars(select(Borehole.source_scope).distinct().order_by(Borehole.source_scope))),
    }


def overview(session: Session, filters):
    # 先计算符合条件的解译记录，再以钻孔分组计数和分页。
    matched = filter_analyses(
        select(Analysis.borehole_id)
        .join(Borehole, Analysis.borehole_id == Borehole.borehole_id),
        filters,
    )
    if filters.keyword and (keyword := filters.keyword.strip()):
        matched = matched.where(or_(
            Borehole.borehole_name.icontains(keyword, autoescape=True),
            Borehole.borehole_code.icontains(keyword, autoescape=True),
        ))
    if filters.source_scope is not None:
        matched = matched.where(Borehole.source_scope == filters.source_scope)
    counts = matched.add_columns(func.count().label("match_count")).group_by(Analysis.borehole_id).cte("matched")
    total, records = session.execute(
        select(func.count(), func.coalesce(func.sum(counts.c.match_count), 0)).select_from(counts)
    ).one()
    coverage = coverage_query()
    field = {
        "borehole_name": Borehole.borehole_name, "borehole_code": Borehole.borehole_code,
        "source_scope": Borehole.source_scope, "analysis_count": coverage.c.analysis_count,
        "first_depth": coverage.c.first_depth, "match_count": counts.c.match_count,
    }[filters.sort]
    query = (
        select(
            Borehole.borehole_id, Borehole.borehole_name, Borehole.borehole_code, Borehole.source_scope,
            coverage.c.analysis_count, coverage.c.coverage, counts.c.match_count,
        ).join(counts, counts.c.borehole_id == Borehole.borehole_id)
        .join(coverage, coverage.c.borehole_id == Borehole.borehole_id)
        .order_by(field.desc() if filters.order == "desc" else field.asc(), Borehole.borehole_id)
        .offset(filters.offset).limit(filters.limit)
    )
    items = []
    for row in session.execute(query).mappings():
        item = dict(row)
        item["intervals"] = [[float(span.lower), float(span.upper)] for span in item.pop("coverage")]
        items.append(item)
    return {"borehole_count": total, "analysis_count": records, "items": items}


def borehole_analyses(session: Session, borehole_id: int, filters, locate_id):
    # 只有明确指定目标矿物时，子表才返回该矿物的名称及占比。
    # 按解译所属钻孔关联，确保孔号筛选只检查当前钻孔。
    query = select(
        Analysis.analysis_id, Analysis.box_code, Analysis.depth_from, Analysis.depth_to,
        Analysis.analysis_version,
    ).join(Borehole, Analysis.borehole_id == Borehole.borehole_id).where(Analysis.borehole_id == borehole_id)
    matched = filter_analyses(query, filters)
    total = session.scalar(select(func.count()).select_from(matched.subquery()))
    order = (Analysis.depth_from, Analysis.depth_to, Analysis.analysis_id)
    offset = filters.offset
    if locate_id is not None:
        ranked = matched.add_columns(func.row_number().over(order_by=order).label("position")).subquery()
        position = session.scalar(select(ranked.c.position).where(ranked.c.analysis_id == locate_id))
        if position is not None:
            offset = ((position - 1) // filters.limit) * filters.limit
    if filters.mineral_id is not None:
        matched = matched.add_columns(Mineral.mineral_name, MineralStatistic.area_pct).join(
            MineralStatistic, MineralStatistic.analysis_id == Analysis.analysis_id,
        ).join(Mineral, MineralStatistic.mineral_id == Mineral.mineral_id).where(
            MineralStatistic.mineral_id == filters.mineral_id,
        )
    rows = session.execute(
        matched.order_by(*order).offset(offset).limit(filters.limit)
    ).mappings()
    items = []
    for row in rows:
        item = dict(row)
        for key in ("depth_from", "depth_to", "area_pct"):
            if key in item:
                item[key] = float(item[key])
        items.append(item)
    count = session.scalar(select(func.count()).select_from(Analysis).where(Analysis.borehole_id == borehole_id))
    return {"match_count": total, "analysis_count": count, "offset": offset, "items": items}

