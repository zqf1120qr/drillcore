from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from . import repository
from .database import SessionLocal
from .schemas import (
    AnalysisFilters, AnalysisRecord, BoreholeRecord, FileRecord, MineralRecord, StatisticRecord,
)

router = APIRouter(prefix="/api")


def get_session():
    """为每个请求提供独立的只读查询会话。"""
    with SessionLocal() as session:
        yield session


Database = Annotated[Session, Depends(get_session)]


@router.get("/boreholes", response_model=list[BoreholeRecord])
def boreholes(session: Database):
    return repository.list_boreholes(session)


@router.get("/boreholes/{borehole_id}", response_model=BoreholeRecord)
def borehole(borehole_id: int, session: Database):
    record = repository.get_borehole(session, borehole_id)
    if record is None:
        raise HTTPException(404, "钻孔不存在")
    return record


@router.get("/analyses", response_model=list[AnalysisRecord])
def analyses(filters: Annotated[AnalysisFilters, Query()], session: Database):
    if filters.depth_from is not None and filters.depth_to is not None and filters.depth_from >= filters.depth_to:
        raise HTTPException(422, "查询起始深度须小于终止深度")
    return repository.list_analyses(session, filters)


@router.get("/analyses/{analysis_id}", response_model=AnalysisRecord)
def analysis(analysis_id: int, session: Database):
    record = repository.get_analysis(session, analysis_id)
    if record is None:
        raise HTTPException(404, "解译记录不存在")
    return record


@router.get("/analyses/{analysis_id}/minerals", response_model=list[StatisticRecord])
def statistics(analysis_id: int, session: Database):
    analysis(analysis_id, session)
    return repository.list_statistics(session, analysis_id)


@router.get("/analyses/{analysis_id}/files", response_model=list[FileRecord])
def analysis_files(analysis_id: int, session: Database):
    analysis(analysis_id, session)
    return repository.list_files(session, analysis_id)


@router.get("/files/{file_id}", response_class=FileResponse)
def download_file(file_id: int, session: Database):
    file = repository.get_file(session, file_id)
    path = repository.resolve_file_path(session, file) if file is not None else None
    if path is None:
        raise HTTPException(404, "原始解译文件不存在或不可访问")
    return FileResponse(path, filename=file.file_name)


@router.get("/minerals", response_model=list[MineralRecord])
def minerals(session: Database):
    return repository.list_minerals(session)

