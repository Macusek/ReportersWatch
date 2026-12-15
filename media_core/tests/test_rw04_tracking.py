import numpy as np

from media_core.models import BoundingBox, Detection
from media_core.tracking import RecoveringFaceTracker


def observe(tracker, index, entries, *, now=None):
    now = index * 100 if now is None else now
    pixels = np.full((220, 400, 3), 140, np.uint8)
    detections = []
    for x, intensity, score in entries:
        box = BoundingBox(x=x, y=50, width=50, height=70)
        pixels[50:120, x : x + 50] = intensity
        detections.append(
            Detection(kind="FACE", start_ms=now, end_ms=now + 1, bbox=box, confidence=score)
        )
    return tracker.update(tuple(detections), now, pixels)


def test_motion_two_tracks_and_stabilized_boxes():
    tracker = RecoveringFaceTracker()
    initial, uncertain = observe(tracker, 0, [(80, 35, 0.9), (200, 190, 0.92)])
    assert not uncertain
    after, uncertain = observe(tracker, 1, [(201, 190, 0.92), (93, 35, 0.9)])
    assert not uncertain
    assert [face.track_id for face in after] == [face.track_id for face in initial]
    assert (after[0].bbox.x, after[0].bbox.width) == (80, 63)


def test_unrelated_or_low_score_face_cannot_recover_a_missing_track():
    tracker = RecoveringFaceTracker()
    (original,), uncertain = observe(tracker, 0, [(100, 25, 0.92)])
    assert not uncertain
    assert observe(tracker, 1, [])[1]
    (other,), uncertain = observe(tracker, 2, [(100, 240, 0.97)])
    assert uncertain and other.track_id != original.track_id
    assert observe(tracker, 3, [(100, 240, 0.95), (105, 25, 0.69)])[1]


def test_recovery_requires_all_tracks_and_two_consecutive_matches():
    tracker = RecoveringFaceTracker()
    initial, _ = observe(tracker, 0, [(70, 50, 0.92), (210, 220, 0.91)])
    assert observe(tracker, 1, [])[1]
    assert observe(tracker, 2, [(77, 50, 0.94)])[1]
    assert observe(tracker, 3, [(82, 50, 0.95), (210, 220, 0.92)])[1]
    assert observe(tracker, 4, [(85, 50, 0.95)])[1]
    assert observe(tracker, 5, [(90, 50, 0.95), (215, 220, 0.93)])[1]
    after, uncertain = observe(tracker, 6, [(95, 50, 0.95), (220, 220, 0.94)])
    assert not uncertain
    assert [face.track_id for face in after] == [face.track_id for face in initial]


def test_ambiguous_match_or_long_unobserved_exit_stays_protected():
    tracker = RecoveringFaceTracker()
    assert observe(tracker, 0, [])[1]
    _, uncertain = observe(tracker, 1, [(10, 40, 0.93)])
    assert not uncertain
    assert observe(tracker, 2, [(5, 40, 0.92), (15, 40, 0.91)])[1]
    assert observe(tracker, 3, [])[1]
    assert observe(tracker, 4, [(5, 40, 0.95)], now=3000)[1]
    assert observe(tracker, 5, [(5, 40, 0.95)], now=3100)[1]


def test_weak_observation_does_not_confirm_recovery_or_create_a_duplicate_track():
    tracker = RecoveringFaceTracker()
    (original,), _ = observe(tracker, 0, [(100, 25, 0.92)])
    assert observe(tracker, 1, [])[1]
    assert observe(tracker, 2, [(100, 25, 0.69)]) == ((), True)
    assert observe(tracker, 3, [(103, 25, 0.94)])[1]
    (recovered,), uncertain = observe(tracker, 4, [(106, 25, 0.95)])
    assert not uncertain and recovered.track_id == original.track_id
