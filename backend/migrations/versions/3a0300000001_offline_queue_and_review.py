"""Persist lifecycle history and encrypted draft metadata."""

import sqlalchemy as sa
from alembic import op

revision = "3a0300000001"
down_revision = "2a0200000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("media_jobs", sa.Column("status_history", sa.JSON(), nullable=True))
    op.add_column("media_jobs", sa.Column("processing_error", sa.String(200), nullable=True))
    op.add_column("media_jobs", sa.Column("draft_object_key", sa.String(100), nullable=True))
    op.add_column("media_jobs", sa.Column("review_report", sa.JSON(), nullable=True))


def downgrade():
    for column in ("review_report", "draft_object_key", "processing_error", "status_history"):
        op.drop_column("media_jobs", column)
