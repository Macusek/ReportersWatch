import pytest

from media_core.corrections import apply_frame_corrections, validate_corrections
from media_core.models import BoundingBox, MaskCorrection, MediaMetadata, ReviewEvent
from media_core.probe import MediaError


def box(x=10):
    return BoundingBox(x=x, y=10, width=20, height=20)


def original():
    return ReviewEvent(
        id="source-face",
        kind="FACE",
        start_ms=0,
        end_ms=100,
        bbox=box(),
        adapter="fixture",
        is_placeholder=True,
    )


def test_replacement_is_applied_before_drawing_and_keeps_stable_anchor():
    correction = MaskCorrection(
        id="moved", event_id="source-face", kind="FACE", start_ms=0, end_ms=100, bbox=box(100)
    )
    observed = set()
    events = apply_frame_corrections([original()], (correction,), 0, 0, 100, observed)
    assert len(events) == 1 and events[0].id == "source-face"
    assert events[0].bbox == box(100) and not events[0].is_placeholder
    assert "source-face" in observed


def test_changed_time_removes_old_source_mask_and_applies_only_new_time():
    correction = MaskCorrection(
        id="later", event_id="source-face", kind="FACE", start_ms=100, end_ms=200, bbox=box(100)
    )
    observed = set()
    assert apply_frame_corrections([original()], (correction,), 0, 0, 100, observed) == []
    next_frame = apply_frame_corrections([], (correction,), 1, 100, 200, observed)
    assert len(next_frame) == 1 and next_frame[0].id == "correction-later-000001"
    assert next_frame[0].start_ms == 100 and "source-face" in observed


def test_replacement_of_existing_manual_addition_does_not_leave_old_box():
    first = MaskCorrection(id="added", kind="TEXT", start_ms=0, end_ms=100, bbox=box(10))
    second = MaskCorrection(
        id="edit",
        event_id="correction-added-000000",
        kind="TEXT",
        start_ms=0,
        end_ms=100,
        bbox=box(100),
    )
    events = apply_frame_corrections([], (first, second), 0, 0, 100, set())
    assert len(events) == 1 and events[0].bbox == box(100)
    assert events[0].id == "correction-added-000000"


def test_duplicate_replacement_target_rejected():
    metadata = MediaMetadata(
        container="mp4",
        duration_ms=1000,
        width=1280,
        height=720,
        video_codec="h264",
        audio_codec="aac",
    )
    one = MaskCorrection(
        id="one", event_id="source-face", kind="FACE", start_ms=0, end_ms=100, bbox=box()
    )
    two = one.model_copy(update={"id": "two"})
    with pytest.raises(MediaError, match="Duplicate"):
        validate_corrections((one, two), metadata)
