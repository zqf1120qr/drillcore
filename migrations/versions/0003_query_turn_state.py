"""Persist the state immediately before each query turn."""

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    if not context.is_offline_mode():
        from app.intelligent_query.config import ensure_local_database
        ensure_local_database(op.get_bind())
    op.add_column("query_turn", sa.Column("state_before", JSONB(), nullable=True))


def downgrade():
    if not context.is_offline_mode():
        from app.intelligent_query.config import ensure_local_database
        ensure_local_database(op.get_bind())
    op.drop_column("query_turn", "state_before")
