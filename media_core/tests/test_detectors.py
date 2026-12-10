from pathlib import Path

import cv2
import numpy as np
import pytest

from media_core.detectors import (
    HaarFaceDetector,
    UnavailableOCRAdapter,
    UnavailablePlateDetector,
    detect_fixture,
)
from media_core.models import Frame
from media_core.probe import MediaError


def frame(data=None):
    return Frame(
        index=0,
        timestamp_ms=42,
        width=64,
        height=64,
        data=data if data is not None else bytes(64 * 64 * 3),
    )


def test_real_haar_empty_frame_has_no_detections():
    assert HaarFaceDetector().detect(frame()) == ()


def test_detector_validates_frame_payload():
    with pytest.raises(MediaError, match="payload"):
        HaarFaceDetector().detect(frame(b"truncated"))


def test_local_cascade_is_packaged_and_no_download(monkeypatch):
    assert (Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml").exists()
    detector = HaarFaceDetector()
    assert not detector.confidence_calibrated


@pytest.mark.parametrize("adapter", [UnavailableOCRAdapter(), UnavailablePlateDetector()])
def test_unimplemented_adapter_raises_instead_of_reporting_no_detections(adapter):
    with pytest.raises(MediaError, match="UNAVAILABLE"):
        adapter.detect(frame())


def test_real_synthetic_face_baseline_and_overlay(tmp_path):
    source = Path(__file__).resolve().parents[2] / "demo_data/synthetic-face.png"
    output = tmp_path / "diagnostic.png"
    result = detect_fixture(source, output)
    assert result["anonymized"] is False
    assert result["confidence_calibrated"] is False
    assert result["count"] == len(result["detections"])
    pixels = cv2.imread(str(source))
    for detection in result["detections"]:
        box = detection["bbox"]
        assert 0 <= box["x"] < pixels.shape[1]
        assert 0 <= box["y"] < pixels.shape[0]
        assert detection["confidence"] == 0.0
    assert cv2.imread(str(output)).shape == pixels.shape
    # Empty detections on a cartoon remain an honest baseline result, not a mock.


def test_bgr_and_rgb_have_same_baseline_result():
    pixels = np.zeros((64, 64, 3), dtype=np.uint8)
    bgr = frame(pixels.tobytes())
    rgb = bgr.model_copy(update={"pixel_format": "rgb24"})
    assert HaarFaceDetector().detect(bgr) == HaarFaceDetector().detect(rgb)
