"""Local face detection and explicit unavailable adapters."""

import math
from pathlib import Path

import cv2
import numpy as np

from .diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode
from .models import BoundingBox, Detection, Frame
from .tracking import expanded_box, intersection_over_union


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


class YuNetFaceDetector:
    name = "opencv-yunet-2023mar"
    supports_track_recovery = True
    has_detector_scores = True

    def __init__(self, path: Path) -> None:
        self.path = path
        self._model = None

    def check_available(self) -> None:
        try:
            if self._model is None:
                self._model = cv2.FaceDetectorYN.create(
                    str(self.path), "", (320, 320), 0.38, 0.3, 256
                )
        except (OSError, cv2.error, SystemError):
            raise MediaDependencyUnavailable("Local face model is unavailable") from None

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        strong, _ = self.detect_with_edge_evidence(frame)
        return strong

    def detect_with_edge_evidence(
        self, frame: Frame, boundary_regions: tuple[BoundingBox, ...] = ()
    ) -> tuple[tuple[Detection, ...], tuple[Detection, ...]]:
        self.check_available()
        try:
            pixels = frame_pixels(frame)
            bgr = (
                cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR) if frame.pixel_format == "rgb24" else pixels
            )
            # Keep 720p detail for small faces without scaling inference to full 4K.
            scale = min(1.0, 1280 / max(frame.width, frame.height))
            width, height = round(scale * frame.width), round(scale * frame.height)
            whole = bgr
            if scale < 1:
                whole = cv2.resize(bgr, (width, height), interpolation=cv2.INTER_AREA)
            self._model.setInputSize((width, height))
            _, faces = self._model.detect(whole)
            sx, sy = frame.width / width, frame.height / height
            detections = []
            for row in () if faces is None else faces:
                if len(row) != 15 or not np.isfinite(row).all():
                    raise ValueError("Invalid face detection")
                x, y, w, h = row[:4]
                left, top = max(0, math.floor(x * sx)), max(0, math.floor(y * sy))
                right = min(frame.width, math.ceil((x + w) * sx))
                bottom = min(frame.height, math.ceil((y + h) * sy))
                if right > left and bottom > top:
                    detections.append(
                        Detection(
                            kind="FACE",
                            start_ms=frame.timestamp_ms,
                            end_ms=frame.timestamp_ms + 1,
                            bbox=BoundingBox(
                                x=left, y=top, width=right - left, height=bottom - top
                            ),
                            confidence=float(row[14]),
                        )
                    )
            for anchor in boundary_regions[:2]:
                if any(intersection_over_union(anchor, item.bbox) >= 0.25 for item in detections):
                    continue
                candidate = self._padded_edge(frame, bgr, anchor)
                if candidate is not None:
                    detections.append(candidate)
            # Stable tie-breaking makes regenerated masks reproducible for the same model.
            ordered = sorted(detections, key=lambda d: (d.bbox.x, d.bbox.y, -d.confidence))
            return (
                tuple(d for d in ordered if d.confidence >= 0.6),
                tuple(d for d in ordered if d.confidence < 0.6),
            )
        except (ValueError, cv2.error, SystemError):
            raise MediaDependencyUnavailable("Local face inference failed") from None

    def _padded_edge(
        self, frame: Frame, pixels: np.ndarray, anchor: BoundingBox
    ) -> Detection | None:
        margin = max(24, min(anchor.width, anchor.height) // 2)
        region = expanded_box(anchor, frame.width, frame.height, margin)
        end_x, end_y = region.x + region.width, region.y + region.height
        left, top = (margin if region.x == 0 else 0), (margin if region.y == 0 else 0)
        raw = cv2.copyMakeBorder(
            pixels[region.y : end_y, region.x : end_x],
            top,
            margin if end_y == frame.height else 0,
            left,
            margin if end_x == frame.width else 0,
            cv2.BORDER_CONSTANT,
            value=(114, 114, 114),
        )
        h, w = raw.shape[:2]
        scale = min(1.0, 960 / max(h, w))
        sample = cv2.resize(raw, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
        self._model.setInputSize(sample.shape[1::-1])
        _, faces = self._model.detect(sample)
        best = None
        for row in () if faces is None else faces:
            if len(row) != 15 or not np.isfinite(row).all():
                raise ValueError("Invalid edge detection")
            x, y, w, h = row[:4] / scale
            x0, y0 = x + region.x - left, y + region.y - top
            x1, y1 = min(frame.width, math.ceil(x0 + w)), min(frame.height, math.ceil(y0 + h))
            x0, y0 = max(0, math.floor(x0)), max(0, math.floor(y0))
            if x1 <= x0 or y1 <= y0:
                continue
            box = BoundingBox(x=x0, y=y0, width=x1 - x0, height=y1 - y0)
            if intersection_over_union(box, anchor) < 0.4:
                continue
            confidence = float(row[14])
            if best is None or confidence > best.confidence:
                best = Detection(
                    kind="FACE",
                    start_ms=frame.timestamp_ms,
                    end_ms=frame.timestamp_ms + 1,
                    bbox=box,
                    confidence=confidence,
                )
        return best


class UnavailablePlateDetector:
    """Explicit adapter boundary; absence never masquerades as zero detections."""

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        raise MediaDependencyUnavailable("PLATE_ADAPTER_UNAVAILABLE: no plate model is implemented")


class UnavailableOCRAdapter:
    """Explicit OCR boundary, pending local engine and text-policy implementation."""

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        raise MediaDependencyUnavailable(
            "OCR_ADAPTER_UNAVAILABLE: no OCR model is implemented",
            code=MediaErrorCode.OCR_ADAPTER_UNAVAILABLE,
        )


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
