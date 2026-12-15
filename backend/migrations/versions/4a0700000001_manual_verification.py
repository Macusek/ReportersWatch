"""Persist reviewed uncertainty intervals independently of ordinary corrections."""

import sqlalchemy as sa
from alembic import op

revision = "4a0700000001"
down_revision = "4a0600000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("media_jobs", sa.Column("manual_verifications", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("media_jobs", "manual_verifications")
