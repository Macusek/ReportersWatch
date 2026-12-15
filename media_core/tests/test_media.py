import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from media_core.models import AudioSegment, MediaMetadata, ProcessingRequest, ProcessingResult
from media_core.probe import MediaError, local_file, preview, probe, run_binary, validate_input
from media_core.protocols import DemoMediaProcessor


def metadata(**overrides):
    return MediaMetadata(
        **(
            {
                "container": "mov,mp4,m4a,3gp,3g2,mj2",
                "duration_ms": 2000,
                "video_codec": "h264",
                "audio_codec": "aac",
                "width": 1280,
                "height": 720,
            }
            | overrides
        )
    )


def test_demo_processor_never_returns_original():
    result = DemoMediaProcessor().process(
        ProcessingRequest(job_id=uuid4(), source=Path("secret.mp4"))
    )
    assert result.status == "SAFE_BLOCKED"
    assert result.output_path is None
    assert result.demo


def test_blocked_result_cannot_expose_file():
    with pytest.raises(ValidationError):
        ProcessingResult(
            job_id=uuid4(), status="SAFE_BLOCKED", output_path="original.mp4", reason="x"
        )


def test_uncertain_audio_and_excluded_payload():
    segment = AudioSegment(start_ms=0, end_ms=20, sample_rate=16000, channels=1, pcm=b"private")
    assert segment.speaker == "UNCERTAIN"
    assert "pcm" not in segment.model_dump()
    assert "private" not in repr(segment)
    with pytest.raises(ValidationError):
        AudioSegment(start_ms=20, end_ms=10, sample_rate=16000, channels=1)


@pytest.mark.parametrize(
    "changes",
    [
        {"duration_ms": 1_800_001},
        {"width": 640},
        {"width": 3840, "height": 2161},
        {"width": 2161, "height": 3840},
        {"width": 2160, "height": 3841},
        {"video_codec": "mpeg4"},
        {"audio_codec": "pcm_s16le"},
        {"container": "matroska"},
    ],
)
def test_reject_outside_profile(changes):
    with pytest.raises(MediaError):
        validate_input(metadata(**changes))


def test_profile_limits_and_mp3():
    validate_input(metadata(duration_ms=1_800_000, width=3840, height=2160, video_codec="hevc"))
    validate_input(metadata(width=720, height=1280))
    validate_input(MediaMetadata(container="mp3", duration_ms=1000, audio_codec="mp3"))


def test_remote_and_directory_rejected(tmp_path):
    for value in ("https://example.invalid/a.mp4", "rtsp://localhost/a", "//server/share/a.mp4"):
        with pytest.raises(MediaError):
            local_file(Path(value))
    with pytest.raises(MediaError):
        local_file(tmp_path)


def test_probe_uses_content_and_restricted_protocol(tmp_path, monkeypatch):
    path = tmp_path / "looks-like-a-movie.txt"
    path.write_bytes(b"synthetic")
    calls = []

    def command(args, **kwargs):
        calls.append(args)
        return json.dumps(
            {
                "format": {"format_name": "mp3", "duration": "1.2"},
                "streams": [{"codec_type": "audio", "codec_name": "mp3"}],
            }
        )

    monkeypatch.setattr("media_core.probe.run_binary", command)
    result = probe(path)
    validate_input(result)
    assert result.duration_ms == 1200
    assert calls[0][calls[0].index("-protocol_whitelist") + 1] == "file"


@pytest.mark.parametrize("raw", ["{}", "not json", '{"format":{"duration":"NaN"}}'])
def test_bad_metadata_is_sanitized(tmp_path, monkeypatch, raw):
    path = tmp_path / "a"
    path.touch()
    monkeypatch.setattr("media_core.probe.run_binary", lambda *a, **k: raw)
    with pytest.raises(MediaError, match="Invalid FFprobe"):
        probe(path)


@pytest.mark.parametrize(
    "failure",
    [
        FileNotFoundError(),
        subprocess.TimeoutExpired("x", 1),
        subprocess.CalledProcessError(1, "x", stderr="SECRET"),
    ],
)
def test_subprocess_failures_hide_stderr(monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(MediaError) as err:
        run_binary(["missing"])
    assert "SECRET" not in str(err.value)


def test_real_fixture_probe_and_preview(tmp_path):
    import os

    binary = os.environ.get("RW_FFPROBE", "ffprobe")
    if not shutil.which(binary):
        pytest.skip("FFprobe unavailable; no fabricated metadata")
    root = Path(__file__).resolve().parents[2] / "demo_data"
    for extension in ("mp4", "mov", "mp3"):
        source = root / f"synthetic.{extension}"
        assert source.exists(), "Run demo_data/generate.py before integration test"
        result = probe(source)
        validate_input(result)
        assert result.duration_ms > 0
        if extension != "mp3":
            assert (result.width, result.height, result.video_codec) == (1280, 720, "h264")
        destination = tmp_path / (f"{extension}.wav" if extension == "mp3" else f"{extension}.png")
        preview(source, destination)
        assert destination.stat().st_size > 0
