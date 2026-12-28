import os
from ipaddress import ip_address
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

OLLAMA_URL = os.getenv("QUERY_OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("QUERY_LLM_MODEL", "qwen3:4b")
LLM_CONTEXT = int(os.getenv("QUERY_LLM_CONTEXT", "8192"))
LLM_TIMEOUT = float(os.getenv("QUERY_LLM_TIMEOUT", "180"))
LLM_MAX_OUTPUT_TOKENS = int(os.getenv("QUERY_LLM_MAX_OUTPUT_TOKENS", "1600"))
AGENT_TIMEOUT = float(os.getenv("QUERY_AGENT_TIMEOUT", "240"))
AGENT_CALLS = int(os.getenv("QUERY_AGENT_CALLS", "5"))
AGENT_RESULT_ROWS = int(os.getenv("QUERY_AGENT_RESULT_ROWS", "12"))
AGENT_RESULT_CHARS = int(os.getenv("QUERY_AGENT_RESULT_CHARS", "5200"))
EMBEDDING_MODEL = os.getenv("QUERY_EMBEDDING_MODEL", "BAAI/bge-m3")
EMBEDDING_PATH = os.getenv("QUERY_EMBEDDING_PATH", "")
EMBEDDING_DEVICE = os.getenv("QUERY_EMBEDDING_DEVICE", "cpu")
EMBEDDING_REVISION = os.getenv("QUERY_EMBEDDING_REVISION", "1")
EMBEDDING_MAX_LENGTH = int(os.getenv("QUERY_EMBEDDING_MAX_LENGTH", "8192"))
EMBEDDING_BATCH_SIZE = int(os.getenv("QUERY_EMBEDDING_BATCH_SIZE", "8"))
EMBEDDING_VERSION = f"{EMBEDDING_MODEL}:{EMBEDDING_REVISION}:dense1024:{EMBEDDING_MAX_LENGTH}"
EMBEDDING_DIMENSION = 1024


def ensure_local_database(connection):
    """第六阶段只向本机实验数据库写入。"""
    address = connection.execute(text("SELECT inet_server_addr()")).scalar_one()
    if address is not None and not ip_address(str(address)).is_loopback:
        raise RuntimeError("当前 PostgreSQL 连接不是本机实验数据库，已拒绝智能查询数据写入")
