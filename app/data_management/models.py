from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Numeric,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Borehole(Base):
    """用来源范围与原始孔号标识本地钻孔。"""

    __tablename__ = "borehole_index"
    __table_args__ = (UniqueConstraint("source_scope", "borehole_code"),)

    borehole_id: Mapped[int] = mapped_column(primary_key=True)
    borehole_code: Mapped[str] = mapped_column(Text, index=True)
    borehole_name: Mapped[str] = mapped_column(Text)
    source_scope: Mapped[str] = mapped_column(Text)
    external_borehole_id: Mapped[str | None] = mapped_column(Text)  # 甲方系统标识
    verification_status: Mapped[str] = mapped_column(Text, server_default="unverified")


class Analysis(Base):
    """记录深度区间、分类栅格尺寸以及文件来源。"""

    __tablename__ = "hyperspectral_analysis"
    __table_args__ = (
        UniqueConstraint("borehole_id", "box_code", "depth_from", "depth_to", "analysis_version"),
        CheckConstraint("depth_from < depth_to", name="ck_analysis_depth"),
        Index("ix_analysis_depth", "depth_from", "depth_to"),
    )

    analysis_id: Mapped[int] = mapped_column(primary_key=True)
    borehole_id: Mapped[int] = mapped_column(ForeignKey("borehole_index.borehole_id"))
    box_code: Mapped[str] = mapped_column(Text)  # 保留组合箱号和前导零
    depth_from: Mapped[Decimal] = mapped_column(Numeric)
    depth_to: Mapped[Decimal] = mapped_column(Numeric)
    depth_reference: Mapped[str | None] = mapped_column(Text)
    image_width: Mapped[int]
    image_height: Mapped[int]
    core_pixels: Mapped[int] = mapped_column(BigInteger)  # 含未定类，不含岩心范围外
    unclassified_pixels: Mapped[int] = mapped_column(BigInteger)
    analysis_version: Mapped[str] = mapped_column(Text)
    source_path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Mineral(Base):
    """独立于解译分类编码的矿物字典。"""

    __tablename__ = "mineral_dictionary"

    mineral_id: Mapped[int] = mapped_column(primary_key=True)
    mineral_name: Mapped[str] = mapped_column(Text, unique=True)
    english_name: Mapped[str] = mapped_column(Text)
    synonyms: Mapped[str | None] = mapped_column(Text)
    mineral_category: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    knowledge_source: Mapped[str | None] = mapped_column(Text)


class MineralStatistic(Base):
    """按原始类别保存扫描表面像元数与面积比例。"""

    __tablename__ = "mineral_statistics"
    __table_args__ = (
        UniqueConstraint("analysis_id", "class_code"),
        CheckConstraint("pixel_count >= 0", name="ck_stat_pixel_count"),
        CheckConstraint("area_pct BETWEEN 0 AND 100", name="ck_stat_area_pct"),
    )

    statistics_id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("hyperspectral_analysis.analysis_id"))
    mineral_id: Mapped[int] = mapped_column(ForeignKey("mineral_dictionary.mineral_id"), index=True)
    class_code: Mapped[int] = mapped_column(BigInteger)
    pixel_count: Mapped[int] = mapped_column(BigInteger)
    area_pct: Mapped[Decimal] = mapped_column(Numeric)


class AnalysisFile(Base):
    """索引项目内现有原始解译文件，并保留内容校验值。"""

    __tablename__ = "analysis_file"
    __table_args__ = (
        UniqueConstraint("analysis_id", "file_type"),
        CheckConstraint("file_type IN ('DAT', 'HDR', 'CSV', 'RGB')", name="ck_file_type"),
    )

    file_id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("hyperspectral_analysis.analysis_id"))
    file_type: Mapped[str] = mapped_column(String(3))
    file_name: Mapped[str] = mapped_column(Text)
    file_path: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(BigInteger)
    file_hash: Mapped[str] = mapped_column(String(64))

