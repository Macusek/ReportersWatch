"""Apply editor-authorized corrections to source-frame events before drawing masks."""

from bisect import bisect_right

from .diagnostics import MediaError, MediaErrorCode
from .models import (
    BoundingBox,
    MaskCorrection,
    MediaMetadata,
    ReviewEvent,
    TimedMask,
    is_fail_safe_mask,
)


def protected_target() -> MediaError:
    return MediaError(
        "A system mask cannot be edited", code=MediaErrorCode.FAIL_SAFE_MASK_PROTECTED
    )


def fits(bounds: TimedMask, width: int, height: int) -> bool:
    return all(
        box.x + box.width <= width and box.y + box.height <= height
        for box in (bounds.bbox, *(item.bbox for item in bounds.keyframes))
    )


def box_at(mask: TimedMask, timestamp: int) -> BoundingBox:
    keys = mask.keyframes
    if not keys:
        return mask.bbox
    after = bisect_right(keys, timestamp, key=lambda item: item.at_ms)
    if after == 0:
        return keys[0].bbox
    if after == len(keys):
        return keys[-1].bbox
    left, right = keys[after - 1], keys[after]
    duration = right.at_ms - left.at_ms
    offset = timestamp - left.at_ms

    def mix(a: int, b: int) -> int:
        return (a * (duration - offset) + b * offset + duration // 2) // duration

    x, y = mix(left.bbox.x, right.bbox.x), mix(left.bbox.y, right.bbox.y)
    return BoundingBox(
        x=x,
        y=y,
        width=mix(left.bbox.x + left.bbox.width, right.bbox.x + right.bbox.width) - x,
        height=mix(left.bbox.y + left.bbox.height, right.bbox.y + right.bbox.height) - y,
    )


def validate_corrections(corrections: tuple[MaskCorrection, ...], metadata: MediaMetadata) -> None:
    if not corrections:
        return
    if metadata.width is None or metadata.height is None:
        raise MediaError("Video masks cannot be applied to standalone audio")
    ids, targets = set(), set()
    for correction in corrections:
        if is_fail_safe_mask(correction.event_id) or is_fail_safe_mask(correction.track_id):
            raise protected_target()
        if (
            correction.id in ids
            or (correction.event_id, correction.track_id) != (None, None)
            and (correction.event_id, correction.track_id) in targets
        ):
            raise MediaError("Duplicate correction id or replacement target")
        ids.add(correction.id)
        if correction.event_id or correction.track_id:
            targets.add((correction.event_id, correction.track_id))
        if correction.end_ms > metadata.duration_ms or not fits(
            correction, metadata.width, metadata.height
        ):
            raise MediaError("Correction lies outside the source duration or image")


def apply_frame_corrections(
    events: list[ReviewEvent],
    corrections: tuple[MaskCorrection, ...],
    frame_index: int,
    start: int,
    end: int,
    observed_ids: set[str],
    observed_tracks: set[str] | None = None,
) -> list[ReviewEvent]:
    original_ids = {event.id for event in events}
    targets = {c.event_id for c in corrections if c.event_id is not None}
    track_targets = {c.track_id for c in corrections if c.track_id is not None}
    if observed_tracks is not None:
        observed_tracks.update(
            event.track_id for event in events if event.track_id in track_targets
        )
    observed_ids.update(original_ids & targets)
    if any(is_fail_safe_mask(target) for target in targets) or any(
        (event.id in targets or event.track_id in track_targets)
        and (event.is_fail_safe or is_fail_safe_mask(event.id, event.adapter))
        for event in events
    ):
        raise protected_target()
    active_tracks = {
        c.track_id for c in corrections if c.track_id and c.start_ms < end and start < c.end_ms
    }
    scoped_removals = {c.event_id for c in corrections if c.event_id and c.operation == "remove"}
    active_removals = {
        c.event_id
        for c in corrections
        if c.event_id in scoped_removals and c.start_ms < end and start < c.end_ms
    }
    active_targets = (targets - scoped_removals) | active_removals
    result = [
        event
        for event in events
        if event.track_id not in active_tracks and event.id not in active_targets
    ]
    additions: list[tuple[MaskCorrection, ReviewEvent]] = []
    known_manual_anchors = {f"correction-{c.id}-{frame_index:06d}" for c in corrections}
    for correction in corrections:
        if (
            correction.operation == "remove"
            or correction.start_ms >= end
            or correction.end_ms <= start
        ):
            continue
        anchor = correction.event_id
        event_id = (
            anchor
            if anchor in original_ids or anchor in known_manual_anchors
            else f"correction-{correction.id}-{frame_index:06d}"
        )
        event = ReviewEvent(
            id=event_id,
            kind=correction.kind,
            start_ms=start,
            end_ms=end,
            bbox=box_at(correction, start),
            track_id=f"correction-{correction.id}",
            is_placeholder=False,
            confidence=None,
            adapter="editor-manual-mask-correction",
        )
        if event.id in targets:
            observed_ids.add(event.id)
        additions.append((correction, event))
    result.extend(
        event
        for correction, event in additions
        if event.id not in active_targets or correction.event_id == event.id
    )
    return result
