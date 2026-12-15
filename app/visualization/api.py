from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import Field

from app.data_management.api import Database
from app.data_management.repository import get_borehole
from app.data_management.schemas import AnalysisFilters

from . import repository, raster

router = APIRouter(prefix="/api/visualization", tags=["钻孔可视化"])


class OverviewFilters(AnalysisFilters):
    keyword: str | None = None
    source_scope: str | None = None
    sort: Literal["borehole_name", "borehole_code", "source_scope", "analysis_count", "first_depth", "match_count"] = "borehole_name"
    order: Literal["asc", "desc"] = "asc"


class BoreholeAnalysisFilters(AnalysisFilters):
    # 定位参数与其他筛选条件由同一个查询模型绑定。
    locate_id: int | None = Field(default=None, gt=0)


def validate_filters(filters):
    if filters.depth_from is not None and filters.depth_to is not None and filters.depth_from >= filters.depth_to:
        raise HTTPException(422, "查询起始深度须小于终止深度")
    if filters.min_area_pct is not None and filters.mineral_id is None:
        raise HTTPException(422, "设置最低面积占比前请选择目标矿物")


@router.get("/summary")
def summary(session: Database):
    return repository.overview_summary(session)


@router.get("/boreholes")
def boreholes(filters: Annotated[OverviewFilters, Query()], session: Database):
    validate_filters(filters)
    return repository.overview(session, filters)


@router.get("/boreholes/{borehole_id}/analyses")
def analyses(
    borehole_id: int, filters: Annotated[BoreholeAnalysisFilters, Query()], session: Database,
):
    validate_filters(filters)
    if get_borehole(session, borehole_id) is None:
        raise HTTPException(404, "钻孔不存在")
    return repository.borehole_analyses(session, borehole_id, filters, filters.locate_id)


def file_result(function, *args):
    try:
        return function(*args)
    except FileNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except (ValueError, KeyError, OSError) as error:
        raise HTTPException(422, f"无法读取解译栅格：{error}") from error


@router.get("/analyses/{analysis_id}/raster")
def raster_metadata(analysis_id: int, session: Database):
    metadata, _ = file_result(raster.raster_metadata, session, analysis_id)
    return metadata


@router.get("/analyses/{analysis_id}/matrix", response_class=Response, responses={
    200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}
})
def classification_matrix(analysis_id: int, session: Database):
    _, matrix, classes, _, _ = file_result(raster.load_raster, session, analysis_id)
    _, dtype = raster.wire_dtype(classes)
    return Response(matrix.astype(dtype, copy=False).tobytes(order="C"), media_type="application/octet-stream")


@router.get("/analyses/{analysis_id}/profile")
def profile(analysis_id: int, session: Database):
    metadata, matrix = file_result(raster.raster_metadata, session, analysis_id)
    return file_result(raster.row_profile, matrix, metadata["classes"])

