"""Persist the state immediately before each query turn."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("query_turn", sa.Column("state_before", JSONB(), nullable=True))


def downgrade():
    op.drop_column("query_turn", "state_before")
