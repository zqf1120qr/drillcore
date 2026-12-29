
import os
import shutil
import subprocess
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

# PostgreSQL 安装路径，按实际版本修改
PG_DUMP = shutil.which("pg_dump") or \
    r"C:\Program Files\PostgreSQL\17\bin\pg_dump.exe"

# 读取项目数据库配置
host = os.getenv("DB_HOST", "localhost")
port = os.getenv("DB_PORT", "5432")
user = os.environ["DB_USER"]
password = os.environ["DB_PASSWORD"]
database = os.environ["DB_NAME"]

# 防止误导出远程数据库
if host not in ("localhost", "127.0.0.1", "::1"):
    raise RuntimeError("当前 .env 连接的是远程数据库，请切换为本地数据库配置")

# 创建备份目录
output_dir = Path(__file__).resolve().parent / "backup"
output_dir.mkdir(exist_ok=True)

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
output = output_dir / f"{database}_{timestamp}.backup"

env = os.environ.copy()
env["PGPASSWORD"] = password

# 完整导出数据库
subprocess.run([
    PG_DUMP,
    "-h", host,
    "-p", port,
    "-U", user,
    "-d", database,
    "-F", "c",
    "--no-owner",
    "--no-acl",
    "-f", str(output)
], env=env, check=True)

print(f"数据库导出成功：{output}")
