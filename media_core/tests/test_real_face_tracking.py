"""Opt-in pixel comparisons on locally generated and licensed face sequences."""

import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import av
import cv2
import numpy as np
import pytest

from media_core.detectors import HaarFaceDetector, YuNetFaceDetector
from media_core.diagnostics import MediaErrorCode
from media_core.models import BoundingBox, Detection, Frame, ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor

pytestmark = pytest.mark.skipif(
    os.environ.get("RW_TEST_YUNET") is None, reason="Opt-in: use pinned local model and Linux tmpfs"
)
SIZE = (1280, 720)


@pytest.fixture(scope="module")
def yunet_path():
    return Path(os.environ["RW_TEST_YUNET"])


def encode(path, frames):
    with av.open(str(path), "w") as movie:
        stream = movie.add_stream("libx264", rate=10, options={"preset": "ultrafast", "crf": "0"})
        stream.width, stream.height = SIZE
        stream.pix_fmt = "yuv420p"
        stream.codec_context.thread_count = 1
        for pixels in frames:
            for packet in stream.encode(av.VideoFrame.from_ndarray(pixels, format="bgr24")):
                movie.mux(packet)
        for packet in stream.encode():
            movie.mux(packet)


def frames(path, format="gray"):
    with av.open(str(path)) as movie:
        for frame in movie.decode(video=0):
            yield frame.to_ndarray(format=format)


def process(directory, source, detector):
    return OfflineMediaProcessor(face_detector=detector, fixture_dir=directory).process(
        ProcessingRequest(
            job_id=uuid4(),
            source=source,
            output_dir=directory,
            text_enabled=False,
            voice_enabled=False,
            audio_pii_enabled=False,
            reporter_profile_id="demo-reporter",
        )
    )


def full_frames(path):
    return [index for index, frame in enumerate(frames(path)) if int(frame.max()) <= 3]


class ControlledGaps:
    has_detector_scores = True

    def __init__(self, recover: bool, gaps=(3,)):
        self.supports_track_recovery = recover
        self.gaps = gaps

    def detect(self, frame):
        return (
            ()
            if frame.index in self.gaps
            else (
                Detection(
                    kind="FACE",
                    start_ms=frame.timestamp_ms,
                    end_ms=frame.timestamp_ms + 1,
                    confidence=0.93,
                    bbox=BoundingBox(x=100, y=100, width=70, height=70),
                ),
            )
        )


def test_22_frame_old_latch_and_controlled_recovery(tmp_path):
    original = tmp_path / "marked-gap.mp4"
    pixels = np.full((720, 1280, 3), 255, np.uint8)
    encode(original, (pixels for _ in range(22)))
    before = process(tmp_path, original, ControlledGaps(False))
    after = process(tmp_path, original, ControlledGaps(True))
    assert before.status == after.status == "IN_REVIEW"
    assert full_frames(before.output_path) == list(range(3, 22))
    assert full_frames(after.output_path) == [3, 4]
    assert [
        (event.start_ms, event.end_ms) for event in after.review.events if event.is_fail_safe
    ] == [(300, 400), (400, 500)]
    assert {event.track_id for event in after.review.events if not event.is_fail_safe} == {
        "face-0001"
    }
    for frame in frames(after.output_path):
        assert int(frame[105:165, 105:165].max()) <= 3


def test_fragmented_fail_safe_intervals_stay_precise_after_review_limit(tmp_path, monkeypatch):
    monkeypatch.setattr("media_core.pipeline.MAX_EVENTS", 2)
    original = tmp_path / "marked-two-gaps.mp4"
    pixels = np.full((720, 1280, 3), 255, np.uint8)
    encode(original, (pixels for _ in range(13)))
    result = process(tmp_path, original, ControlledGaps(True, (3, 9)))
    assert result.status == "IN_REVIEW"
    assert full_frames(result.output_path) == [3, 4, 9, 10]
    assert [
        (event.start_ms, event.end_ms) for event in result.review.events if event.is_fail_safe
    ] == [(300, 500), (900, 1100)]


def moving_scene(portrait, annotated):
    patch = portrait[42:208, 155:299]
    # Hand-marked visible inner face in crop coordinates, independent of the detector.
    corners = np.float32([[[48, 47], [90, 47], [90, 102], [48, 102]]])
    for index in range(24):
        canvas = np.full((720, 1280, 3), 230, np.uint8)
        positions = []
        if 1 <= index < 21 and index != 5:
            positions.append(
                (72 + 7 * index if index < 12 else 156 - (index - 12) * 28, 210, index)
            )
        if 3 <= index < 21:
            positions.append((740 - 4 * index, 415, -index))
        regions = []
        for x, y, angle in positions:
            warp = cv2.getRotationMatrix2D((72, 83), angle, 1)
            image = cv2.warpAffine(patch, warp, (144, 166), borderValue=(230, 230, 230))
            if index == 9 and angle > 0:
                image[108:] = 230  # Partial occlusion below the manually marked eyes and cheeks.
            left, right = max(0, x), min(1280, x + 144)
            if left < right:
                canvas[y : y + 166, left:right] = image[:, left - x : right - x]
            annotation = cv2.transform(corners, warp)[0]
            ax = max(0, x + int(annotation[:, 0].min()))
            bx = min(1280, x + int(annotation[:, 0].max()))
            if bx > ax:
                regions.append(
                    (ax, y + int(annotation[:, 1].min()), bx, y + int(annotation[:, 1].max()))
                )
        annotated.append(regions)
        yield canvas


def metrics(source, draft, detector, annotated):
    counts = {
        "local": 0,
        "full": 0,
        "exposed": 0,
        "raw_matched": 0,
        "raw_missed": 0,
        "empty_full": 0,
        "extra_boxes": 0,
    }
    for index, (original, output, labels) in enumerate(
        zip(frames(source, "bgr24"), frames(draft.output_path), annotated, strict=True)
    ):
        height, width = original.shape[:2]
        rows = detector.detect(
            Frame(
                index=index,
                timestamp_ms=index * 100,
                width=width,
                height=height,
                pixel_format="bgr24",
                data=original.tobytes(),
            )
        )
        matched = set()
        for x, y, right, bottom in labels:
            cx, cy = (x + right) / 2, (y + bottom) / 2
            found = [
                i
                for i, face in enumerate(rows)
                if face.bbox.x <= cx < face.bbox.x + face.bbox.width
                and face.bbox.y <= cy < face.bbox.y + face.bbox.height
            ]
            counts["raw_matched" if found else "raw_missed"] += 1
            matched.update(found)
            counts["exposed"] += int(np.mean(output[y:bottom, x:right] > 16) > 0.02)
        counts["extra_boxes"] += len(rows) - len(matched)
        if int(output.max()) <= 3:
            counts["full"] += 1
            counts["empty_full"] += not labels
        else:
            counts["local"] += 1
    return counts


def test_real_yunet_compared_with_haar_on_annotated_motion(tmp_path, yunet_path):
    source = tmp_path / "moving.mp4"
    portrait = cv2.imread(os.environ["RW_TEST_PORTRAIT"])
    assert portrait is not None
    annotated = []
    encode(source, moving_scene(portrait, annotated))
    reports = {}
    for name, detector in [("haar", HaarFaceDetector()), ("yunet", YuNetFaceDetector(yunet_path))]:
        draft = process(tmp_path, source, detector)
        assert draft.status == "IN_REVIEW", draft.reason
        reports[name] = metrics(source, draft, detector, annotated)
        if name == "yunet":
            events = [event for event in draft.review.events if not event.is_fail_safe]
            assert all(event.confidence >= 0.6 and event.track_id for event in events)
            assert len({event.track_id for event in events if event.start_ms == 400}) == 2
            assert any(event.start_ms == 500 for event in draft.review.events if event.is_fail_safe)
            assert any(event.start_ms < 1500 for event in events if event.start_ms > 600)
            assert all(not adapter.is_placeholder for adapter in draft.review.adapters)
            assert "fixture-manual-reporter" not in draft.review.model_dump_json()
    print("RW04_FACE_COUNTS", json.dumps(reports, sort_keys=True))
    assert reports["yunet"]["exposed"] == 0
    assert reports["yunet"]["local"] > reports["haar"]["local"]
    assert reports["yunet"]["raw_matched"] > 20


@pytest.mark.parametrize("corrupt", [False, True])
def test_unavailable_model_blocks_and_leaves_no_draft(tmp_path, corrupt):
    path = tmp_path / "local.onnx"
    if corrupt:
        path.write_bytes(b"invalid model")
    source = tmp_path / "blank.mp4"
    encode(source, [np.full((720, 1280, 3), 230, np.uint8)])
    result = process(tmp_path, source, YuNetFaceDetector(path))
    assert result.status == "SAFE_BLOCKED"
    assert result.error_code == MediaErrorCode.REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE
    assert result.output_path is None
    assert not list(tmp_path.glob("draft-*"))


def test_real_model_with_no_faces_keeps_full_protection(tmp_path, yunet_path):
    source = tmp_path / "blank.mp4"
    encode(source, (np.full((720, 1280, 3), 230, np.uint8) for _ in range(3)))
    result = process(tmp_path, source, YuNetFaceDetector(yunet_path))
    assert result.status == "IN_REVIEW"
    assert full_frames(result.output_path) == [0, 1, 2]
    assert all(event.is_fail_safe for event in result.review.events)


def test_public_camera_footage_with_head_motion(tmp_path, yunet_path):
    input_video = os.environ.get("RW_TEST_NASA_VIDEO")
    if input_video is None:
        pytest.skip("Optional public NASA source")
    source = tmp_path / "moving-head.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            "24",
            "-t",
            "6",
            "-i",
            input_video,
            "-an",
            "-vf",
            "fps=10",
            "-c:v",
            "libx264",
            "-threads",
            "1",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    # Hand-marked inner face for the centered subject through the subtle yaw and tilt.
    labels = [[(575, 155, 695, 310)] for _ in range(60)]
    reports = {}
    for name, detector in [("haar", HaarFaceDetector()), ("yunet", YuNetFaceDetector(yunet_path))]:
        draft = process(tmp_path, source, detector)
        assert draft.status == "IN_REVIEW", draft.reason
        reports[name] = metrics(source, draft, detector, labels)
        if name == "yunet":
            assert {event.track_id for event in draft.review.events} == {"face-0001"}
    print("RW04_CAMERA_COUNTS", json.dumps(reports, sort_keys=True))
    assert reports["yunet"]["exposed"] == 0
    assert reports["yunet"]["local"] == 60
