import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from media_core.fixtures import matching_fixture
from media_core.models import ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor, is_tmpfs

ROOT = Path(__file__).resolve().parents[2]
CANONICAL = ROOT / "demo_data/offline-demo.mp4"


@pytest.fixture(scope="module")
def binary():
    binary = os.environ.get("RW_FFMPEG", "ffmpeg")
    if not shutil.which(binary) or not shutil.which(os.environ.get("RW_FFPROBE", "ffprobe")):
        pytest.skip("Real local FFmpeg/FFprobe required")
    return binary


def run_decode(binary, path, options):
    return subprocess.run(
        [binary, "-nostdin", "-v", "error", "-i", str(path), *options],
        check=True,
        timeout=30,
        capture_output=True,
    ).stdout


def image(binary, path, *, seconds=0):
    return np.frombuffer(
        run_decode(
            binary,
            path,
            ["-ss", str(seconds), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        ),
        dtype=np.uint8,
    ).reshape((720, 1280, 3))


def audio(binary, path):
    return np.frombuffer(
        run_decode(binary, path, ["-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]),
        dtype="<i2",
    ).astype(np.float64)


def rms(samples):
    return float(np.sqrt(np.mean(samples**2)))


def peak(samples):
    amplitudes = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    return float(np.fft.rfftfreq(len(samples), 1 / 16000)[np.argmax(amplitudes)])


@pytest.fixture(scope="module")
def processed(binary, tmp_path_factory):
    directory = tmp_path_factory.mktemp("canonical-pipeline")
    request = ProcessingRequest(job_id=uuid4(), source=CANONICAL, output_dir=directory)
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(request)
    assert result.status == "IN_REVIEW", result.reason
    return request, result


def test_canonical_is_sha_bound_not_filename(tmp_path):
    renamed = tmp_path / "arbitrary-file.bin"
    shutil.copyfile(CANONICAL, renamed)
    assert matching_fixture(renamed, ROOT / "demo_data") is not None
    renamed.write_bytes(renamed.read_bytes() + b"not-the-canonical-content")
    assert matching_fixture(renamed, ROOT / "demo_data") is None
    manifest = json.loads((ROOT / "demo_data/offline-demo.json").read_text())
    assert hashlib.sha256(CANONICAL.read_bytes()).hexdigest() == manifest["sha256"]


def test_actual_video_masks_follow_motion_with_margin_and_no_source_passthrough(binary, processed):
    _, result = processed
    assert result.output_path != CANONICAL
    assert result.output_path.read_bytes() != CANONICAL.read_bytes()
    assert result.review.duration_ms == 3000
    assert len(result.review.events) == 38
    for seconds, frame_index in [(0, 0), (2, 12)]:
        original, output = (
            image(binary, CANONICAL, seconds=seconds),
            image(binary, result.output_path, seconds=seconds),
        )
        x = 140 + frame_index * 6
        assert float(original[200:380, x + 20 : x + 160].mean()) > 60
        assert float(output[200:380, x + 20 : x + 160].mean()) < 2
        assert float(output[435:475, 650:1100].mean()) < 2
        # Margin beyond the original annotated face is also black, with codec tolerance.
        assert float(output[180:390, x - 8 : x - 2].mean()) < 3


def test_actual_audio_pii_silence_pitch_change_and_duration(binary, processed):
    _, result = processed
    original, output = audio(binary, CANONICAL), audio(binary, result.output_path)
    assert abs(len(output) - len(original)) <= 160
    assert rms(original[18000:25000]) > 4000
    assert rms(output[18000:25000]) < 3
    assert rms(output[4000:10000]) > 2000
    original_peak, shifted_peak = peak(original[4000:12000]), peak(output[4000:12000])
    assert 435 <= original_peak <= 445
    assert 510 <= shifted_peak <= 540
    assert shifted_peak - original_peak > 60


def test_review_has_explicit_placeholders_no_transcript_and_stable_ids(processed):
    _, result = processed
    report = result.review
    assert "demo@example.invalid" not in report.model_dump_json()
    assert all(event.confidence is None for event in report.events)
    assert len({event.id for event in report.events}) == 38
    assert {event.kind for event in report.events} == {"FACE", "TEXT", "AUDIO_PII", "VOICE"}
    assert all(
        event.is_placeholder
        for event in report.events
        if event.kind in ("FACE", "TEXT", "AUDIO_PII")
    )
    assert any(adapter.is_placeholder for adapter in report.adapters)
    assert "manual" in report.warning and "No approval/export" in report.warning


def test_policy_flags_respected_without_ocr_asr_events(binary, tmp_path):
    request = ProcessingRequest(
        job_id=uuid4(),
        source=CANONICAL,
        output_dir=tmp_path,
        text_enabled=False,
        voice_enabled=False,
        audio_pii_enabled=False,
    )
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(request)
    assert result.status == "IN_REVIEW", result.reason
    assert {event.kind for event in result.review.events} == {"FACE"}
    output = image(binary, result.output_path)
    assert float(output[435:475, 650:1100].mean()) > 50
    assert rms(audio(binary, result.output_path)[18000:25000]) > 4000


def test_altered_canonical_unknown_ocr_blocks_even_with_diagnostic_disk_override(binary, tmp_path):
    path = tmp_path / "offline-demo.mp4"
    path.write_bytes(CANONICAL.read_bytes() + b"different-sha256")
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(
        ProcessingRequest(job_id=uuid4(), source=path, output_dir=tmp_path)
    )
    assert result.status == "SAFE_BLOCKED"
    assert result.output_path is None and result.review is None
    assert "OCR_ADAPTER_UNAVAILABLE" in result.reason
    assert list(tmp_path.iterdir()) == [path]


def test_disk_output_rejected_by_default(binary, tmp_path, monkeypatch):
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda directory: False)
    result = OfflineMediaProcessor().process(
        ProcessingRequest(job_id=uuid4(), source=CANONICAL, output_dir=tmp_path)
    )
    assert result.status == "SAFE_BLOCKED"
    assert result.output_path is None
    assert not list(tmp_path.iterdir())


def test_no_effective_policy_blocks_without_output(tmp_path):
    result = OfflineMediaProcessor().process(
        ProcessingRequest(
            job_id=uuid4(),
            source=CANONICAL,
            output_dir=tmp_path,
            face_enabled=False,
            text_enabled=False,
            voice_enabled=False,
            audio_pii_enabled=False,
        )
    )
    assert result.status == "SAFE_BLOCKED" and result.output_path is None
    assert not list(tmp_path.iterdir())


def test_unknown_face_only_source_on_disk_is_not_allowed_by_diagnostic_switch(
    binary, tmp_path, monkeypatch
):
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda directory: False)
    request = ProcessingRequest(
        job_id=uuid4(),
        source=ROOT / "demo_data/synthetic.mp4",
        output_dir=tmp_path,
        text_enabled=False,
        voice_enabled=False,
        audio_pii_enabled=False,
    )
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(request)
    assert result.status == "SAFE_BLOCKED" and result.output_path is None
    assert result.reason == "CONTROLLED_TMPFS_SOURCE_REQUIRED"
    assert not list(tmp_path.iterdir())


def test_non_increasing_frame_pts_are_blocked():
    from fractions import Fraction

    import av

    from media_core.probe import MediaError
    from media_core.video import frame_intervals

    first, duplicate = av.VideoFrame(16, 16), av.VideoFrame(16, 16)
    for frame in (first, duplicate):
        frame.pts = 3
        frame.time_base = Fraction(1, 25)
    with pytest.raises(MediaError, match="Non-increasing"):
        list(frame_intervals(iter([first, duplicate]), Fraction(0), None))


def test_missing_adapter_has_no_result_path(binary, tmp_path, monkeypatch):
    from media_core.probe import MediaDependencyUnavailable

    def missing(*args, **kwargs):
        raise MediaDependencyUnavailable("Missing binary must not expose private paths")

    monkeypatch.setattr("media_core.pipeline.probe", missing)
    result = OfflineMediaProcessor().process(
        ProcessingRequest(job_id=uuid4(), source=CANONICAL, output_dir=tmp_path)
    )
    assert result.status == "SAFE_BLOCKED" and result.output_path is None
    assert result.reason == "REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE"
    assert not list(tmp_path.iterdir())


def test_real_haar_uncertainty_never_leaves_original_frame(binary, tmp_path, monkeypatch):
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda directory: True)
    # No manifest directory means this is an ordinary file and uses actual local Haar.
    processor = OfflineMediaProcessor(fixture_dir=tmp_path)
    request = ProcessingRequest(
        job_id=uuid4(),
        source=ROOT / "demo_data/synthetic.mp4",
        output_dir=tmp_path,
        text_enabled=False,
        voice_enabled=False,
        audio_pii_enabled=False,
    )
    result = processor.process(request)
    assert result.status == "IN_REVIEW", result.reason
    assert float(image(binary, result.output_path).max()) <= 2
    assert all(event.bbox.width == 1280 for event in result.review.events)
    assert all(not event.is_placeholder for event in result.review.events)


def test_failure_cleans_partial_output_and_intermediates(binary, tmp_path, monkeypatch):
    request = ProcessingRequest(job_id=uuid4(), source=CANONICAL, output_dir=tmp_path)
    output = tmp_path / f"draft-{request.job_id}.mp4"

    def fail_with_partial(*args, **kwargs):
        output.write_bytes(b"not a valid result")
        raise RuntimeError("Private adapter detail must not be logged or returned")

    monkeypatch.setattr(OfflineMediaProcessor, "_video", staticmethod(fail_with_partial))
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(request)
    assert result.status == "FAILED" and result.output_path is None and result.review is None
    assert "Private" not in result.model_dump_json()
    assert not list(tmp_path.iterdir())


def test_frame_budget_blocks_without_partial_artifacts(binary, tmp_path, monkeypatch):
    monkeypatch.setattr("media_core.pipeline.MAX_RAW_BYTES", 1024)
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(
        ProcessingRequest(job_id=uuid4(), source=CANONICAL, output_dir=tmp_path)
    )
    assert result.status == "SAFE_BLOCKED" and result.output_path is None
    assert not list(tmp_path.iterdir())


def test_tmpfs_detection_is_fail_closed_for_ordinary_directory(tmp_path):
    if os.name == "nt":
        assert not is_tmpfs(tmp_path)
    elif Path("/dev/shm").is_dir():
        assert is_tmpfs(Path("/dev/shm"))
