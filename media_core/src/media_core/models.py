"""Model-independent contracts. Times are milliseconds; boxes use pixel coordinates."""

from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TimeRange(Contract):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> "TimeRange":
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be greater than start_ms")
        return self


class BoundingBox(Contract):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class Frame(Contract):
    index: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    pixel_format: Literal["rgb24", "bgr24"] = "rgb24"
    # Payload stays local and outside JSON/DB contracts.
    data: bytes = Field(exclude=True, repr=False)


class Detection(TimeRange):
    kind: Literal["FACE", "PLATE", "TEXT"]
    confidence: float = Field(ge=0, le=1)
    bbox: BoundingBox
    track_id: str | None = None


class Track(TimeRange):
    id: str
    kind: Literal["FACE", "PLATE", "TEXT"]
    detections: tuple[Detection, ...] = ()
    reporter_match: Literal["REPORTER", "OTHER", "UNCERTAIN"] = "UNCERTAIN"


class AudioSegment(TimeRange):
    sample_rate: int = Field(gt=0)
    channels: int = Field(ge=1, le=8)
    speaker: Literal["REPORTER", "OTHER", "UNCERTAIN"] = "UNCERTAIN"
    pcm: bytes = Field(default=b"", exclude=True, repr=False)


class MediaMetadata(Contract):
    container: str
    duration_ms: int = Field(gt=0)
    video_codec: str | None = None
    audio_codec: str | None = None
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)


class ProcessingRequest(Contract):
    job_id: UUID
    source: Path = Field(repr=False)
    output_dir: Path | None = Field(default=None, repr=False)
    face_enabled: bool = True
    text_enabled: bool = True
    voice_enabled: bool = True
    audio_pii_enabled: bool = True
    reporter_reference_assets: tuple[Path, ...] = Field(default=(), repr=False)


class ReviewEvent(TimeRange):
    id: str
    kind: Literal["FACE", "PLATE", "TEXT", "AUDIO_PII", "VOICE"]
    bbox: BoundingBox | None = None
    track_id: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    is_placeholder: bool
    adapter: str


class AdapterInfo(Contract):
    name: str
    modality: Literal["image", "audio"]
    is_placeholder: bool


class ReviewReport(Contract):
    duration_ms: int = Field(gt=0)
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    media_type: Literal["video/mp4", "audio/mpeg"]
    events: tuple[ReviewEvent, ...] = ()
    adapters: tuple[AdapterInfo, ...] = ()
    demo: bool = True
    warning: str


class ProcessingResult(Contract):
    job_id: UUID
    status: Literal["IN_REVIEW", "SAFE_BLOCKED", "FAILED"]
    output_path: Path | None = Field(default=None, repr=False)
    demo: bool = True
    reason: str
    review: ReviewReport | None = None

    @model_validator(mode="after")
    def blocked_has_no_output(self) -> "ProcessingResult":
        if self.status in ("SAFE_BLOCKED", "FAILED") and self.output_path is not None:
            raise ValueError("Blocked or failed processing cannot expose output")
        if self.status == "IN_REVIEW" and self.output_path is None:
            raise ValueError("Review requires an output")
        return self
