from alembic import context

from app.data_management.database import database_url, engine
from app.data_management.models import Base
from app.intelligent_query import models  # noqa: F401

# 使用应用现有连接配置，避免在 Alembic 配置中存放密码。
if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()

