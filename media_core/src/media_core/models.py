"""Model-independent contracts. Times are milliseconds; boxes use pixel coordinates."""

from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

from .diagnostics import MediaErrorCode

FAIL_SAFE_ADAPTER = "conservative-full-frame-on-uncertainty"
FAIL_SAFE_ID_PREFIX = "safe-frame-"


def is_fail_safe_mask(event_id: str | None, adapter: str | None = None) -> bool:
    return adapter == FAIL_SAFE_ADAPTER or bool(
        event_id and event_id.startswith(FAIL_SAFE_ID_PREFIX)
    )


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
    rotation: Literal[0, 90, 180, 270] = Field(default=0, exclude=True)


class MaskKeyframe(Contract):
    at_ms: int = Field(ge=0)
    bbox: BoundingBox


class TimedMask(TimeRange):
    bbox: BoundingBox
    keyframes: tuple[MaskKeyframe, ...] = Field(default=(), max_length=60)

    @model_validator(mode="after")
    def ordered_keyframes(self) -> "TimedMask":
        previous = self.start_ms - 1
        for item in self.keyframes:
            if not previous < item.at_ms < self.end_ms:
                raise ValueError("Keyframes must be unique, ordered and inside the mask range")
            previous = item.at_ms
        return self

    @model_serializer(mode="wrap")
    def compact(self, handler):
        data = handler(self)
        if not data.get("keyframes"):
            data.pop("keyframes", None)
        if data.get("track_id") is None:
            data.pop("track_id", None)
        if data.get("operation") == "replace":
            data.pop("operation", None)
        return data


class MaskCorrection(TimedMask):
    id: str = Field(min_length=1, max_length=100)
    event_id: str | None = Field(default=None, min_length=1, max_length=200)
    track_id: str | None = Field(default=None, min_length=1, max_length=200)
    operation: Literal["replace", "remove"] = "replace"
    kind: Literal["FACE", "PLATE", "TEXT"]

    @model_validator(mode="after")
    def valid_target(self) -> "MaskCorrection":
        if self.event_id and self.track_id:
            raise ValueError("Use one correction target")
        if self.operation == "remove" and (not (self.event_id or self.track_id) or self.keyframes):
            raise ValueError("Removal requires a target and no keyframes")
        return self


class ManualVerification(TimeRange):
    boxes: tuple[BoundingBox, ...] = Field(default=(), max_length=20)
    timed_boxes: tuple[TimedMask, ...] = Field(default=(), max_length=60)

    @model_validator(mode="after")
    def covers_reviewed_range(self) -> "ManualVerification":
        if any(m.start_ms < self.start_ms or m.end_ms > self.end_ms for m in self.timed_boxes):
            raise ValueError("Timed mask exceeds reviewed range")
        if self.timed_boxes and not self.boxes:
            cursor = self.start_ms
            for mask in sorted(self.timed_boxes, key=lambda item: item.start_ms):
                if mask.start_ms > cursor:
                    break
                cursor = max(cursor, mask.end_ms)
            if cursor < self.end_ms:
                raise ValueError("Timed masks must cover the reviewed range")
        return self


class ProcessingRequest(Contract):
    job_id: UUID
    source: Path = Field(repr=False)
    output_dir: Path | None = Field(default=None, repr=False)
    version: int = Field(default=1, ge=1)
    reporter_profile_id: str | None = None
    mask_corrections: tuple[MaskCorrection, ...] = Field(default=(), max_length=100)
    manual_verifications: tuple[ManualVerification, ...] = Field(default=(), max_length=40)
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
    is_fail_safe: bool = False

    @model_validator(mode="before")
    @classmethod
    def recognize_legacy_fail_safe(cls, value):
        if isinstance(value, dict) and is_fail_safe_mask(value.get("id"), value.get("adapter")):
            return {**value, "is_fail_safe": True}
        return value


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
    error_code: MediaErrorCode | None = None
    review: ReviewReport | None = None

    @model_validator(mode="after")
    def blocked_has_no_output(self) -> "ProcessingResult":
        if self.status in ("SAFE_BLOCKED", "FAILED") and self.output_path is not None:
            raise ValueError("Blocked or failed processing cannot expose output")
        if self.status == "IN_REVIEW" and self.output_path is None:
            raise ValueError("Review requires an output")
        return self
