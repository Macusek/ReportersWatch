"""Local Haar baseline and explicit unavailable adapters. No identity recognition."""

from pathlib import Path

import cv2
import numpy as np

from .models import BoundingBox, Detection, Frame
from .probe import MediaDependencyUnavailable, MediaError


def frame_pixels(frame: Frame) -> np.ndarray:
    expected = frame.width * frame.height * 3
    if len(frame.data) != expected:
        raise MediaError("Frame payload does not match RGB/BGR dimensions")
    return np.frombuffer(frame.data, dtype=np.uint8).reshape((frame.height, frame.width, 3))


class HaarFaceDetector:
    """Frontal-face baseline, not a complete detector or anonymization pipeline.

    Haar votes are not calibrated probabilities. confidence=0.0 is a conservative
    sentinel in the existing contract; it MUST NOT grant reporter exemptions or
    automatic publication. Diagnostic output states this explicitly.
    """

    name = "opencv-haar-frontalface-baseline"
    confidence_calibrated = False

    def __init__(self) -> None:
        cascade = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        self._classifier = cv2.CascadeClassifier(str(cascade))
        if self._classifier.empty():
            raise MediaDependencyUnavailable("Packaged local Haar cascade is unavailable")

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        pixels = frame_pixels(frame)
        conversion = cv2.COLOR_RGB2GRAY if frame.pixel_format == "rgb24" else cv2.COLOR_BGR2GRAY
        gray = cv2.cvtColor(pixels, conversion)
        boxes = self._classifier.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24)
        )
        return tuple(
            Detection(
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
                kind="FACE",
                confidence=0.0,
                bbox=BoundingBox(x=int(x), y=int(y), width=int(w), height=int(h)),
            )
            for x, y, w, h in boxes
        )


class UnavailablePlateDetector:
    """Explicit adapter boundary; absence never masquerades as zero detections."""

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        raise MediaDependencyUnavailable("PLATE_ADAPTER_UNAVAILABLE: no plate model is implemented")


class UnavailableOCRAdapter:
    """Explicit OCR boundary, pending local engine and text-policy implementation."""

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        raise MediaDependencyUnavailable("OCR_ADAPTER_UNAVAILABLE: no OCR model is implemented")


def detect_fixture(source: Path, overlay: Path | None = None) -> dict:
    """Offline diagnostic for synthetic PNG fixtures; no media is published."""
    from .probe import local_file

    path = local_file(source)
    pixels = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if pixels is None:
        raise MediaError("Synthetic fixture image could not be decoded")
    frame = Frame(
        index=0,
        timestamp_ms=0,
        width=pixels.shape[1],
        height=pixels.shape[0],
        pixel_format="bgr24",
        data=pixels.tobytes(),
    )
    detector = HaarFaceDetector()
    detections = detector.detect(frame)
    if overlay:
        if overlay.exists() or overlay.suffix.lower() != ".png":
            raise MediaError("Diagnostic overlay must be a new PNG file")
        for detection in detections:
            b = detection.bbox
            cv2.rectangle(pixels, (b.x, b.y), (b.x + b.width, b.y + b.height), (0, 0, 255), 2)
        cv2.putText(
            pixels,
            "BASELINE DIAGNOSTIC - NOT ANONYMIZED",
            (12, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 0, 200),
            2,
        )
        overlay.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(overlay), pixels):
            raise MediaError("Diagnostic overlay could not be written")
    return {
        "adapter": detector.name,
        "demo": True,
        "anonymized": False,
        "confidence_calibrated": False,
        "count": len(detections),
        "detections": [d.model_dump() for d in detections],
        "warning": "Frontal Haar baseline only; confidence=0 means uncalibrated. No recall claim.",
    }
