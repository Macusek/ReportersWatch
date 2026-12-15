import shutil
from uuid import uuid4

import av
import cv2
import numpy as np
import pytest

from media_core.detectors import YuNetFaceDetector
from media_core.local_ocr import text_regions
from media_core.models import BoundingBox, Detection, Frame, ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor
from media_core.tracking import RecoveringFaceTracker, RecoveringTextTracker
from media_core.video import static_background


def observation(kind, box, now, score=0.94):
    return Detection(
        kind=kind,
        bbox=BoundingBox(x=box[0], y=box[1], width=box[2], height=box[3]),
        confidence=score,
        start_ms=now,
        end_ms=now + 1,
    )


def test_text_and_plate_never_recover_each_others_track():
    tracker = RecoveringTextTracker()
    pixels = np.full((120, 320, 3), 150, np.uint8)

    def update(now, kind, score=0.9):
        return tracker.update((observation(kind, (40, 50, 80, 18), now, score),), now, pixels)

    (original,), protected = update(0, "TEXT")
    assert not protected
    assert tracker.update((), 53, pixels)[1]
    (plate,), protected = update(119, "PLATE")
    assert protected and plate.track_id != original.track_id
    _, protected = tracker.update(
        (
            observation("TEXT", (40, 50, 80, 18), 181, 0.3),
            observation("PLATE", (40, 50, 80, 18), 181),
        ),
        181,
        pixels,
    )
    assert protected
    for now, expected in ((216, True), (357, False)):
        rows, protected = tracker.update(
            (
                observation("TEXT", (40, 50, 80, 18), now),
                observation("PLATE", (40, 50, 80, 18), now),
            ),
            now,
            pixels,
        )
        assert protected == expected
        assert {row.track_id for row in rows} == {original.track_id, plate.track_id}


def test_only_confirmed_outward_track_can_release_and_keeps_boundary_guard():
    pixels = np.full((120, 320, 3), 140, np.uint8)
    tracker = RecoveringFaceTracker()
    for now, left, width in ((0, 12, 55), (100, 4, 53), (200, 1, 49), (300, 0, 41)):
        _, protected = tracker.update(
            (
                observation("FACE", (left, 22, width, 54), now),
                observation("FACE", (180, 51, 40, 55), now),
            ),
            now,
            pixels,
        )
        assert not protected
    assert tracker.update((observation("FACE", (180, 51, 40, 55), 400),), 400, pixels)[1]
    assert not tracker.update((observation("FACE", (180, 51, 40, 55), 500),), 500, pixels)[1]
    (guard,) = tracker.exit_guards()
    assert guard.x == 0 and guard.width >= 41 and guard.y <= 22
    assert tracker.update((), 600, pixels)[1]


def test_face_recovery_keeps_consistent_earlier_views_without_matching_an_unrelated_face():
    tracker = RecoveringFaceTracker()
    face = (80, 60, 90, 90)

    def update(now, shade, detected=True):
        pixels = np.full((220, 320, 3), 140, np.uint8)
        pixels[60:150, 80:170] = shade
        rows = (observation("FACE", face, now),) if detected else ()
        return tracker.update(rows, now, pixels, edge_candidates=())

    initial, _ = update(0, 40)
    assert not update(100, 72)[1]
    assert update(200, 150, detected=False)[1]
    assert update(350, 240)[1]
    _, uncertain = update(420, 40)
    assert uncertain
    recovered, uncertain = update(510, 40)
    assert not uncertain
    assert recovered[0].track_id == initial[0].track_id


def test_static_background_publishes_only_previous_masked_pixels():
    safe = np.full((128, 160, 3), 200, np.uint8)
    safe[32:64, 32:64] = 0
    current = safe.copy()
    current[:16] = 205  # Small differences must still render the older, masked pixels.
    current[32:64, 32:64] = 215
    current[80:96, 96:112] = 95
    output = static_background(current, safe)
    assert output is not None
    assert np.all((output == 0) | (output == safe))
    assert output[32:64, 32:64].max() == 0
    assert output[80:96, 96:112].max() == 0
    assert output[112:, :16].min() == 200
    assert static_background(np.full_like(safe, 40), safe) is None


def test_missing_boundary_face_is_rechecked_in_a_padded_view(tmp_path):
    class Model:
        width = 0

        def setInputSize(self, size):
            self.width = size[0]

        def detect(self, image):
            if self.width == 320:
                return 0, None
            row = [20, 25, 55, 55, *([0] * 10), 0.88]
            return 1, np.array([row], dtype=np.float32)

    detector = YuNetFaceDetector(tmp_path / "unused.onnx")
    detector._model = Model()
    frame = Frame(index=0, timestamp_ms=0, width=320, height=240, data=bytes(320 * 240 * 3))
    bounds = BoundingBox(x=0, y=80, width=50, height=55)
    detections, weaker = detector.detect_with_edge_evidence(frame, (bounds,))
    assert not weaker
    assert len(detections) == 1
    assert detections[0].bbox == bounds


@pytest.mark.parametrize("moving_pixels", [True, False])
def test_edge_evidence_requires_a_real_outward_motion(moving_pixels):
    tracker = RecoveringFaceTracker()
    rng = np.random.default_rng(4501)
    patch = cv2.GaussianBlur(rng.integers(30, 240, (90, 100), dtype=np.uint8), (3, 3), 0)
    untouched = observation("FACE", (220, 100, 40, 50), 0)

    def frame(y):
        image = np.full((220, 320, 3), 125, np.uint8)
        if y > -len(patch):
            top = max(0, y)
            image[top : y + len(patch), 45:145] = patch[top - y :, :, None]
        return image

    initial = observation("FACE", (45, 16, 100, 90), 0)
    assert not tracker.update((initial, untouched), 0, frame(16), edge_candidates=())[1]
    for now, y in ((100, -5), (180, -22), (245, -40), (319, -61)):
        clipped = observation("FACE", (45, 0, 100, 90 + y), now, 0.53)
        assert tracker.update(
            (untouched,),
            now,
            frame(y if moving_pixels else 16),
            edge_candidates=(clipped,),
        )[1]
    assert tracker.update((untouched,), 790, frame(-90), edge_candidates=())[1]
    _, uncertain = tracker.update((untouched,), 840, frame(-90), edge_candidates=())
    assert uncertain is not moving_pixels
    if moving_pixels:
        (guard,) = tracker.exit_guards()
        assert guard.y == 0 and guard.height >= 106
        assert guard.x <= 45 and guard.x + guard.width >= 145
    else:
        assert tracker.exit_guards() == ()


def test_plate_recovery_corroborates_variable_ocr_bounds_with_local_pixels():
    tracker = RecoveringTextTracker()
    pixels = np.full((220, 320, 3), 140, np.uint8)
    pixels[89:116, 50:128] = 235
    wide = (39, 67, 102, 80)
    tight = (47, 86, 87, 30)
    (before,), protected = tracker.update((observation("PLATE", wide, 0),), 0, pixels)
    assert not protected
    assert tracker.update((), 41, pixels)[1]
    after, protected = tracker.update((observation("PLATE", tight, 92, 0.58),), 92, pixels)
    assert protected
    assert after[0].track_id == before.track_id
    after, protected = tracker.update((observation("PLATE", wide, 211, 0.58),), 211, pixels)
    assert not protected
    assert after[0].track_id == before.track_id
    assert tracker.update((), 270, pixels)[1]
    changed = np.full_like(pixels, 20)
    assert tracker.update((observation("PLATE", tight, 320, 0.58),), 320, changed)[1]


def test_ocr_no_plain_digits_or_prose_mislabeled_as_registration():
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext"
    lines = [
        "5\t1\t1\t1\t1\t10\t20\t30\t16\t80\t/Wx",
        "5\t1\t1\t1\t1\t45\t20\t80\t16\t99\t12345",
        "5\t1\t1\t1\t1\t130\t20\t5\t16\t90\t|",
        "5\t1\t1\t1\t2\t10\t45\t65\t16\t90\t12345",
        "5\t1\t1\t1\t3\t10\t55\t65\t16\t90\tON AIR",
        "5\t1\t1\t1\t4\t10\t66\t165\t16\t90\tdemo©example.invalid",
        "5\t1\t1\t1\t5\t10\t90\t165\t16\t90\tul. Fikcyjna 42",
    ]
    assert [
        (r.kind, r.box.width) for r in text_regions("\n".join([header, *lines]), 1280, 720)
    ] == [("PLATE", 115), ("TEXT", 165), ("TEXT", 165)]


class MarkedAdapter:
    supports_track_recovery = True

    def __init__(self, kind, gaps):
        self.kind, self.gaps = kind, gaps

    def detect(self, frame):
        if frame.index in self.gaps:
            return ()
        box = (100, 100, 70, 70) if self.kind == "FACE" else (500, 300, 240, 40)
        return (observation(self.kind, box, frame.timestamp_ms),)


@pytest.mark.parametrize("with_faces", [False, True])
def test_local_ocr_recovery_removes_only_its_own_latch(tmp_path, monkeypatch, with_faces):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg/FFprobe required")
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda _: True)
    source = tmp_path / "source.mp4"
    source_frame = np.full((720, 1280, 3), 235, np.uint8)
    with av.open(str(source), "w") as movie:
        stream = movie.add_stream("libx264", rate=10, options={"preset": "ultrafast"})
        stream.width, stream.height, stream.pix_fmt = 1280, 720, "yuv420p"
        for _ in range(10):
            for packet in stream.encode(av.VideoFrame.from_ndarray(source_frame, format="bgr24")):
                movie.mux(packet)
        for packet in stream.encode():
            movie.mux(packet)
    result = OfflineMediaProcessor(
        face_detector=MarkedAdapter("FACE", {6}),
        ocr_adapter=MarkedAdapter("TEXT", {2}),
        fixture_dir=tmp_path,
    ).process(
        ProcessingRequest(
            job_id=uuid4(),
            source=source,
            output_dir=tmp_path,
            face_enabled=with_faces,
            text_enabled=True,
            voice_enabled=False,
            audio_pii_enabled=False,
        )
    )
    assert result.status == "IN_REVIEW", result.reason
    expected = [2, 3, 6, 7] if with_faces else [2, 3]
    assert [
        event.start_ms // 100 for event in result.review.events if event.is_fail_safe
    ] == expected
    with av.open(str(result.output_path)) as media:
        for i, frame in enumerate(media.decode(video=0)):
            pixels = frame.to_ndarray(format="gray")
            assert (int(pixels.max()) <= 3) == (i in expected)
            assert int(pixels[304:335, 505:730].max()) <= 3
            if with_faces:
                assert int(pixels[108:163, 108:163].max()) <= 3
