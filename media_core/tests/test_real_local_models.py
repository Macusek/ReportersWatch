"""Opt-in real inference. Run with installed models and a fresh Linux tmpfs."""

import json
import os
import subprocess
import wave
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from media_core.detectors import YuNetFaceDetector
from media_core.diagnostics import MediaErrorCode
from media_core.fixtures import matching_fixture
from media_core.local_asr import FasterWhisperASR
from media_core.local_ocr import TesseractOCR
from media_core.models import ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor
from media_core.probe import probe

pytestmark = pytest.mark.skipif(
    os.environ.get("RW_TEST_REAL_MODELS") != "1", reason="Opt-in: local models and Linux tmpfs"
)

ASSET_ROOT = Path(__file__).resolve().parents[2] / "demo_data"
SPEECH = {
    "en": (
        "This is a fictional example. My phone number is",
        "five one two, three four five, six seven eight",
        "Please do not call it.",
    ),
    "pl": (
        "To jest nagranie testowe. Mój numer telefonu to",
        "pięćset dwanaście, trzysta czterdzieści pięć, sześćset siedemdziesiąt osiem",
        "Proszę go nie używać.",
    ),
}
SCREEN = {
    "pl": "Imię i nazwisko: Postać Testowa",
    "en": "Email: demo@example.invalid",
}


def execute(*args):
    return subprocess.run(list(map(str, args)), capture_output=True, check=True, timeout=120).stdout


def speech_with_tone(work: Path, language: str) -> tuple[Path, float, tuple[int, int]]:
    plain, aligned, final = (work / f"{name}-{language}.wav" for name in ("plain", "mono", "tone"))
    fragments = []
    for words in SPEECH[language]:
        execute("espeak-ng", "-v", language, "-s", "130", "-w", plain, words)
        samples = audio_samples(plain).astype("<i2")
        # Remove the synthesizer's trailing pause so the cue and number remain contiguous.
        end = np.flatnonzero(abs(samples.astype(np.int32)) > 200)[-1] + 1
        fragments.append(samples[:end].tobytes())
    with wave.open(str(aligned), "wb") as track:
        track.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        track.writeframes(b"".join(fragments))
    marker = sum(len(part) for part in fragments) / (2 * 16000) + 0.5
    number_start = len(fragments[0]) // 2
    number_length = len(fragments[1]) // 2
    pii_range = (number_start + number_length // 4, number_start + 3 * number_length // 4)
    execute(
        "ffmpeg",
        "-v",
        "error",
        "-i",
        aligned,
        "-f",
        "lavfi",
        "-i",
        r"aevalsrc=0.25*sin(2*PI*440*t)*gte(t\,0.5):s=16000:d=1.5",
        "-filter_complex",
        "[0:a][1:a]concat=n=2:v=0:a=1",
        "-c:a",
        "pcm_s16le",
        final,
    )
    return final, marker, pii_range


def screen_video(work: Path, language: str, *, audio=None, marker=None, picture=None) -> Path:
    text = work / f"text-{language}.txt"
    text.write_text(SCREEN[language], encoding="utf-8")
    destination = work / f"ordinary-{language}.mp4"
    if picture:
        options = ["-loop", "1", "-framerate", "6", "-i", picture]
        layout = "scale=512:512,pad=1280:720:25:0:color=white,"
    else:
        options = ["-f", "lavfi", "-i", "color=white:s=1280x720:r=6"]
        layout = ""
    if audio:
        options += ["-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac"]
    filters = (
        layout + f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:"
        f"textfile={text}:x=50:y=570:fontsize=40:fontcolor=black"
    )
    if marker is not None:
        filters += f",drawbox=x=1130:y=50:w=80:h=80:color=black:t=fill:enable='gte(t,{marker})'"
    execute(
        "ffmpeg",
        "-v",
        "error",
        *options,
        "-vf",
        filters,
        "-threads:v",
        "1",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "0",
        "-pix_fmt",
        "yuv420p",
        *(["-shortest"] if audio else ["-t", "1"]),
        destination,
    )
    return destination


@pytest.fixture(scope="module")
def processor():
    directory = Path(os.environ.get("RW_ASR_MODEL_DIR", "/opt/reporterswatch/models/whisper-base"))
    ocr = TesseractOCR(native=True)
    ocr.check_available()
    asr = FasterWhisperASR(directory)
    asr.check_available()
    yunet = os.environ.get("RW_TEST_YUNET")
    yield OfflineMediaProcessor(
        face_detector=YuNetFaceDetector(Path(yunet)) if yunet else None,
        ocr_adapter=ocr,
        asr_adapter=asr,
        fixture_dir=ASSET_ROOT,
    )
    ocr.close()


def render(processor, work, source, *, face=False, text=False, voice=False, profile=None):
    assert matching_fixture(source, ASSET_ROOT) is None
    result = processor.process(
        ProcessingRequest(
            job_id=uuid4(),
            source=source,
            output_dir=work,
            face_enabled=face,
            text_enabled=text,
            voice_enabled=voice,
            audio_pii_enabled=voice,
            reporter_profile_id=profile,
        )
    )
    assert result.status == "IN_REVIEW", result.reason
    assert result.review and result.output_path
    return result


def frame(path):
    return np.frombuffer(
        execute(
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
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
    ).reshape((720, 1280))


def check_mask(source, result, kind):
    event = next(e for e in result.review.events if e.kind == kind and e.start_ms == 0)
    assert event.bbox and not event.is_placeholder and not event.is_fail_safe
    box = event.bbox
    region = np.s_[box.y : box.y + box.height, box.x : box.x + box.width]
    assert float(frame(source)[region].mean()) > 60
    assert int(frame(result.output_path)[region][3:-3, 3:-3].max()) <= 3
    assert int(frame(result.output_path)[200, 1100]) >= 240


@pytest.mark.parametrize("language", ["en", "pl"])
def test_real_ocr_masks_pl_en_nonfixture(processor, tmp_path, language):
    source = screen_video(tmp_path, language)
    result = render(processor, tmp_path, source, text=True)
    check_mask(source, result, "TEXT")
    assert "tesseract-pol-eng" in result.review.model_dump_json()
    assert SCREEN[language] not in result.review.model_dump_json()


def test_real_ocr_missing_language_pack_blocks_video(tmp_path, monkeypatch):
    source = screen_video(tmp_path, "en")
    malformed = tmp_path / "empty-tessdata"
    malformed.mkdir()
    monkeypatch.setenv("TESSDATA_PREFIX", str(malformed))
    result = OfflineMediaProcessor(ocr_adapter=TesseractOCR()).process(
        ProcessingRequest(
            job_id=uuid4(),
            source=source,
            output_dir=tmp_path,
            face_enabled=False,
            text_enabled=True,
            voice_enabled=False,
            audio_pii_enabled=False,
        )
    )
    assert result.status == "SAFE_BLOCKED"
    assert result.error_code == MediaErrorCode.OCR_ADAPTER_UNAVAILABLE
    assert result.output_path is None


def audio_samples(path):
    return np.frombuffer(
        execute(
            "ffmpeg",
            "-v",
            "error",
            "-i",
            path,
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
    ).astype(np.float64)


def tone_peak(samples, marker):
    tone = samples[int((marker + 0.25) * 16000) : int((marker + 0.65) * 16000)]
    return int(np.fft.rfftfreq(len(tone), 1 / 16000)[np.argmax(abs(np.fft.rfft(tone)))])


def check_audio(source, result, marker, pii_range):
    events = [event for event in result.review.events if event.kind == "AUDIO_PII"]
    assert events
    assert all(
        0 <= event.start_ms < event.end_ms <= result.review.duration_ms and not event.is_placeholder
        for event in events
    )
    original, redacted = audio_samples(source), audio_samples(result.output_path)
    assert abs(len(original) - len(redacted)) <= 2400
    rms_values = []
    for event in events:
        start, end = int((event.start_ms + 100) * 16), int((event.end_ms - 100) * 16)
        if end > start:
            rms_values.append(
                (
                    np.sqrt(np.mean(original[start:end] ** 2)),
                    np.sqrt(np.mean(redacted[start:end] ** 2)),
                )
            )
    assert any(before > 500 and after < 10 for before, after in rms_values)
    # The central portion of the spoken number is annotated at synthesis time.
    core = slice(*pii_range)
    assert np.sqrt(np.mean(original[core] ** 2)) > 500
    assert np.sqrt(np.mean(redacted[core] ** 2)) < 10
    assert 438 <= tone_peak(original, marker) <= 443
    assert 518 <= tone_peak(redacted, marker) <= 528
    assert any(event.adapter.endswith("uncertain") for event in result.review.events)
    assert "fixture-manual-speaker-reporter-exemption" not in result.review.model_dump_json()
    assert all(
        phrase not in result.review.model_dump_json()
        for parts in SPEECH.values()
        for phrase in parts
    )


@pytest.mark.parametrize("language", ["en", "pl"])
def test_real_speech_redaction_and_pitch_mp3(processor, tmp_path, language):
    wav, marker, pii_range = speech_with_tone(tmp_path, language)
    source = tmp_path / "ordinary-speech.mp3"
    execute("ffmpeg", "-v", "error", "-i", wav, "-c:a", "libmp3lame", source)
    result = render(processor, tmp_path, source, voice=True, profile="demo-reporter")
    assert probe(result.output_path).audio_codec == "mp3"
    check_audio(source, result, marker, pii_range)


def video_marker(path):
    data = execute(
        "ffmpeg",
        "-v",
        "error",
        "-i",
        path,
        "-vf",
        "crop=16:16:1160:80,scale=1:1,format=gray",
        "-fps_mode",
        "passthrough",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "-",
    )
    index = np.flatnonzero(np.frombuffer(data, dtype=np.uint8) < 50)[0]
    return float(index) / 6


def audio_marker(path, expected):
    samples = audio_samples(path)
    start = int((expected - 0.2) * 16000)
    return (start + np.flatnonzero(abs(samples[start:]) > 1200)[0]) / 16000


def test_real_models_combined_keep_av_and_all_requested_masks(processor, tmp_path):
    photo = Path(os.environ["RW_TEST_PORTRAIT"])
    wav, marker, pii_range = speech_with_tone(tmp_path, "en")
    source = screen_video(tmp_path, "en", audio=wav, marker=marker, picture=photo)
    result = render(
        processor, tmp_path, source, face=True, text=True, voice=True, profile="demo-reporter"
    )
    for kind in ("FACE", "TEXT"):
        check_mask(source, result, kind)
    check_audio(source, result, marker, pii_range)
    assert not any(event.is_fail_safe for event in result.review.events)
    bias_in = audio_marker(source, marker) - video_marker(source)
    bias_out = audio_marker(result.output_path, marker) - video_marker(result.output_path)
    assert abs(bias_out - bias_in) <= 1 / 6
    output = probe(result.output_path)
    assert (output.width, output.height, output.video_codec, output.audio_codec) == (
        1280,
        720,
        "h264",
        "aac",
    )
    assert json.loads(result.review.model_dump_json())["adapters"]
