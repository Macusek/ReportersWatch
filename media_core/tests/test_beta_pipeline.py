import json
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from test_pipeline import audio, image, peak, rms

from media_core.audio import SpeechObservation, speaker_intervals
from media_core.fixtures import FixtureFaceDetector, FixtureReporterMatcher, matching_fixture
from media_core.models import BoundingBox, Frame, MaskCorrection, ProcessingRequest
from media_core.pipeline import OfflineMediaProcessor
from media_core.probe import probe

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def binary():
    value = os.environ.get("RW_FFMPEG", "ffmpeg")
    if not shutil.which(value) or not shutil.which(os.environ.get("RW_FFPROBE", "ffprobe")):
        pytest.skip("Real local FFmpeg and FFprobe required")
    return value


@pytest.fixture(scope="module")
def beta_results(binary, tmp_path_factory):
    directory = tmp_path_factory.mktemp("beta-all-formats")
    processor = OfflineMediaProcessor(allow_synthetic_disk=True)
    results = {}
    for extension in ("mp4", "mov", "mp3"):
        request = ProcessingRequest(
            job_id=uuid4(),
            source=ROOT / f"demo_data/beta-demo.{extension}",
            output_dir=directory,
            reporter_profile_id="demo-reporter",
        )
        result = processor.process(request)
        assert result.status == "IN_REVIEW", result.reason
        results[extension] = (request, result)
    return results


@pytest.mark.parametrize("extension", ["mp4", "mov", "mp3"])
def test_real_normalized_codecs_and_sync_all_formats(binary, beta_results, extension):
    request, result = beta_results[extension]
    original, output = probe(request.source), probe(result.output_path)
    assert abs(output.duration_ms - original.duration_ms) <= 150
    assert abs(len(audio(binary, request.source)) - len(audio(binary, result.output_path))) <= 2400
    assert output.audio_codec == ("mp3" if extension == "mp3" else "aac")
    assert output.video_codec == (None if extension == "mp3" else "h264")
    assert result.output_path.suffix == (".mp3" if extension == "mp3" else ".mp4")
    assert result.review.media_type == ("audio/mpeg" if extension == "mp3" else "video/mp4")


@pytest.mark.parametrize("extension", ["mp4", "mov", "mp3"])
def test_reporter_tone_preserved_other_and_uncertain_shifted_pii_always_silent(
    binary, beta_results, extension
):
    request, result = beta_results[extension]
    original, processed = audio(binary, request.source), audio(binary, result.output_path)
    # Pure tones are not real voices: this checks signal transforms only.
    assert 435 <= peak(original[1600:6400]) <= 445
    assert 435 <= peak(processed[1600:6400]) <= 445
    assert 540 <= peak(original[16500:20500]) <= 560
    assert 640 <= peak(processed[16500:20500]) <= 670
    assert 650 <= peak(original[35000:43000]) <= 670
    assert 770 <= peak(processed[35000:43000]) <= 805
    assert rms(processed[9200:11500]) < 4  # REPORTER PII still silenced.
    assert rms(processed[23600:26000]) < 4  # OTHER PII silenced independently.
    assert rms(original[9200:11500]) > 4000
    assert any(
        a.name == "fixture-manual-speaker-reporter-exemption" and a.is_placeholder
        for a in result.review.adapters
    )
    assert all(e.is_placeholder for e in result.review.events if e.kind == "VOICE")


def test_fixture_manual_reporter_face_exemption_requires_explicit_matching_profile(
    binary, beta_results, tmp_path
):
    _, correct = beta_results["mp4"]
    visible = image(binary, correct.output_path)
    assert float(visible[200:380, 840:980].mean()) > 60
    assert float(visible[200:380, 160:300].mean()) < 2
    for profile in (None, "wrong-profile"):
        result = OfflineMediaProcessor(allow_synthetic_disk=True).process(
            ProcessingRequest(
                job_id=uuid4(),
                source=ROOT / "demo_data/beta-demo.mp4",
                output_dir=tmp_path,
                reporter_profile_id=profile,
            )
        )
        assert result.status == "IN_REVIEW", result.reason
        assert float(image(binary, result.output_path)[200:380, 840:980].mean()) < 2
        assert 510 <= peak(audio(binary, result.output_path)[1600:6400]) <= 540


def test_corrections_reprocess_original_replace_event_and_add_masks(binary, beta_results, tmp_path):
    original_request, first = beta_results["mp4"]
    target = next(e for e in first.review.events if e.kind == "FACE")
    replacement = MaskCorrection(
        id="moved",
        event_id=target.id,
        kind="FACE",
        start_ms=target.start_ms,
        end_ms=target.end_ms,
        bbox=BoundingBox(x=40, y=500, width=100, height=100),
    )
    addition = MaskCorrection(
        id="added",
        kind="PLATE",
        start_ms=0,
        end_ms=3000,
        bbox=BoundingBox(x=300, y=500, width=150, height=100),
    )
    request = original_request.model_copy(
        update={"version": 2, "output_dir": tmp_path, "mask_corrections": (replacement, addition)}
    )
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(request)
    assert result.status == "IN_REVIEW", result.reason
    assert "-v2" in result.output_path.name
    assert result.output_path.read_bytes() != first.output_path.read_bytes()
    before, after = image(binary, first.output_path), image(binary, result.output_path)
    assert float(before[200:380, 160:300].mean()) < 2
    assert float(after[200:380, 160:300].mean()) > 60  # proves source was used, not masked draft
    assert float(after[520:580, 60:120].mean()) < 2
    assert float(after[520:580, 320:430].mean()) < 2
    event = next(e for e in result.review.events if e.id == target.id)
    assert event.bbox == replacement.bbox and event.track_id == "correction-moved"
    assert event.adapter == "editor-manual-mask-correction"
    assert any(e.kind == "PLATE" and e.track_id == "correction-added" for e in result.review.events)
    assert "demo@example.invalid" not in result.review.model_dump_json()


def test_invalid_or_unknown_correction_blocks_and_cleans_output(binary, tmp_path):
    for correction in (
        MaskCorrection(
            id="outside",
            kind="FACE",
            start_ms=0,
            end_ms=100,
            bbox=BoundingBox(x=1200, y=10, width=200, height=20),
        ),
        MaskCorrection(
            id="unknown",
            event_id="not-an-event",
            kind="FACE",
            start_ms=0,
            end_ms=100,
            bbox=BoundingBox(x=10, y=10, width=20, height=20),
        ),
    ):
        result = OfflineMediaProcessor(allow_synthetic_disk=True).process(
            ProcessingRequest(
                job_id=uuid4(),
                source=ROOT / "demo_data/beta-demo.mp4",
                output_dir=tmp_path,
                mask_corrections=(correction,),
            )
        )
        assert result.status == "SAFE_BLOCKED" and result.output_path is None
        assert not list(tmp_path.iterdir())
    with pytest.raises(ValidationError):
        MaskCorrection(
            id="bad",
            kind="VOICE",
            start_ms=0,
            end_ms=100,
            bbox=BoundingBox(x=1, y=1, width=2, height=2),
        )


def test_event_budget_blocks_correction_render_and_cleans(binary, tmp_path, monkeypatch):
    monkeypatch.setattr("media_core.pipeline.MAX_EVENTS", 1)
    result = OfflineMediaProcessor(allow_synthetic_disk=True).process(
        ProcessingRequest(
            job_id=uuid4(), source=ROOT / "demo_data/beta-demo.mp4", output_dir=tmp_path
        )
    )
    assert result.status == "SAFE_BLOCKED" and result.output_path is None
    assert not list(tmp_path.iterdir())


def test_untrusted_reporter_label_never_exempts_and_overlapping_speakers_are_uncertain():
    reporter = SpeechObservation(start_ms=0, end_ms=1000, speaker="REPORTER", text="synthetic")
    other = SpeechObservation(start_ms=400, end_ms=600, speaker="OTHER", text="synthetic")
    assert all(
        s.speaker == "UNCERTAIN"
        for s in speaker_intervals((reporter,), 1000, reporter_authorized=False)
    )
    segments = speaker_intervals((reporter, other), 1000, reporter_authorized=True)
    assert [(s.start_ms, s.end_ms, s.speaker) for s in segments] == [
        (0, 400, "REPORTER"),
        (400, 600, "UNCERTAIN"),
        (600, 1000, "REPORTER"),
    ]


def test_all_beta_formats_sha_bound_and_manual_matcher_is_not_biometric(tmp_path):
    for extension in ("mp4", "mov", "mp3"):
        source = ROOT / f"demo_data/beta-demo.{extension}"
        manifest = matching_fixture(source, ROOT / "demo_data")
        assert manifest is not None
        copied = tmp_path / f"same-name-{extension}"
        copied.write_bytes(source.read_bytes() + b"modified")
        assert matching_fixture(copied, ROOT / "demo_data") is None
    manifest = matching_fixture(ROOT / "demo_data/beta-demo.mp4", ROOT / "demo_data")
    frame = Frame(index=0, timestamp_ms=0, width=1280, height=720, data=b"")
    bystander, reporter = FixtureFaceDetector(manifest).detect(frame)
    assert FixtureReporterMatcher(manifest, "demo-reporter").match(frame, reporter) == "REPORTER"
    assert FixtureReporterMatcher(manifest, None).match(frame, reporter) == "UNCERTAIN"
    assert FixtureReporterMatcher(manifest, "demo-reporter").match(frame, bystander) == "OTHER"
    assert (
        json.loads((ROOT / "demo_data/offline-demo.json").read_text())["sha256"]
        == matching_fixture(ROOT / "demo_data/offline-demo.mp4", ROOT / "demo_data").sha256
    )
