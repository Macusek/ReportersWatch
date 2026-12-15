"""Store a retention-bound display name for new imports."""

import sqlalchemy as sa
from alembic import op

revision = "4a0600000001"
down_revision = "4a0400000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("media_jobs", sa.Column("display_name", sa.String(160), nullable=True))


def downgrade():
    op.drop_column("media_jobs", "display_name")
