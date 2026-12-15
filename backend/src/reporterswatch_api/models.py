import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Enum, ForeignKey, String, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Role(enum.StrEnum):
    EDITOR = "EDITOR"
    ADMIN = "ADMIN"
    ORIGINAL_RECOVERY = "ORIGINAL_RECOVERY"


class JobStatus(enum.StrEnum):
    NEW = "NEW"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    IN_REVIEW = "IN_REVIEW"
    APPROVED = "APPROVED"
    EXPORTED = "EXPORTED"
    FAILED = "FAILED"
    SAFE_BLOCKED = "SAFE_BLOCKED"
    EXPIRED = "EXPIRED"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    login: Mapped[str] = mapped_column(String(100), unique=True)
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False, create_constraint=True))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    totp_ciphertext: Mapped[str | None] = mapped_column(String(512))
    last_totp_counter: Mapped[int] = mapped_column(default=-1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class MediaJob(Base):
    __tablename__ = "media_jobs"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_job_version"),
        CheckConstraint("mode IN ('FILE', 'LIVE')", name="ck_job_mode"),
        CheckConstraint("expires_at > created_at", name="ck_job_expiry"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    mode: Mapped[str] = mapped_column(String(4), default="FILE")
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False, create_constraint=True), default=JobStatus.NEW
    )
    selected_features: Mapped[list[str]] = mapped_column(JSON, default=list)
    language_scope: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["pl", "en"])
    version: Mapped[int] = mapped_column(default=1)
    checksum: Mapped[str | None] = mapped_column(String(64))
    reporter_profile_id: Mapped[str | None] = mapped_column(String(100))
    media_metadata: Mapped[dict | None] = mapped_column(JSON)
    encrypted_object_key: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column()
    status_history: Mapped[list[dict] | None] = mapped_column(JSON)
    processing_error: Mapped[str | None] = mapped_column(String(200))
    draft_object_key: Mapped[str | None] = mapped_column(String(100))
    review_report: Mapped[dict | None] = mapped_column(JSON)
    approved_version: Mapped[int | None] = mapped_column()
    mask_corrections: Mapped[list[dict] | None] = mapped_column(JSON)
    source_extension: Mapped[str | None] = mapped_column(String(5))
    display_name: Mapped[str | None] = mapped_column(String(160))
    manual_verifications: Mapped[list[dict] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    """Metadata only; no free-form sensitive transcripts, secrets or file content."""

    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(64))
    object_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    result: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict | None] = mapped_column(JSON)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    expires_epoch: Mapped[int] = mapped_column()


class LoginThrottle(Base):
    __tablename__ = "login_throttle"
    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(default=0)
    reset_epoch: Mapped[int] = mapped_column()


class RetentionPolicy(Base):
    __tablename__ = "retention_policy"
    id: Mapped[int] = mapped_column(primary_key=True)
    seconds: Mapped[int] = mapped_column()
    __table_args__ = (
        CheckConstraint("seconds >= 5 AND seconds <= 604800", name="ck_retention_range"),
    )
