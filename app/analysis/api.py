from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, FiniteFloat

from app.data_management.api import Database
from app.data_management.repository import get_borehole
from app.data_management.schemas import AnalysisFilters
from app.visualization.api import file_result
from app.visualization.raster import raster_metadata

from . import composition, longitudinal, repository, roi

router = APIRouter(prefix="/api/analysis", tags=["数据分析"])
RecordID = Annotated[int, Field(gt=0)]


class Region(BaseModel):
    shape: Literal["rectangle", "polygon"]
    points: list[tuple[FiniteFloat, FiniteFloat]] = Field(min_length=2, max_length=256)


class DepthRange(BaseModel):
    depth_from: Decimal | None = None
    depth_to: Decimal | None = None

    def check_range(self):
        if self.depth_from is not None and self.depth_to is not None and self.depth_from >= self.depth_to:
            raise HTTPException(422, "起始深度须小于终止深度")


class Longitudinal(DepthRange):
    version: str | None = None
    threshold: float = Field(default=.2, ge=0, le=1)
    excluded_ids: list[RecordID] = Field(default_factory=list)


class Compare(BaseModel):
    analysis_ids: list[RecordID] = Field(min_length=2, max_length=8)


class Similar(DepthRange):
    reference_id: RecordID
    scope: Literal["all", "same", "borehole"] = "all"
    borehole_id: RecordID | None = None
    limit: int = Field(default=10, ge=1, le=100)


@router.post("/analyses/{analysis_id}/roi")
def region(analysis_id: int, body: Region, session: Database):
    if (body.shape == "rectangle" and len(body.points) != 2) or (body.shape == "polygon" and len(body.points) < 3):
        raise HTTPException(422, "矩形需要两个对角顶点，多边形至少需要三个顶点")
    metadata, matrix = file_result(raster_metadata, session, analysis_id)
    try:
        return roi.region_statistics(matrix, metadata["classes"], body.shape, body.points)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/boreholes/{borehole_id}/longitudinal")
def borehole_longitudinal(borehole_id: int, body: Longitudinal, session: Database):
    body.check_range()
    if get_borehole(session, borehole_id) is None:
        raise HTTPException(404, "钻孔不存在")
    all_records = repository.records(session, AnalysisFilters(
        borehole_id=borehole_id, depth_from=body.depth_from, depth_to=body.depth_to,
    ))
    excluded = set(body.excluded_ids)
    records = [row for row in all_records if row["analysis_id"] not in excluded
               and (body.version is None or body.version == row["analysis_version"])]
    return {**longitudinal.layout(records, body.depth_from, body.depth_to, body.threshold),
            "record_count": len(records), "versions": sorted({row["analysis_version"] for row in all_records})}


@router.post("/compare")
def compare(body: Compare, session: Database):
    if len(set(body.analysis_ids)) != len(body.analysis_ids):
        raise HTTPException(422, "请选择不同的解译记录")
    records = {row["analysis_id"]: row for row in repository.records(session, AnalysisFilters(), ids=body.analysis_ids)}
    if len(records) != len(body.analysis_ids):
        raise HTTPException(404, "有解译记录不存在")
    return composition.compare([records[key] for key in body.analysis_ids])


@router.post("/similar")
def similar(body: Similar, session: Database):
    body.check_range()
    references = repository.records(session, AnalysisFilters(), ids=[body.reference_id])
    if not references:
        raise HTTPException(404, "参考岩心不存在")
    reference = references[0]
    hole_id = None
    if body.scope == "same":
        hole_id = reference["borehole_id"]
    elif body.scope == "borehole":
        hole_id = body.borehole_id
        if hole_id is None:
            raise HTTPException(422, "请选择候选钻孔")
        if get_borehole(session, hole_id) is None:
            raise HTTPException(404, "候选钻孔不存在")
    candidates = repository.records(session, AnalysisFilters(
        borehole_id=hole_id, depth_from=body.depth_from, depth_to=body.depth_to,
    ), exclude_id=body.reference_id)
    return composition.similar(reference, candidates, body.limit)

