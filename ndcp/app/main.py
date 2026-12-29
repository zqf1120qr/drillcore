from fastapi import FastAPI

from .ndcp.api import router as ndcp_router

app = FastAPI(title="系统D · 全国数字岩心平台数据模块", version="1.0.0")
app.include_router(ndcp_router)
