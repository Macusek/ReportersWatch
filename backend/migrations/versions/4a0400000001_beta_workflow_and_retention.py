"""Version approval, complete corrections, safe audit metadata and retention policy."""

import sqlalchemy as sa
from alembic import op

revision = "4a0400000001"
down_revision = "3a0300000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("media_jobs", sa.Column("approved_version", sa.Integer(), nullable=True))
    op.add_column("media_jobs", sa.Column("mask_corrections", sa.JSON(), nullable=True))
    op.add_column("media_jobs", sa.Column("source_extension", sa.String(5), nullable=True))
    op.add_column("audit_events", sa.Column("details", sa.JSON(), nullable=True))
    op.create_table(
        "retention_policy",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.CheckConstraint("seconds >= 5 AND seconds <= 604800", name="ck_retention_range"),
    )
    op.execute("INSERT INTO retention_policy (id,seconds) VALUES (1,86400)")


def downgrade():
    op.drop_table("retention_policy")
    op.drop_column("audit_events", "details")
    for column in ("source_extension", "mask_corrections", "approved_version"):
        op.drop_column("media_jobs", column)
