"""Synthetic, real-file checks for timestamp-driven offline rendering."""

import json
import os
import shutil
import subprocess
import wave
from pathlib import Path
from uuid import uuid4

import av
import numpy as np
import pytest

from media_core.audio import SpeechObservation
from media_core.models import BoundingBox, Detection, MaskCorrection, ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor
from media_core.probe import probe


def command(binary, *args):
    return subprocess.run(
        [binary, *map(str, args)], capture_output=True, check=True, timeout=120
    ).stdout


@pytest.fixture
def ffmpeg(monkeypatch):
    binary = os.environ.get("RW_FFMPEG", "ffmpeg")
    if not shutil.which(binary) or not shutil.which(os.environ.get("RW_FFPROBE", "ffprobe")):
        pytest.skip("Local FFmpeg and FFprobe required")
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda _: True)
    return binary


class FixtureNoText:
    def detect(self, frame):
        return ()


def make_source(
    ffmpeg,
    destination,
    *,
    size="1280x720",
    hz=12,
    seconds=2,
    variable=False,
    video_delay=0,
    audio_delay=0,
    codec="libx264",
):
    encode = ["-c:v", codec, "-preset", "ultrafast", "-threads:v", "1"]
    if codec == "libx265":
        encode += ["-x265-params", "pools=none:frame-threads=1:wpp=0:log-level=error"]
    command(
        ffmpeg,
        "-nostdin",
        "-v",
        "error",
        "-itsoffset",
        video_delay,
        "-f",
        "lavfi",
        "-i",
        f"color=black:s={size}:r={hz}:d={seconds},drawbox=c=white:t=fill:enable='gte(t,0.625)'",
        "-itsoffset",
        audio_delay,
        "-f",
        "lavfi",
        "-i",
        f"aevalsrc=if(between(t\\,0.2\\,0.38)\\,0.6*sin(2*PI*440*t)\\,0):s=16000:d={seconds}",
        "-vf",
        r"select=not(eq(mod(n\,3)\,1))" if variable else "null",
        "-fps_mode",
        "vfr",
        "-map",
        "0:v",
        "-map",
        "1:a",
        *encode,
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        destination,
    )
    return destination


def presentation_times(path):
    data = json.loads(
        command(
            os.environ.get("RW_FFPROBE", "ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp_time:format=start_time",
            "-of",
            "json",
            path,
        )
    )
    origin = float(data["format"]["start_time"])
    return np.array(
        [float(frame["best_effort_timestamp_time"]) - origin for frame in data["frames"]]
    )


def audio_marker(ffmpeg, path):
    samples = np.frombuffer(
        command(
            ffmpeg,
            "-v",
            "error",
            "-copyts",
            "-start_at_zero",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-af",
            "aresample=16000:async=1:first_pts=0",
            "-ac",
            "1",
            "-f",
            "s16le",
            "-",
        ),
        dtype="<i2",
    )
    return int(np.flatnonzero(np.abs(samples) > 4000)[0]) / 16000


def video_levels(ffmpeg, path):
    return np.frombuffer(
        command(
            ffmpeg,
            "-v",
            "error",
            "-i",
            path,
            "-vf",
            "scale=1:1,format=gray",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-threads",
            "1",
            "-",
        ),
        dtype=np.uint8,
    )


def render(source: Path, directory: Path, **options):
    return OfflineMediaProcessor(ocr_adapter=FixtureNoText(), **options).process(
        ProcessingRequest(
            source=source,
            output_dir=directory,
            job_id=uuid4(),
            face_enabled=False,
            text_enabled=True,
            voice_enabled=False,
            audio_pii_enabled=False,
        )
    )


@pytest.mark.parametrize(
    ("resolution", "codec", "variable", "video_delay", "audio_delay", "seconds", "hz"),
    [
        ("1280x720", "libx264", True, 0, 0.4, 2, 12),
        ("1280x720", "libx264", True, 0.25, 0, 2, 12),
        ("1920x1080", "libx264", False, 0, 0, 2, 12),
        ("3840x2160", "libx265", False, 0, 0, 1, 4),
        ("1280x720", "libx264", False, 0, 0, 12, 24),
    ],
)
def test_real_frame_timestamps_and_sync(
    ffmpeg, tmp_path, resolution, codec, variable, video_delay, audio_delay, seconds, hz
):
    source = make_source(
        ffmpeg,
        tmp_path / "synthetic.mp4",
        size=resolution,
        codec=codec,
        variable=variable,
        video_delay=video_delay,
        audio_delay=audio_delay,
        seconds=seconds,
        hz=hz,
    )
    result = render(source, tmp_path)
    assert result.status == "IN_REVIEW", result.reason
    output = result.output_path
    assert output is not None
    in_times, out_times = presentation_times(source), presentation_times(output)
    if variable:
        assert np.ptp(np.diff(in_times)) > 0.03
    if seconds == 12:
        assert len(in_times) > 240
    assert len(out_times) == len(in_times)
    assert out_times == pytest.approx(in_times, abs=0.002)
    in_level, out_level = video_levels(ffmpeg, source), video_levels(ffmpeg, output)
    assert len(out_level) == len(in_level) == len(in_times)
    in_visual = in_times[np.flatnonzero(in_level > 180)[0]]
    out_visual = out_times[np.flatnonzero(out_level > 180)[0]]
    original_audio = audio_marker(ffmpeg, source)
    assert original_audio == pytest.approx(audio_delay + 0.2, abs=0.03)
    assert in_times[0] == pytest.approx(video_delay, abs=0.03)
    assert audio_marker(ffmpeg, output) - out_visual == pytest.approx(
        original_audio - in_visual, abs=max(0.05, 1 / hz)
    )
    metadata = probe(output)
    assert (metadata.width, metadata.height) == tuple(map(int, resolution.split("x")))
    assert (metadata.video_codec, metadata.audio_codec) == ("h264", "aac")


def test_manual_mask_uses_vfr_presentation_interval(ffmpeg, tmp_path):
    source = make_source(ffmpeg, tmp_path / "vfr.mp4", variable=True)
    timeline = presentation_times(source)
    index = next(
        i
        for i in range(len(timeline) - 1)
        if timeline[i] > 0.7 and timeline[i + 1] - timeline[i] > 0.12
    )
    start = round(timeline[index] * 1000)
    end = round(timeline[index + 1] * 1000)
    manual = MaskCorrection(
        id="pts",
        kind="TEXT",
        start_ms=start + 30,
        end_ms=end - 30,
        bbox=BoundingBox(x=100, y=100, width=80, height=80),
    )
    result = OfflineMediaProcessor(ocr_adapter=FixtureNoText()).process(
        ProcessingRequest(
            source=source,
            output_dir=tmp_path,
            job_id=uuid4(),
            face_enabled=False,
            text_enabled=True,
            voice_enabled=False,
            audio_pii_enabled=False,
            mask_corrections=(manual,),
        )
    )
    assert result.status == "IN_REVIEW", result.reason
    assert result.review is not None
    assert [(e.start_ms, e.end_ms) for e in result.review.events] == [(start, end)]
    crops = command(
        ffmpeg,
        "-v",
        "error",
        "-i",
        result.output_path,
        "-vf",
        "crop=16:16:110:110,scale=1:1,format=gray",
        "-fps_mode",
        "passthrough",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "-",
    )
    assert crops[index - 1] >= 240 and crops[index] <= 2 and crops[index + 1] >= 240


def test_audio_pii_intervals_include_input_track_delay(ffmpeg, tmp_path):
    source = make_source(ffmpeg, tmp_path / "delayed-audio.mp4", audio_delay=0.4)

    class TimedASR:
        def transcribe(self, aligned_audio):
            with wave.open(str(aligned_audio), "rb") as track:
                pcm = np.frombuffer(track.readframes(track.getnframes()), dtype="<i2")
            begin = int(np.flatnonzero(np.abs(pcm) > 4000)[0]) // 16
            assert 580 <= begin <= 630
            return (
                SpeechObservation(start_ms=begin, end_ms=begin + 180, text="audit@example.invalid"),
            )

    result = OfflineMediaProcessor(asr_adapter=TimedASR()).process(
        ProcessingRequest(
            source=source,
            output_dir=tmp_path,
            job_id=uuid4(),
            face_enabled=False,
            text_enabled=False,
            voice_enabled=False,
            audio_pii_enabled=True,
        )
    )
    assert result.status == "IN_REVIEW", result.reason
    assert result.review is not None
    (event,) = result.review.events
    assert event.kind == "AUDIO_PII" and 500 <= event.start_ms <= 550
    assert 820 <= event.end_ms <= 910
    pcm = np.frombuffer(
        command(
            ffmpeg,
            "-v",
            "error",
            "-i",
            result.output_path,
            "-map",
            "0:a:0",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "-",
        ),
        dtype="<i2",
    )
    assert int(np.abs(pcm[9600:12480]).max()) <= 2


class ThreeFacesThenMiss:
    def detect(self, frame):
        if frame.index >= 3:
            return ()
        return (
            Detection(
                kind="FACE",
                start_ms=frame.timestamp_ms,
                end_ms=frame.timestamp_ms + 1,
                bbox=BoundingBox(x=100, y=100, width=80, height=80),
                confidence=0.8,
            ),
        )


def test_report_limit_keeps_redacting_and_marks_full_safe_tail(ffmpeg, tmp_path, monkeypatch):
    monkeypatch.setattr("media_core.pipeline.MAX_EVENTS", 3)
    source = make_source(ffmpeg, tmp_path / "bounded.mp4")
    result = OfflineMediaProcessor(face_detector=ThreeFacesThenMiss()).process(
        ProcessingRequest(
            source=source,
            output_dir=tmp_path,
            job_id=uuid4(),
            face_enabled=True,
            text_enabled=False,
            voice_enabled=False,
            audio_pii_enabled=False,
        )
    )
    assert result.status == "IN_REVIEW", result.reason
    assert result.review is not None
    assert len(result.review.events) == 4 and "ograniczona" in result.review.warning
    last = result.review.events[-1]
    assert last.is_fail_safe and last.start_ms == 250 and last.end_ms == 2000
    assert int(video_levels(ffmpeg, result.output_path).max()) <= 2


def test_mobile_display_rotation_is_applied_before_review(ffmpeg, tmp_path):
    src, rotated = tmp_path / "base.mp4", tmp_path / "mobile.mp4"
    command(
        ffmpeg,
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=black:s=1280x720:r=6:d=1,drawbox=x=0:y=0:w=240:h=120:c=white:t=fill",
        "-c:v",
        "libx264",
        "-threads",
        "1",
        src,
    )
    with av.open(str(src)) as input_movie, av.open(str(rotated), mode="w") as rotated_movie:
        source_stream = input_movie.streams.video[0]
        rotated_stream = rotated_movie.add_stream_from_template(source_stream)
        rotated_stream.set_display_rotation(90)
        for packet in input_movie.demux(source_stream):
            if packet.dts is not None:
                packet.stream = rotated_stream
                rotated_movie.mux(packet)
    assert probe(rotated).rotation == 90
    result = render(rotated, tmp_path)
    assert result.status == "IN_REVIEW", result.reason
    assert result.review is not None
    assert (result.review.width, result.review.height) == (720, 1280)
    before, after = (
        np.frombuffer(
            command(
                ffmpeg,
                "-v",
                "error",
                "-i",
                file,
                "-frames:v",
                "1",
                "-pix_fmt",
                "gray",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "-",
            ),
            dtype=np.uint8,
        ).astype(np.int16)
        for file in (rotated, result.output_path)
    )
    assert before.shape == after.shape == (720 * 1280,)
    assert float(np.abs(before - after).mean()) < 2
