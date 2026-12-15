from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import PROJECT_ROOT
from .models import Analysis, AnalysisFile, Borehole, Mineral, MineralStatistic
from .parser import DATA_DIRECTORY, FILE_TYPES, INTERPRETED_DIR
from .schemas import AnalysisFilters


def list_boreholes(session: Session):
    """按本地钻孔 ID 返回钻孔对象。"""
    return session.scalars(select(Borehole).order_by(Borehole.borehole_id)).all()


def get_borehole(session: Session, borehole_id: int) -> Borehole | None:
    """按本地钻孔 ID 查找单条钻孔记录。"""
    return session.get(Borehole, borehole_id)


def _analysis_query():
    return select(
        *Analysis.__table__.c, Borehole.borehole_code, Borehole.borehole_name, Borehole.source_scope,
    ).join(Borehole)


def filter_analyses(query, filters: AnalysisFilters):
    """复用既有解译过滤规则，包括深度重叠及同条矿物统计匹配。"""
    for column, value in (
        (Analysis.borehole_id, filters.borehole_id),
        (Borehole.borehole_code, filters.borehole_code),
        (Analysis.box_code, filters.box_code),
    ):
        if value is not None:
            query = query.where(column == value)
    # 开区间重叠，只有端点相接的区间不匹配。
    if filters.depth_from is not None:
        query = query.where(Analysis.depth_to > filters.depth_from)
    if filters.depth_to is not None:
        query = query.where(Analysis.depth_from < filters.depth_to)
    if any(value is not None for value in (filters.mineral_id, filters.mineral_name, filters.min_area_pct)):
        statistics = select(MineralStatistic.statistics_id).join(Mineral).where(
            MineralStatistic.analysis_id == Analysis.analysis_id,
            MineralStatistic.pixel_count > 0,
        )
        if filters.mineral_id is not None:
            statistics = statistics.where(MineralStatistic.mineral_id == filters.mineral_id)
        if filters.mineral_name is not None:
            statistics = statistics.where(Mineral.mineral_name == filters.mineral_name)
        if filters.min_area_pct is not None:
            statistics = statistics.where(MineralStatistic.area_pct >= filters.min_area_pct)
        # EXISTS 避免多种矿物同时匹配时重复返回解译记录。
        query = query.where(statistics.exists())
    return query


def list_analyses(session: Session, filters: AnalysisFilters):
    """返回包含来源身份且符合筛选条件的解译记录。"""
    query = filter_analyses(_analysis_query(), filters)
    query = query.order_by(Analysis.analysis_id).offset(filters.offset).limit(filters.limit)
    return session.execute(query).mappings().all()


def get_analysis(session: Session, analysis_id: int):
    """按解译 ID 查询解译记录和钻孔来源，找不到时返回 None。"""
    query = _analysis_query().where(Analysis.analysis_id == analysis_id)
    return session.execute(query).mappings().one_or_none()


def list_statistics(session: Session, analysis_id: int):
    """返回指定解译记录的矿物统计及矿物名称，包含零像元类别。"""
    query = (
        select(*MineralStatistic.__table__.c, Mineral.mineral_name, Mineral.english_name)
        .join(Mineral)
        .where(MineralStatistic.analysis_id == analysis_id)
        .order_by(MineralStatistic.class_code)
    )
    return session.execute(query).mappings().all()


def list_files(session: Session, analysis_id: int):
    """返回指定解译记录的原始文件索引。"""
    query = select(AnalysisFile).filter_by(analysis_id=analysis_id).order_by(AnalysisFile.file_type)
    return session.scalars(query).all()


def get_file(session: Session, file_id: int) -> AnalysisFile | None:
    """按文件 ID 取得原始文件索引。"""
    return session.get(AnalysisFile, file_id)


def resolve_file_path(session: Session, file: AnalysisFile) -> Path | None:
    """只允许读取源记录的解译后目录内已索引的四类文件。"""
    analysis = session.get(Analysis, file.analysis_id)
    if analysis is None:
        return None
    source = Path(analysis.source_path)
    name = Path(file.file_name)
    if (
        len(source.parts) != 2 or source.parts[0] != DATA_DIRECTORY
        or len(name.parts) != 1 or name.anchor
    ):
        return None
    relative_path = source / INTERPRETED_DIR / name
    if relative_path.as_posix() != file.file_path or FILE_TYPES.get(name.suffix.lower()) != file.file_type:
        return None
    root = PROJECT_ROOT.resolve()
    path = root / relative_path
    try:
        if path.resolve() == path and path.is_relative_to(root / DATA_DIRECTORY) and path.is_file():
            return path
    except (OSError, RuntimeError):
        return None
    return None


def list_minerals(session: Session):
    """按标准矿物 ID 返回矿物字典。"""
    return session.scalars(select(Mineral).order_by(Mineral.mineral_id)).all()

