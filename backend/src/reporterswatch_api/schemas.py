from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .models import JobStatus, Role


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    api: Literal["ok"] = "ok"
    db: Literal["ok", "unavailable"]


class MediaJobSummary(BaseModel):
    id: UUID
    status: JobStatus
    expires_at: datetime
    version: int = Field(ge=1)


class JobListResponse(BaseModel):
    items: list[MediaJobSummary]
    total: int = Field(ge=0)


class ContractResponse(BaseModel):
    version: Literal["0.1.0"] = "0.1.0"
    roles: list[Role]
    statuses: list[JobStatus]
    mode: Literal["demo-foundation"] = "demo-foundation"
