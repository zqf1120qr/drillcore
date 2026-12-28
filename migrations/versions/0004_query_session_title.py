"""Persist the user's query session title."""

from alembic import context, op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    if not context.is_offline_mode():
        from app.intelligent_query.config import ensure_local_database
        ensure_local_database(op.get_bind())
    op.add_column("query_session", sa.Column("title", sa.String(80), nullable=True))


def downgrade():
    if not context.is_offline_mode():
        from app.intelligent_query.config import ensure_local_database
        ensure_local_database(op.get_bind())
    op.drop_column("query_session", "title")
