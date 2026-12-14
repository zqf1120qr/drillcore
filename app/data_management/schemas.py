from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class AnalysisFilters(BaseModel):
    """解译检索条件，深度单位 m，面积比例范围 0～100。"""

    model_config = ConfigDict(allow_inf_nan=False)
    borehole_id: int | None = Field(default=None, gt=0)
    borehole_code: str | None = None
    box_code: str | None = None
    depth_from: Decimal | None = None
    depth_to: Decimal | None = None
    mineral_id: int | None = Field(default=None, gt=0)
    mineral_name: str | None = None
    min_area_pct: Decimal | None = Field(default=None, ge=0, le=100)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=200)


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class BoreholeRecord(Record):
    borehole_id: int
    borehole_code: str
    borehole_name: str
    source_scope: str
    external_borehole_id: str | None
    verification_status: str


class AnalysisRecord(Record):
    analysis_id: int
    borehole_id: int
    borehole_code: str
    borehole_name: str
    source_scope: str
    box_code: str
    depth_from: float
    depth_to: float
    depth_reference: str | None
    image_width: int
    image_height: int
    core_pixels: int
    unclassified_pixels: int
    analysis_version: str
    source_path: str
    created_at: datetime


class StatisticRecord(Record):
    statistics_id: int
    analysis_id: int
    mineral_id: int
    mineral_name: str
    english_name: str
    class_code: int
    pixel_count: int
    area_pct: float


class FileRecord(Record):
    file_id: int
    analysis_id: int
    file_type: str
    file_name: str
    file_path: str
    file_size: int
    file_hash: str


class MineralRecord(Record):
    mineral_id: int
    mineral_name: str
    english_name: str
    synonyms: str | None
    mineral_category: str | None
    description: str | None
    knowledge_source: str | None

