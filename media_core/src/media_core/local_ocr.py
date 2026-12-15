"""Local Tesseract TSV on bounded frame input."""

import csv
import hashlib
import math
import os
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np

from .detectors import frame_pixels
from .diagnostics import MediaDependencyUnavailable, MediaErrorCode
from .models import BoundingBox, Detection, Frame
from .pii import contains_pii
from .tesseract_native import TesseractEngine
from .tracking import intersection_over_union

STREET_ADDRESS = re.compile(
    r"\b(?:ul\.|al\.|aleja|ulica)\s+[^\W\d_][\w .'-]{1,60}\s+\d+[A-Z]?(?:/\d+)?\b",
    re.IGNORECASE,
)
PL_REGISTRATION = re.compile(r"[A-Z]{2,3}\s*[A-Z0-9]{4,5}", re.ASCII)


def unavailable_ocr() -> MediaDependencyUnavailable:
    return MediaDependencyUnavailable(
        "Local OCR unavailable", code=MediaErrorCode.OCR_ADAPTER_UNAVAILABLE
    )


@dataclass(frozen=True)
class TextRegion:
    box: BoundingBox
    confidence: float
    kind: Literal["TEXT", "PLATE"] = "TEXT"


class TesseractOCR:
    name = "tesseract-pol-eng"
    supports_track_recovery = True

    def __init__(self, binary: str = "tesseract", *, native: bool = False):
        self.binary = binary
        self.native = native
        self._engine: TesseractEngine | None = None
        self._previous_key: tuple[int, int, str, bytes] | None = None
        self._previous: tuple[TextRegion, ...] = ()

    def _invoke(self, *args: str, data: bytes = b"") -> str:
        try:
            result = subprocess.run(
                [self.binary, *args],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=12,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
            if len(result.stdout) > 1024 * 1024:
                raise ValueError("OCR result exceeds size limit")
            return result.stdout.decode("utf-8")
        except (OSError, ValueError, subprocess.SubprocessError):
            raise unavailable_ocr() from None

    def check_available(self) -> None:
        languages = self._invoke("--list-langs").splitlines()
        if not {"pol", "eng"} <= set(languages):
            raise unavailable_ocr()
        if self.native and self._engine is None:
            try:
                self._engine = TesseractEngine()
            except (OSError, RuntimeError, AttributeError):
                raise unavailable_ocr() from None

    def close(self) -> None:
        if self._engine is not None:
            self._engine.close()
            self._engine = None
        self._previous_key = None
        self._previous = ()

    def detect(self, frame: Frame) -> tuple[Detection, ...]:
        try:
            color_format = (
                cv2.COLOR_BGR2GRAY if frame.pixel_format == "bgr24" else cv2.COLOR_RGB2GRAY
            )
            gray = cv2.cvtColor(frame_pixels(frame), color_format)
            # Reuse only results for exactly the same grayscale input.
            digest = hashlib.blake2b(gray, digest_size=32).digest()
            key = (frame.width, frame.height, frame.pixel_format, digest)
            if key != self._previous_key:
                self._previous = self._regions(gray)
                self._previous_key = key
        except (ValueError, KeyError, TypeError, csv.Error, cv2.error, RuntimeError):
            raise unavailable_ocr() from None
        return tuple(
            Detection(
                kind=region.kind,
                bbox=region.box,
                confidence=region.confidence,
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
            )
            for region in self._previous
        )

    def _regions(self, gray: np.ndarray) -> tuple[TextRegion, ...]:
        height, width = gray.shape
        regions = list(text_regions(self._recognize(gray), width, height))
        for box, transform, size in line_candidates(gray):
            if any(intersection_over_union(box, item.box) >= 0.35 for item in regions):
                continue
            crop = cv2.warpAffine(gray, transform, size, borderMode=cv2.BORDER_REPLICATE)
            inverse = cv2.invertAffineTransform(transform)
            for item in text_regions(self._recognize(crop, psm=7), *size):
                projected = mapped_box(item.box, inverse, width, height)
                if projected and not any(
                    old.kind == item.kind and intersection_over_union(projected, old.box) >= 0.35
                    for old in regions
                ):
                    regions.append(TextRegion(projected, item.confidence, item.kind))
        return tuple(sorted(regions, key=lambda item: (item.kind, item.box.y, item.box.x)))

    def _recognize(self, gray: np.ndarray, *, psm: int = 11) -> str:
        if self.native:
            if self._engine is None:
                self.check_available()
            output = self._engine.recognize(gray, psm=psm)
        else:
            ok, encoded = cv2.imencode(".png", gray)
            if not ok:
                raise ValueError("OCR input could not be encoded")
            output = self._invoke(
                "stdin",
                "stdout",
                "-l",
                "pol+eng",
                "--oem",
                "1",
                "--psm",
                str(psm),
                "tsv",
                data=encoded.tobytes(),
            )
        if len(output) > 1024 * 1024:
            raise ValueError("OCR result exceeds size limit")
        return output


def mapped_box(box: BoundingBox, matrix: np.ndarray, width: int, height: int) -> BoundingBox | None:
    x, y = box.x, box.y
    right, bottom = x + box.width, y + box.height
    points = cv2.transform(
        np.float32([[[x, y], [right, y], [right, bottom], [x, bottom]]]), matrix
    )[0]
    left = max(0, math.floor(float(points[:, 0].min())))
    top = max(0, math.floor(float(points[:, 1].min())))
    right = min(width, math.ceil(float(points[:, 0].max())))
    bottom = min(height, math.ceil(float(points[:, 1].max())))
    if right > left and bottom > top:
        return BoundingBox(x=left, y=top, width=right - left, height=bottom - top)
    return None


def line_candidates(gray: np.ndarray) -> list[tuple[BoundingBox, np.ndarray, tuple[int, int]]]:
    """Propose a bounded second pass for small or rotated printed lines."""
    height, width = gray.shape
    ratio = min(1.0, 1280 / max(width, height))
    sample = (
        cv2.resize(gray, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
        if ratio < 1
        else gray
    )
    contrast = cv2.morphologyEx(
        sample, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (17, 17))
    )
    _, ink = cv2.threshold(contrast, 22, 255, cv2.THRESH_BINARY)
    merged = cv2.dilate(ink, cv2.getStructuringElement(cv2.MORPH_RECT, (23, 7)))
    contours, _ = cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:24]:
        center, (w, h), angle = cv2.minAreaRect(contour)
        if w < h:
            w, h, angle = h, w, angle + 90
        if angle > 90:
            angle -= 180
        if not (48 <= w <= 640 and 10 <= h <= 125 and w >= 2.3 * h and abs(angle) <= 32):
            continue
        cx, cy = (coordinate / ratio for coordinate in center)
        w, h = (w + 20) / ratio, (h + 14) / ratio
        scale = min(2, max(1.0, 64 / h), 1000 / w)
        size = round(w * scale), round(h * scale)
        transform = cv2.getRotationMatrix2D((cx, cy), angle, scale)
        transform[:, 2] += (size[0] / 2 - cx, size[1] / 2 - cy)
        region = mapped_box(
            BoundingBox(x=0, y=0, width=size[0], height=size[1]),
            cv2.invertAffineTransform(transform),
            width,
            height,
        )
        if region:
            candidates.append((region, transform, size))
        if len(candidates) == 5:
            break
    return candidates


def text_regions(tsv: str, width: int, height: int) -> tuple[TextRegion, ...]:
    reader = csv.DictReader(tsv.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE)
    if not {
        "level",
        "page_num",
        "block_num",
        "par_num",
        "line_num",
        "left",
        "top",
        "width",
        "height",
        "conf",
        "text",
    } <= set(reader.fieldnames or ()):
        raise ValueError("Invalid OCR result")
    lines = defaultdict(list)
    for word in reader:
        if word["level"] != "5" or not word["text"].strip():
            continue
        x, y, w, h = (int(word[field]) for field in ("left", "top", "width", "height"))
        confidence = float(word["conf"])
        if not (0 <= x < x + w <= width and 0 <= y < y + h <= height and 0 <= confidence <= 100):
            raise ValueError("Invalid OCR coordinates")
        key = tuple(word[field] for field in ("page_num", "block_num", "par_num", "line_num"))
        lines[key].append((word["text"], x, y, x + w, y + h, confidence))
    regions = []
    for words in lines.values():
        text = " ".join(word[0] for word in words)
        # Tesseract can report a plate border as a separate "|" or attach it
        # to the first token. Test the complete printable registration.
        tokens = [word[0].strip("/\\|[]()") for word in words]
        registration = " ".join(token for token in tokens if token).upper()
        plate = (
            PL_REGISTRATION.fullmatch(registration) is not None
            and sum(char.isdecimal() for char in registration) >= 2
        )
        # © is a frequent OCR confusion for @. The unchanged email
        # expression still requires both parts and a top-level domain.
        if contains_pii(text.replace("©", "@")) or STREET_ADDRESS.search(text) or plate:
            words = [word for word in words if any(char.isalnum() for char in word[0])]
            left = min(word[1] for word in words)
            top = min(word[2] for word in words)
            box = BoundingBox(
                x=left,
                y=top,
                width=max(word[3] for word in words) - left,
                height=max(word[4] for word in words) - top,
            )
            regions.append(
                TextRegion(box, min(word[5] for word in words) / 100, "PLATE" if plate else "TEXT")
            )
    return tuple(regions)
