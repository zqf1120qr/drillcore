"""系统D 模块 API 路由。"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import SessionLocal
from . import repository

router = APIRouter(prefix="/api/ndcp", tags=["系统D · 全国数字岩心平台"])


def get_session():
    with SessionLocal() as session:
        yield session


Database = Annotated[Session, Depends(get_session)]


@router.get("/summary", summary="数据总量与采集元信息")
def summary(session: Database):
    return repository.summary(session)


@router.get("/charts", summary="总览聚合图表数据（PostgreSQL 实时聚合）")
def charts(session: Database):
    return repository.charts(session)


@router.get("/catalog", summary="全国钻孔目录检索")
def catalog(
    session: Database,
    q: str = Query("", description="孔号 / 项目 / 位置 / dataId 关键词"),
    sheng: str = Query("", description="省级行政区全称"),
    zklx: str = Query("", description="钻孔类型"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    total, items = repository.list_catalog(session, q, sheng, zklx, limit, offset)
    return {"total": total, "items": items}


@router.get("/catalog/{data_id}", summary="钻孔详情（含完整 JSON）")
def catalog_detail(data_id: str, session: Database):
    record = repository.get_record(session, data_id)
    if record is None:
        raise HTTPException(404, "钻孔不存在")
    return record


@router.get("/core", summary="数字化岩心钻孔列表")
def core(
    session: Database,
    q: str = Query("", description="孔号 / 项目关键词"),
    sheng: str = Query("", description="省级行政区全称"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    total, items = repository.list_core(session, q, sheng, limit, offset)
    return {"total": total, "items": items}


@router.get("/admin", summary="省 / 市 / 县钻孔统计")
def admin(
    session: Database,
    level: str = Query("省", pattern="^[省市县]$"),
    q: str = Query("", description="名称关键词"),
    limit: int = Query(300, ge=1, le=1000),
):
    return repository.list_admin(session, level, q, limit)


@router.get("/logs", summary="采集调用日志")
def logs(session: Database, limit: int = Query(200, ge=1, le=500)):
    return repository.list_logs(session, limit)


@router.get("/raw/{name}", summary="平台原始响应样例")
def raw(name: str):
    data = repository.raw_sample(name)
    if data is None:
        raise HTTPException(404, "原始响应不存在")
    return data
