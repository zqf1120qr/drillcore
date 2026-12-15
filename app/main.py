from fastapi import FastAPI

from .data_management.api import router
from .visualization.api import router as visualization_router

app = FastAPI(title="数字岩心平台 API", version="2.0.0")
app.include_router(router)
app.include_router(visualization_router)

