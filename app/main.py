from fastapi import FastAPI

from .data_management.api import router

app = FastAPI(title="DrillCore 数据管理 API", version="1.0.0")
app.include_router(router)

