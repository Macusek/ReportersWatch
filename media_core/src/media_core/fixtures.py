"""Fixture adapters activate only after SHA256 equality with trusted canonical manifest."""

import hashlib
import json
from pathlib import Path

from pydantic import Field

from .audio import SpeechObservation, contains_pii
from .models import BoundingBox, Contract, Detection, Frame


class FixtureManifest(Contract):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    duration_ms: int = Field(gt=0)
    fps: int = Field(gt=0, le=30)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    face_bbox: BoundingBox
    face_dx_per_frame: int = 0
    text_bbox: BoundingBox
    text: str = Field(repr=False)
    speech: tuple[SpeechObservation, ...]
    warning: str


def matching_fixture(source: Path, directory: Path) -> FixtureManifest | None:
    manifest_path = directory / "offline-demo.json"
    if not manifest_path.is_file():
        return None
    manifest = FixtureManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return manifest if digest == manifest.sha256 else None


class FixtureFaceDetector:
    name = "fixture-manual-moving-face"

    def __init__(self, manifest: FixtureManifest) -> None:
        self.manifest = manifest

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        bbox = self.manifest.face_bbox.model_copy(
            update={
                "x": self.manifest.face_bbox.x + frame.index * self.manifest.face_dx_per_frame,
            }
        )
        return (
            Detection(
                kind="FACE",
                confidence=0.0,
                bbox=bbox,
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
            ),
        )


class FixtureOCRAdapter:
    name = "fixture-manual-ocr-regex"

    def __init__(self, manifest: FixtureManifest) -> None:
        self.manifest = manifest

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        if not contains_pii(self.manifest.text):
            return ()
        return (
            Detection(
                kind="TEXT",
                confidence=0.0,
                bbox=self.manifest.text_bbox,
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
            ),
        )


class FixtureASRAdapter:
    name = "fixture-manual-asr-timestamps"

    def __init__(self, manifest: FixtureManifest) -> None:
        self.manifest = manifest

    def transcribe(self, source: Path) -> tuple[SpeechObservation, ...]:
        return self.manifest.speech
