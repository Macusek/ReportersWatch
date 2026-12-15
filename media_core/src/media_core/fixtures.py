"""Fixture adapters activate only after SHA256 equality with trusted canonical manifest."""

import hashlib
import json
from pathlib import Path
from typing import Literal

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
    reporter_face_bbox: BoundingBox | None = None
    reporter_face_dx_per_frame: int = 0
    reporter_profile_id: str | None = None
    text_bbox: BoundingBox
    text: str = Field(repr=False)
    speech: tuple[SpeechObservation, ...]
    warning: str


def matching_fixture(source: Path, directory: Path) -> FixtureManifest | None:
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    for name in ("offline-demo.json", "beta-demo.json", "beta-demo-mov.json", "beta-demo-mp3.json"):
        manifest_path = directory / name
        if manifest_path.is_file():
            manifest = FixtureManifest.model_validate(
                json.loads(manifest_path.read_text(encoding="utf-8"))
            )
            if digest == manifest.sha256:
                return manifest
    return None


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
        detections = (
            Detection(
                kind="FACE",
                confidence=0.0,
                bbox=bbox,
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
            ),
        )
        if self.manifest.reporter_face_bbox:
            reporter_bbox = self.manifest.reporter_face_bbox.model_copy(
                update={
                    "x": self.manifest.reporter_face_bbox.x
                    + frame.index * self.manifest.reporter_face_dx_per_frame,
                }
            )
            detections += (
                Detection(
                    kind="FACE",
                    confidence=0.0,
                    bbox=reporter_bbox,
                    start_ms=frame.timestamp_ms,
                    end_ms=frame.timestamp_ms + 1,
                ),
            )
        return detections


class FixtureReporterMatcher:
    """Manual geometric fixture override, never automatic identity recognition."""

    def __init__(self, manifest: FixtureManifest, profile_id: str | None) -> None:
        self.manifest, self.profile_id = manifest, profile_id

    def match(
        self, frame: Frame, detection: Detection
    ) -> Literal["REPORTER", "OTHER", "UNCERTAIN"]:
        expected = self.manifest.reporter_face_bbox
        if (
            not expected
            or self.profile_id is None
            or self.profile_id != self.manifest.reporter_profile_id
        ):
            return "UNCERTAIN"
        expected = expected.model_copy(
            update={"x": expected.x + frame.index * self.manifest.reporter_face_dx_per_frame}
        )
        return "REPORTER" if detection.kind == "FACE" and detection.bbox == expected else "OTHER"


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
