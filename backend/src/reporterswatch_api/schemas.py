from datetime import datetime
from typing import Literal
from uuid import UUID

from media_core.models import ReviewReport
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .models import JobStatus, Role


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    api: Literal["ok"] = "ok"
    db: Literal["ok", "unavailable"]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=1024)
    totp: SecretStr = Field(min_length=6, max_length=6)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    login: str
    role: Role


class SessionResponse(BaseModel):
    user: UserResponse
    csrf_token: str


class MetadataResponse(BaseModel):
    container: str
    duration_ms: int
    video_codec: str | None = None
    audio_codec: str | None = None
    width: int | None = None
    height: int | None = None


class JobResponse(BaseModel):
    id: UUID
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


class StatusHistoryEntry(BaseModel):
    status: JobStatus
    at: datetime


class ReviewResponse(ReviewReport):
    job_id: UUID
    version: int
    preview_url: str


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
    version: Literal["0.3.0"] = "0.3.0"
    roles: list[Role]
    statuses: list[JobStatus]
    mode: Literal["demo-foundation"] = "demo-foundation"
