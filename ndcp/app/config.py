"""项目配置：沿用 drillcore 的 .env 约定，并兼容独立运行与放入 drillcore 子目录两种位置。"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
_CANDIDATES = [
    os.getenv("NDCP_ENV_FILE"),
    ROOT / ".env",
    ROOT.parent / ".env",
    ROOT.parent / "drillcore" / ".env",
]
for _p in _CANDIDATES:
    if _p and Path(_p).exists():
        load_dotenv(_p, override=False)
        ENV_FILE = Path(_p)
        break
else:
    ENV_FILE = None

SCHEMA = os.getenv("NDCP_SCHEMA", "ndcp")
