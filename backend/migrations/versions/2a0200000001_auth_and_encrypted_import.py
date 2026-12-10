"""MFA sessions and encrypted source metadata; upgrade existing sprint 1 schema."""

import sqlalchemy as sa
from alembic import op

revision = "2a0200000001"
down_revision = "9f6b17364382"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("totp_ciphertext", sa.String(512), nullable=True))
    op.add_column(
        "users", sa.Column("last_totp_counter", sa.Integer(), nullable=False, server_default="-1")
    )
    op.add_column("media_jobs", sa.Column("reporter_profile_id", sa.String(100), nullable=True))
    op.add_column("media_jobs", sa.Column("media_metadata", sa.JSON(), nullable=True))
    op.add_column("media_jobs", sa.Column("encrypted_object_key", sa.String(100), nullable=True))
    op.add_column("media_jobs", sa.Column("size_bytes", sa.Integer(), nullable=True))
    op.create_table(
        "auth_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_epoch", sa.Integer(), nullable=False),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table(
        "login_throttle",
        sa.Column("bucket", sa.String(64), primary_key=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("reset_epoch", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("login_throttle")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    for column in ("size_bytes", "encrypted_object_key", "media_metadata", "reporter_profile_id"):
        op.drop_column("media_jobs", column)
    op.drop_column("users", "last_totp_counter")
    op.drop_column("users", "totp_ciphertext")
