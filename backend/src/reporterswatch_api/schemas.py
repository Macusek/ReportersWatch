from datetime import datetime
from typing import Literal
from uuid import UUID

from media_core.diagnostics import MediaErrorCode
from media_core.models import (
    BoundingBox,
    ManualVerification,
    MaskCorrection,
    ReviewReport,
    TimedMask,
)
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .models import JobStatus, Role
from .worker_status import JobStage


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    api: Literal["ok"] = "ok"
    db: Literal["ok", "unavailable"]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=1024)
    totp: SecretStr | None = Field(default=None, min_length=6, max_length=6)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    login: str
    role: Role


class SessionResponse(BaseModel):
    user: UserResponse
    csrf_token: str
    synthetic_clip_review: bool = False


class MetadataResponse(BaseModel):
    container: str
    duration_ms: int
    video_codec: str | None = None
    audio_codec: str | None = None
    width: int | None = None
    height: int | None = None


class JobResponse(BaseModel):
    id: UUID
    display_name: str | None = Field(default=None, max_length=160)
    status: JobStatus
    selected_features: list[Literal["FACE", "TEXT", "VOICE"]]
    reporter_profile_id: str | None
    created_at: datetime
    expires_at: datetime
    version: int = Field(ge=1)
    metadata: MetadataResponse
    demo: Literal[True] = True
    warning: str = "Wynik roboczy prototypu wymaga kontroli. Eksport jest zablokowany."
    status_history: list["StatusHistoryEntry"]
    preview_available: bool
    processing_error: str | None
    processing_error_code: MediaErrorCode | None = None
    approved_version: int | None
    export_available: bool
    statistics: "Statistics"
    processing_stage: JobStage | None = None


class StatusHistoryEntry(BaseModel):
    status: JobStatus
    at: datetime


class CodedMediaErrorResponse(BaseModel):
    detail: str
    code: MediaErrorCode | None = None


class ReviewResponse(ReviewReport):
    manual_verifications: list[ManualVerification] = Field(default_factory=list)
    job_id: UUID
    version: int
    preview_url: str
    corrections: list[MaskCorrection]
    statistics: "Statistics"


class Statistics(BaseModel):
    face_count: int = 0
    plate_count: int = 0
    text_count: int = 0
    audio_pii_count: int = 0
    voice_count: int = 0
    processing_ms: int | None = None


class VersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1, strict=True)


class UncertaintyPreviewRequest(VersionRequest):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    totp: SecretStr | None = Field(default=None, min_length=6, max_length=6)
    reason: SecretStr = Field(min_length=10, max_length=500)


class ProtectedCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    receipt: str = Field(min_length=1, max_length=100)
    decision: Literal["remove", "replace"]
    boxes: list[BoundingBox] = Field(default_factory=list, max_length=20)
    timed_boxes: list[TimedMask] = Field(default_factory=list, max_length=60)


class GrantedCorrection(ProtectedCorrection):
    grant_start_ms: int = Field(ge=0)
    grant_end_ms: int = Field(gt=0)


class UncertaintyDecisionRequest(VersionRequest, ProtectedCorrection):
    acknowledged: Literal[True]
    reason: SecretStr = Field(min_length=10, max_length=500)

    @field_validator("acknowledged", mode="before")
    @classmethod
    def explicit_ack(cls, value):
        if value is not True:
            raise ValueError("Explicit acknowledgement is required")
        return value


class CorrectionRequest(VersionRequest):
    masks: list[MaskCorrection] = Field(max_length=100)
    protected_changes: list[GrantedCorrection] = Field(default_factory=list, max_length=40)
    protected_acknowledged: Literal[True] | None = None
    protected_reason: SecretStr | None = Field(default=None, min_length=10, max_length=500)

    @field_validator("protected_acknowledged", mode="before")
    @classmethod
    def explicit_protected_ack(cls, value):
        if value is not None and value is not True:
            raise ValueError("Explicit acknowledgement is required")
        return value


class ApproveRequest(VersionRequest):
    acknowledged: Literal[True]

    @field_validator("acknowledged", mode="before")
    @classmethod
    def explicit_ack(cls, value):
        if value is not True:
            raise ValueError("Explicit acknowledgement is required")
        return value


class RecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    totp: SecretStr = Field(min_length=6, max_length=6)
    reason: SecretStr = Field(min_length=10, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        if not isinstance(value, str):
            raise ValueError("Invalid justification")
        return value.strip()


class RetentionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seconds: int = Field(ge=5, le=604800)


class JobListResponse(BaseModel):
    items: list[JobResponse]
    total: int = Field(ge=0)


class ReporterProfile(BaseModel):
    id: Literal["demo-reporter"] = "demo-reporter"
    display_name: str = "Reporter demo — placeholder"
    is_placeholder: Literal[True] = True


class ReporterProfilesResponse(BaseModel):
    items: list[ReporterProfile]
    total: int


class ContractResponse(BaseModel):
    version: Literal["0.4.0"] = "0.4.0"
    roles: list[Role]
    statuses: list[JobStatus]
    mode: Literal["demo-foundation"] = "demo-foundation"
