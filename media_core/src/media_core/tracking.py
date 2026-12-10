"""Small deterministic IoU baseline. Lost tracks are reported, never hidden."""

from .models import BoundingBox, Detection


def intersection_over_union(a: BoundingBox, b: BoundingBox) -> float:
    width = max(0, min(a.x + a.width, b.x + b.width) - max(a.x, b.x))
    height = max(0, min(a.y + a.height, b.y + b.height) - max(a.y, b.y))
    intersection = width * height
    return intersection / (a.width * a.height + b.width * b.height - intersection)


def expanded_box(box: BoundingBox, width: int, height: int, margin: int = 16) -> BoundingBox:
    if box.x >= width or box.y >= height:
        raise ValueError("Detection lies outside the frame")
    x, y = max(0, box.x - margin), max(0, box.y - margin)
    return BoundingBox(
        x=x,
        y=y,
        width=min(width, box.x + box.width + margin) - x,
        height=min(height, box.y + box.height + margin) - y,
    )


class IoUTracker:
    def __init__(self, threshold: float = 0.3) -> None:
        self.threshold = threshold
        self._previous: dict[str, Detection] = {}
        self._next_id = 1

    def update(self, detections: tuple[Detection, ...]) -> tuple[tuple[Detection, ...], bool]:
        available = dict(self._previous)
        current: dict[str, Detection] = {}
        for detection in detections:
            matches = [
                (intersection_over_union(detection.bbox, old.bbox), key)
                for key, old in available.items()
                if old.kind == detection.kind
            ]
            score, match = max(matches, default=(0.0, ""))
            if score >= self.threshold:
                available.pop(match)
                track_id = match
            else:
                track_id = f"track-{self._next_id:04d}"
                self._next_id += 1
            current[track_id] = detection.model_copy(update={"track_id": track_id})
        lost = bool(available)
        self._previous = current
        return tuple(current.values()), lost
