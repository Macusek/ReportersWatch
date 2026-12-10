import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from media_core.probe import MediaError, validate_file

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def binaries():
    ffmpeg = os.environ.get("RW_FFMPEG", "ffmpeg")
    ffprobe = os.environ.get("RW_FFPROBE", "ffprobe")
    if not shutil.which(ffmpeg) or not shutil.which(ffprobe):
        pytest.skip("Real FFmpeg/FFprobe required, no fabricated integration results")
    return ffmpeg


@pytest.mark.parametrize("extension", ["mp4", "mov", "mp3"])
def test_real_validate_known_fixtures(binaries, extension, tmp_path):
    # Backend uses an opaque staging filename. Validation still uses original suffix.
    staged = tmp_path / "opaque-upload"
    shutil.copyfile(ROOT / "demo_data" / f"synthetic.{extension}", staged)
    result = validate_file(staged, f"source.{extension.upper()}")
    if extension == "mp3":
        # MP3 framing/encoder delay is included differently by FFprobe builds:
        # native Windows reports 1000ms; Debian reports 1080ms for this 1s tone.
        # This fixture-specific allowance does not alter the 30-minute validator.
        assert 1000 <= result.duration_ms <= 1150
    else:
        assert result.duration_ms == 2000
    assert result.audio_codec == ("mp3" if extension == "mp3" else "aac")


@pytest.mark.parametrize(
    "filename", ["video.exe", "video.mp4.exe", "../a.mp4", "a\\b.mp4", "a:1.mp4", ""]
)
def test_invalid_extension_or_filename_never_calls_probe(filename, monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Unsafe name should fail before subprocess")

    monkeypatch.setattr("media_core.probe.run_binary", forbidden)
    with pytest.raises(MediaError):
        validate_file(tmp_path / "opaque", filename)


@pytest.mark.parametrize("extension", ["mp4", "mov", "mp3"])
def test_forged_signature_never_calls_probe(extension, monkeypatch, tmp_path):
    path = tmp_path / "opaque"
    path.write_bytes(b"not a media file with a convincing filename")
    monkeypatch.setattr("media_core.probe.run_binary", lambda *a, **k: pytest.fail("probe called"))
    with pytest.raises(MediaError, match="signature"):
        validate_file(path, f"forged.{extension}")


@pytest.mark.parametrize("source,target", [("mp3", "mp4"), ("mp4", "mov"), ("mov", "mp4")])
def test_real_media_with_false_extension_rejected(binaries, source, target):
    with pytest.raises(MediaError):
        validate_file(ROOT / "demo_data" / f"synthetic.{source}", f"forged.{target}")


def test_header_only_truncated_media_rejected(binaries, tmp_path):
    path = tmp_path / "opaque"
    path.write_bytes((ROOT / "demo_data/synthetic.mp4").read_bytes()[:32])
    with pytest.raises(MediaError):
        validate_file(path, "broken.mp4")


def document(streams):
    return {"format": {"format_name": "mov,mp4", "duration": "2"}, "streams": streams}


VIDEO = {
    "index": 0,
    "codec_type": "video",
    "codec_name": "h264",
    "width": 1280,
    "height": 720,
    "duration": "2",
}
AUDIO = {"index": 1, "codec_type": "audio", "codec_name": "aac", "duration": "2"}


@pytest.mark.parametrize(
    "extra",
    [
        AUDIO | {"codec_name": "pcm_s16le"},
        VIDEO | {"width": 640},
        AUDIO | {"duration": "1800.001"},
        AUDIO | {"duration": "NaN"},
        {"codec_type": "subtitle", "codec_name": "mov_text"},
    ],
)
def test_every_stream_is_validated(monkeypatch, tmp_path, extra):
    path = tmp_path / "opaque"
    path.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 20)
    monkeypatch.setattr(
        "media_core.probe.run_binary", lambda *a, **k: json.dumps(document([VIDEO, AUDIO, extra]))
    )
    with pytest.raises(MediaError):
        validate_file(path, "a.mp4")


def test_initial_decode_is_required_for_all_tracks(monkeypatch, tmp_path):
    path = tmp_path / "opaque"
    path.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 20)
    calls = []

    def run(args):
        calls.append(args)
        if "-show_entries" in args:
            return json.dumps(document([VIDEO, AUDIO]))
        assert "0:v?" in args and "0:a?" in args
        assert "-xerror" in args and "empty_output+empty_output_stream" in args
        assert args[args.index("-protocol_whitelist") + 1] == "file"
        raise MediaError("Media command rejected the input")

    monkeypatch.setattr("media_core.probe.run_binary", run)
    with pytest.raises(MediaError):
        validate_file(path, "a.mp4")
    assert len(calls) == 2


def encode(binary, destination, input_args, output_args):
    subprocess.run(
        [binary, "-nostdin", "-v", "error", "-y", *input_args, *output_args, str(destination)],
        check=True,
        timeout=30,
        capture_output=True,
    )


def test_real_low_resolution_rejected(binaries, tmp_path):
    path = tmp_path / "low.mp4"
    encode(
        binaries,
        path,
        ["-f", "lavfi", "-i", "color=size=320x240:rate=1"],
        ["-t", "1", "-c:v", "libx264", "-preset", "ultrafast"],
    )
    with pytest.raises(MediaError, match="720p"):
        validate_file(path, "low.mp4")


def test_real_over_30_minutes_rejected(binaries, tmp_path):
    # Sparse solid frames make a real >30min timeline without 30min of computation.
    path = tmp_path / "long.mp4"
    encode(
        binaries,
        path,
        ["-f", "lavfi", "-i", "color=size=1280x720:rate=1/600"],
        ["-t", "2400", "-c:v", "libx264", "-preset", "ultrafast"],
    )
    with pytest.raises(MediaError, match="30 minutes|Duration"):
        validate_file(path, "long.mp4")


def test_real_invalid_second_audio_stream_rejected(binaries, tmp_path):
    path = tmp_path / "extra.mov"
    source = ROOT / "demo_data/synthetic.mov"
    encode(
        binaries,
        path,
        ["-i", str(source), "-f", "lavfi", "-i", "sine=frequency=880"],
        [
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-map",
            "1:a",
            "-t",
            "1",
            "-c:v",
            "copy",
            "-c:a:0",
            "aac",
            "-c:a:1",
            "pcm_s16le",
        ],
    )
    with pytest.raises(MediaError, match="audio codec"):
        validate_file(path, "extra.mov")


def test_real_h265_decode_is_supported(binaries, tmp_path):
    path = tmp_path / "hevc.mp4"
    encode(
        binaries,
        path,
        ["-f", "lavfi", "-i", "color=size=1280x720:rate=1"],
        [
            "-t",
            "1",
            "-c:v",
            "libx265",
            "-preset",
            "ultrafast",
            "-x265-params",
            "pools=1:frame-threads=1",
        ],
    )
    assert validate_file(path, "hevc.mp4").video_codec == "hevc"


def test_real_invalid_second_video_stream_rejected(binaries, tmp_path):
    path = tmp_path / "extra-video.mp4"
    source = ROOT / "demo_data/synthetic.mp4"
    encode(
        binaries,
        path,
        ["-i", str(source), "-f", "lavfi", "-i", "color=size=320x240:rate=1"],
        [
            "-map",
            "0:v",
            "-map",
            "1:v",
            "-t",
            "1",
            "-c:v:0",
            "copy",
            "-c:v:1",
            "libx264",
            "-preset",
            "ultrafast",
        ],
    )
    with pytest.raises(MediaError, match="720p"):
        validate_file(path, "extra-video.mp4")
