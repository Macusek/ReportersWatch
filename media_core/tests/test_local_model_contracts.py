import os
import shutil
import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from media_core.audio import SpeechObservation, pii_intervals
from media_core.diagnostics import MediaDependencyUnavailable, MediaError, MediaErrorCode
from media_core.local_asr import FasterWhisperASR
from media_core.local_ocr import TesseractOCR, text_regions
from media_core.models import Frame, ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor


def test_unsupported_speech_is_muted_and_runtime_failure_is_distinct(tmp_path):
    source = tmp_path / "synthetic.wav"
    with wave.open(str(source), "wb") as track:
        track.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        track.writeframes(b"\x00\x01" * 16000)
    adapter = FasterWhisperASR(tmp_path)
    adapter._model = SimpleNamespace(
        transcribe=lambda *args, **kwargs: (iter(()), SimpleNamespace(language="es"))
    )
    observations = adapter.transcribe(source)
    assert observations[0].requires_silence is True
    assert [(span.start_ms, span.end_ms) for span in pii_intervals(observations)] == [(0, 1000)]

    def broken(*args, **kwargs):
        raise RuntimeError("private-inference-error")

    adapter._model.transcribe = broken
    with pytest.raises(MediaError) as failed:
        adapter.transcribe(source)
    assert failed.value.code == MediaErrorCode.ASR_INFERENCE_FAILED
    assert "private-inference-error" not in str(failed.value)


def test_tsv_regions_share_pii_policy_and_join_word_boxes():
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext"
    records = [
        "5\t1\t1\t1\t1\t10\t20\t50\t16\t90\tKontakt:",
        "5\t1\t1\t1\t1\t66\t21\t140\t16\t80\tuser@example.invalid",
        "5\t1\t1\t1\t2\t10\t50\t100\t16\t90\tZwykły napis",
    ]
    (region,) = text_regions("\n".join([header, *records]), 1280, 720)
    assert (region.box.x, region.box.y, region.box.width, region.box.height) == (10, 20, 196, 17)
    assert region.confidence == 0.8


def test_split_numeric_value_and_spoken_cue_use_both_time_intervals():
    for fragments in [
        ("512 345", "678"),
        ("Mój numer telefonu to", "pięć jeden dwa"),
        ("Mój numer telefonu to pięćset dwanaście", "345 678. To jest próba."),
        ("My phone number is five one two", "three four five six seven eight."),
    ]:
        windows = pii_intervals(
            (
                SpeechObservation(start_ms=100, end_ms=400, text=fragments[0]),
                SpeechObservation(start_ms=550, end_ms=850, text=fragments[1]),
            )
        )
        assert [(part.start_ms, part.end_ms) for part in windows] == [(100, 850)]


def test_ocr_process_failure_cannot_emit_subprocess_stderr(monkeypatch):
    def broken(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["tesseract"], stderr=b"private-marker")

    monkeypatch.setattr("media_core.local_ocr.subprocess.run", broken)
    with pytest.raises(MediaDependencyUnavailable) as failure:
        TesseractOCR().detect(
            Frame(
                index=0,
                timestamp_ms=0,
                width=8,
                height=8,
                data=bytes(192),
            )
        )
    assert failure.value.code == MediaErrorCode.OCR_ADAPTER_UNAVAILABLE
    assert "private-marker" not in str(failure.value)


@pytest.mark.parametrize("crash_during_load", [False, True])
def test_missing_or_broken_asr_never_creates_draft(tmp_path, monkeypatch, crash_during_load):
    if not all(
        shutil.which(os.environ.get(f"RW_{name.upper()}", name)) for name in ("ffmpeg", "ffprobe")
    ):
        pytest.skip("Local FFmpeg and FFprobe required")
    monkeypatch.setattr("media_core.pipeline.is_tmpfs", lambda _: True)
    if crash_during_load:

        def broken_engine(self):
            raise RuntimeError("private ASR error")

        monkeypatch.setattr(FasterWhisperASR, "_engine", broken_engine)
    root = Path(__file__).resolve().parents[2]
    request = ProcessingRequest(
        job_id=uuid4(),
        source=root / "demo_data/synthetic.mp3",
        output_dir=tmp_path,
        face_enabled=False,
        text_enabled=False,
    )
    result = OfflineMediaProcessor(
        asr_adapter=FasterWhisperASR(tmp_path / "missing-model"),
    ).process(request)
    assert result.status == "SAFE_BLOCKED"
    assert result.error_code == MediaErrorCode.ASR_ADAPTER_UNAVAILABLE
    assert "private ASR error" not in result.reason
    assert result.output_path is None
    assert not list(tmp_path.iterdir())
