import wave

import numpy as np
import pytest

from media_core.audio import SpeechObservation, contains_pii, pii_intervals, silence_pcm
from media_core.models import BoundingBox, Detection, TimeRange
from media_core.tracking import IoUTracker, expanded_box, intersection_over_union


def bbox(x=10, y=10, width=20, height=20):
    return BoundingBox(x=x, y=y, width=width, height=height)


def test_iou_geometry_and_nonoverlap():
    assert intersection_over_union(bbox(), bbox()) == 1
    assert intersection_over_union(bbox(), bbox(x=50)) == 0
    assert intersection_over_union(bbox(), bbox(x=20)) == pytest.approx(1 / 3)


def test_tracker_keeps_ids_on_motion_and_reports_lost_tracks():
    tracker = IoUTracker()
    detection = Detection(kind="FACE", confidence=0, bbox=bbox(), start_ms=0, end_ms=1)
    first, lost = tracker.update((detection,))
    assert not lost
    second, lost = tracker.update((detection.model_copy(update={"bbox": bbox(x=12)}),))
    assert not lost and first[0].track_id == second[0].track_id
    different_kind, lost = tracker.update((detection.model_copy(update={"kind": "TEXT"}),))
    assert lost and different_kind[0].track_id != second[0].track_id
    _, lost = tracker.update(())
    assert lost


def test_mask_margin_is_clipped_to_frame():
    assert expanded_box(bbox(x=1, y=2), 30, 30) == bbox(x=0, y=0, width=30, height=30)
    with pytest.raises(ValueError):
        expanded_box(bbox(x=50), 30, 30)


@pytest.mark.parametrize("text", ["demo@example.invalid", "+48 123 456 789", "12345678901"])
def test_regex_and_timestamps_without_transcript_serialization(text):
    observation = SpeechObservation(start_ms=100, end_ms=200, text=text)
    assert contains_pii(text)
    assert "text" not in observation.model_dump()
    assert text not in repr(observation)
    assert pii_intervals((observation,)) == (TimeRange(start_ms=100, end_ms=200),)


def test_regex_does_not_claim_to_recognize_arbitrary_names():
    assert not contains_pii("Synthetic demonstration words")


def test_pcm_silence_preserves_samples_duration_and_margin(tmp_path):
    source, result = tmp_path / "source.wav", tmp_path / "result.wav"
    original = np.full(16000, 12000, dtype="<i2")
    with wave.open(str(source), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(original.tobytes())
    silence_pcm(source, result, (TimeRange(start_ms=200, end_ms=400),))
    with wave.open(str(result), "rb") as stream:
        output = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        assert stream.getnframes() == 16000
    assert np.all(output[:1900] == 12000)
    assert np.all(output[1920:7680] == 0)
    assert np.all(output[7680:] == 12000)
