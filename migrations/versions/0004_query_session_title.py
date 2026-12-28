"""Persist the user's query session title."""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("query_session", sa.Column("title", sa.String(80), nullable=True))


def downgrade():
    op.drop_column("query_session", "title")
