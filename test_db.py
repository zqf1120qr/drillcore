import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, URL

# 读取数据库配置文件
load_dotenv()

# 构建数据库连接地址
database_url = URL.create(
    drivername="postgresql+psycopg",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME"),
    query={"client_encoding": "utf8"},
)

# 创建数据库引擎
engine = create_engine(database_url)

# 建立数据库连接并执行SQL查询
with engine.connect() as conn:
    result = conn.execute(text("""
        SELECT current_database(),
               current_user,
               version()
    """))

    database, user, version = result.fetchone()

    print("数据库连接成功")
    print("数据库名称：", database)
    print("当前用户：", user)
    print("数据库版本：", version)

# 释放连接资源
engine.dispose()
