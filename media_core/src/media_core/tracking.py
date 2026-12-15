"""Bounded local tracking. Unresolved tracks keep full-frame protection."""

from dataclasses import dataclass, field

import cv2
import numpy as np

from .diagnostics import MediaError, MediaErrorCode
from .models import BoundingBox, Detection


def intersection_over_union(a: BoundingBox, b: BoundingBox) -> float:
    width = max(0, min(a.x + a.width, b.x + b.width) - max(a.x, b.x))
    height = max(0, min(a.y + a.height, b.y + b.height) - max(a.y, b.y))
    intersection = width * height
    return intersection / (a.width * a.height + b.width * b.height - intersection)


def expanded_box(
    box: BoundingBox, width: int, height: int, margin: int = 16, alignment: int = 1
) -> BoundingBox:
    if box.x >= width or box.y >= height:
        raise ValueError("Detection lies outside the frame")
    x = max(0, (box.x - margin) // alignment * alignment)
    y = max(0, (box.y - margin) // alignment * alignment)
    right = (box.x + box.width + margin + alignment - 1) // alignment * alignment
    bottom = (box.y + box.height + margin + alignment - 1) // alignment * alignment
    return BoundingBox(
        x=x,
        y=y,
        width=min(width, right) - x,
        height=min(height, bottom) - y,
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


MAX_LOCAL_TRACKS = 64
RECOVERY_WINDOW_MS = 1800
RECOVERY_MIN_SCORE = 0.8
EDGE_QUIET_MS = 500
FACE_HISTORY_SIZE = 24


@dataclass
class EdgeEvidence:
    edge: str
    last: BoundingBox
    sweep: BoundingBox
    observed_ms: int
    measurements: int
    travel: float
    interrupted: bool = False


@dataclass
class LocalTrack:
    box: BoundingBox
    trusted_box: BoundingBox
    appearance: np.ndarray
    seen_ms: int
    trusted_ms: int
    kind: str = "FACE"
    velocity: tuple[float, float] = (0, 0)
    # None means visible and trusted, 0 or 1 counts consecutive recovery observations.
    recovery: int | None = None
    departure: int = 0
    boundary: str | None = None
    edge_evidence: EdgeEvidence | None = None
    face_views: list[tuple[BoundingBox, np.ndarray]] = field(default_factory=list)

    def remember(self, box: BoundingBox, appearance: np.ndarray) -> None:
        if any(
            intersection_over_union(box, previous) >= 0.6
            and np.mean(np.abs(appearance - view)) < 12
            for previous, view in self.face_views
        ):
            return
        self.face_views.append((box, appearance))
        if len(self.face_views) > FACE_HISTORY_SIZE:
            self.face_views.pop(0)

    def agrees_with_view(self, box: BoundingBox, appearance: np.ndarray) -> bool:
        return any(
            intersection_over_union(box, previous) >= 0.5
            and np.mean(np.abs(appearance - view)) <= 22
            for previous, view in self.face_views
        )

    def prediction(self, now: int) -> BoundingBox:
        dt = min(now - self.seen_ms, 250)
        dx = max(-self.box.width / 2, min(self.box.width / 2, dt * self.velocity[0]))
        dy = max(-self.box.height / 2, min(self.box.height / 2, dt * self.velocity[1]))
        return self.box.model_copy(
            update={"x": max(0, self.box.x + round(dx)), "y": max(0, self.box.y + round(dy))}
        )


def covering_box(box: BoundingBox, previous: BoundingBox) -> BoundingBox:
    x, y = min(box.x, previous.x), min(box.y, previous.y)
    return BoundingBox(
        x=x,
        y=y,
        width=max(box.x + box.width, previous.x + previous.width) - x,
        height=max(box.y + box.height, previous.y + previous.height) - y,
    )


def box_contains(outer: BoundingBox, inner: BoundingBox) -> bool:
    return (
        outer.x <= inner.x
        and outer.y <= inner.y
        and inner.x + inner.width <= outer.x + outer.width
        and inner.y + inner.height <= outer.y + outer.height
    )


def _appearance(pixels: np.ndarray, box: BoundingBox) -> np.ndarray:
    patch = pixels[box.y : box.y + box.height, box.x : box.x + box.width]
    thumbnail = cv2.resize(patch, (16, 16), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(thumbnail, cv2.COLOR_BGR2GRAY).astype(np.int16)


def contained_region(previous: BoundingBox, observed: BoundingBox) -> bool:
    """Sparse-page and line OCR can return different boxes for identical ink."""
    smaller, larger = sorted((previous, observed), key=lambda box: box.width * box.height)
    overlap = max(
        0, min(smaller.x + smaller.width, larger.x + larger.width) - max(smaller.x, larger.x)
    ) * max(0, min(smaller.y + smaller.height, larger.y + larger.height) - max(smaller.y, larger.y))
    return (
        smaller.width >= 0.75 * larger.width
        and overlap >= 0.85 * smaller.width * smaller.height
        and abs((smaller.y + smaller.height / 2) - (larger.y + larger.height / 2))
        <= 0.25 * larger.height
    )


class _RecoveringTracker:
    """Motion and appearance continuity within a shot, with no identity matching."""

    track_prefix = "face"
    recovery_window_ms = RECOVERY_WINDOW_MS
    recovery_min_score = RECOVERY_MIN_SCORE
    require_detection = True
    corroborate_ocr = False

    def __init__(self) -> None:
        self._tracks: dict[str, LocalTrack] = {}
        self._next_id = 1
        self._expired_gap = False
        self._exit_guards: dict[str, BoundingBox] = {}
        self._previous_gray: np.ndarray | None = None

    def update(
        self,
        detections: tuple[Detection, ...],
        now: int,
        pixels: np.ndarray,
        *,
        edge_candidates: tuple[Detection, ...] | None = None,
    ) -> tuple[tuple[Detection, ...], bool]:
        if len(detections) > MAX_LOCAL_TRACKS:
            raise MediaError(
                "Per-frame detection budget exceeded", code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
            )
        appearances = [_appearance(pixels, detection.bbox) for detection in detections]
        previous_gray = self._previous_gray
        if edge_candidates is not None:
            height, width = pixels.shape[:2]
            scale = min(1.0, 640 / max(height, width))
            self._previous_gray = cv2.cvtColor(
                cv2.resize(
                    pixels,
                    (round(width * scale), round(height * scale)),
                    interpolation=cv2.INTER_AREA,
                ),
                cv2.COLOR_BGR2GRAY,
            )
        candidates: dict[str, list[int]] = {}
        stable_ocr: set[str] = set()
        owners: list[list[str]] = [[] for _ in detections]
        for key, track in tuple(self._tracks.items()):
            window = 3200 if edge_candidates is not None else self.recovery_window_ms
            if track.recovery is not None and now - track.trusted_ms > window:
                # Unknown exits and distant returns cannot be proved by this local tracker.
                self._expired_gap = True
                del self._tracks[key]
                continue
            predicted = track.prediction(now)
            if (
                self.corroborate_ocr
                and detections
                and np.mean(np.abs(track.appearance - _appearance(pixels, track.trusted_box))) <= 8
            ):
                stable_ocr.add(key)
            candidates[key] = [
                i
                for i, detection in enumerate(detections)
                if detection.kind == track.kind
                and (
                    (
                        max(
                            intersection_over_union(detection.bbox, track.box),
                            intersection_over_union(detection.bbox, predicted),
                        )
                        >= 0.30
                        and np.mean(np.abs(track.appearance - appearances[i]))
                        <= (38 if track.recovery is None else 22)
                    )
                    or (key in stable_ocr and contained_region(track.trusted_box, detection.bbox))
                    or (
                        edge_candidates is not None
                        and detection.confidence >= self.recovery_min_score
                        and intersection_over_union(detection.bbox, track.box) >= 0.30
                        and track.agrees_with_view(detection.bbox, appearances[i])
                    )
                )
            ]
            for i in candidates[key]:
                owners[i].append(key)

        tracked = []
        for key, track in tuple(self._tracks.items()):
            matches = candidates[key]
            if (
                len(matches) != 1
                or len(owners[matches[0]]) != 1
                or (
                    track.recovery is not None
                    and detections[matches[0]].confidence < self.recovery_min_score
                    and not (
                        key in stable_ocr
                        and detections[matches[0]].confidence >= 0.5
                        and contained_region(track.trusted_box, detections[matches[0]].bbox)
                    )
                )
            ):
                if (
                    not matches
                    and previous_gray is not None
                    and self._previous_gray is not None
                    and edge_candidates is not None
                ):
                    exit_box = observe_edge_exit(
                        track,
                        edge_candidates,
                        detections,
                        now,
                        pixels.shape[:2],
                        previous_gray,
                        self._previous_gray,
                    )
                    if exit_box is not None:
                        edge, sweep = exit_box
                        self._guard_exit(edge, sweep, pixels)
                        del self._tracks[key]
                        continue
                if not matches and track.boundary and track.departure >= 2:
                    if (
                        not any(
                            face.kind == "FACE"
                            and intersection_over_union(face.bbox, track.box) > 0
                            for face in detections
                        )
                        and now - track.trusted_ms >= 180
                    ):
                        self._guard_exit(track.boundary, track.box, pixels)
                        del self._tracks[key]
                        continue
                else:
                    track.departure = 0
                    track.boundary = None
                track.recovery = 0
                continue
            i = matches[0]
            detection = detections[i]
            box, previous = detection.bbox, track.box
            dt = max(1, now - track.seen_ms)
            track.velocity = (
                ((box.x - previous.x) + (box.width - previous.width) / 2) / dt,
                ((box.y - previous.y) + (box.height - previous.height) / 2) / dt,
            )
            if self.require_detection:
                edge = outbound_edge(box, track.velocity, pixels.shape[:2])
                if edge and detection.confidence >= self.recovery_min_score:
                    track.departure = track.departure + 1 if edge == track.boundary else 1
                    track.boundary = edge
                else:
                    track.departure = 0
                    track.boundary = None
            track.box = box
            track.seen_ms = now
            if track.recovery == 0:
                track.recovery = 1
            else:
                track.recovery = None
                track.edge_evidence = None
                track.trusted_ms = now
                track.trusted_box = box
                track.appearance = appearances[i]
                if edge_candidates is not None and detection.confidence >= self.recovery_min_score:
                    track.remember(box, appearances[i])
            tracked.append(
                detection.model_copy(update={"track_id": key, "bbox": covering_box(box, previous)})
            )

        for i, detection in enumerate(detections):
            if owners[i]:
                continue
            guarded = any(
                box_contains(guard, detection.bbox) for guard in self._exit_guards.values()
            )
            if edge_candidates is not None and any(
                track.recovery is not None
                and track.face_views
                and (
                    intersection_over_union(detection.bbox, track.trusted_box) >= 0.38
                    or (
                        guarded
                        and intersection_over_union(detection.bbox, track.trusted_box) >= 0.22
                        and any(
                            box_contains(guard, track.trusted_box)
                            for guard in self._exit_guards.values()
                        )
                    )
                )
                for track in self._tracks.values()
            ):
                # The frame is already protected. Avoid a competing duplicate at
                # the same location while a trusted trajectory is unresolved.
                continue
            if len(self._tracks) >= MAX_LOCAL_TRACKS:
                raise MediaError(
                    "Local tracking budget exceeded", code=MediaErrorCode.RESOURCE_BUDGET_EXCEEDED
                )
            key = f"{self.track_prefix}-{self._next_id:04d}"
            self._next_id += 1
            new = LocalTrack(
                detection.bbox, detection.bbox, appearances[i], now, now, detection.kind
            )
            if edge_candidates is not None and detection.confidence >= self.recovery_min_score:
                new.remember(detection.bbox, appearances[i])
            self._tracks[key] = new
            tracked.append(detection.model_copy(update={"track_id": key}))
        uncertain = (
            self._expired_gap
            or (self.require_detection and not tracked)
            or any(track.recovery is not None for track in self._tracks.values())
        )
        return tuple(tracked), uncertain

    def exit_guards(self) -> tuple[BoundingBox, ...]:
        return tuple(self._exit_guards.values())

    def _guard_exit(self, edge: str, sweep: BoundingBox, pixels: np.ndarray) -> None:
        # A directional exit retains a mask at the departure site. A second
        # independent visible face is still required to release full masking.
        height, width = pixels.shape[:2]
        box = expanded_box(sweep, width, height, max(sweep.width, sweep.height) // 2)
        # Cover the full corridor to the edge, including the path between observations.
        if edge == "left":
            box = box.model_copy(update={"x": 0, "width": box.x + box.width})
        elif edge == "right":
            box = box.model_copy(update={"width": width - box.x})
        elif edge == "top":
            box = box.model_copy(update={"y": 0, "height": box.y + box.height})
        else:
            box = box.model_copy(update={"height": height - box.y})
        if edge in self._exit_guards:
            box = covering_box(box, self._exit_guards[edge])
        self._exit_guards[edge] = box


def observe_edge_exit(
    track: LocalTrack,
    candidates: tuple[Detection, ...],
    visible_faces: tuple[Detection, ...],
    now: int,
    shape: tuple[int, int],
    previous_gray: np.ndarray,
    gray: np.ndarray,
) -> tuple[str, BoundingBox] | None:
    evidence = track.edge_evidence
    reference = evidence.last if evidence else track.box
    height, width = shape
    touching = []
    for candidate in candidates:
        box = candidate.bbox
        tighter = (
            evidence is not None
            and reference.x <= box.x
            and reference.y <= box.y
            and box.x + box.width <= reference.x + reference.width
            and box.y + box.height <= reference.y + reference.height
        )
        if intersection_over_union(box, reference) < 0.38 and not tighter:
            continue
        edges = []
        if box.x <= 2:
            edges.append("left")
        if box.y <= 2:
            edges.append("top")
        if box.x + box.width >= width - 2:
            edges.append("right")
        if box.y + box.height >= height - 2:
            edges.append("bottom")
        if evidence:
            edges = [edge for edge in edges if edge == evidence.edge]
        touching.extend((edge, box) for edge in edges)

    overlapping_face = any(
        intersection_over_union(reference, face.bbox) > 0.1 for face in visible_faces
    )
    if overlapping_face:
        if evidence is not None:
            evidence.interrupted = True
        return None
    if touching:
        edge, box = max(touching, key=lambda match: intersection_over_union(reference, match[1]))
        for other_edge, other_box in touching:
            if other_edge != edge or intersection_over_union(box, other_box) < 0.45:
                if evidence is not None:
                    evidence.interrupted = True
                return None
            box = covering_box(box, other_box)
        distance = outward_motion(previous_gray, gray, reference, shape, edge)
        if evidence is None:
            if distance > 0:
                track.edge_evidence = EdgeEvidence(
                    edge, box, covering_box(track.box, box), now, 1, distance
                )
        else:
            evidence.last = box
            evidence.sweep = covering_box(evidence.sweep, box)
            evidence.observed_ms = now
            if distance > 0:
                evidence.measurements += 1
                evidence.travel += distance
                evidence.interrupted = False
        return None

    if evidence is None or evidence.interrupted or now - evidence.observed_ms < EDGE_QUIET_MS:
        return None
    vertical = evidence.edge in ("top", "bottom")
    seen_span = evidence.last.height if vertical else evidence.last.width
    swept_span = evidence.sweep.height if vertical else evidence.sweep.width
    if evidence.measurements >= 3 and evidence.travel >= 16 and seen_span <= 0.67 * swept_span:
        return evidence.edge, evidence.sweep
    return None


def outward_motion(
    previous: np.ndarray,
    current: np.ndarray,
    reference: BoundingBox,
    shape: tuple[int, int],
    edge: str,
) -> float:
    height, width = shape
    small_height, small_width = previous.shape
    x0 = reference.x * small_width // width
    x1 = (reference.x + reference.width) * small_width // width
    y0 = reference.y * small_height // height
    y1 = (reference.y + reference.height) * small_height // height
    crop = previous[y0:y1, x0:x1]
    if min(crop.shape) < 12:
        return 0
    points = cv2.goodFeaturesToTrack(crop, 64, 0.01, 5)
    if points is None or len(points) < 12:
        return 0
    points += (x0, y0)
    moved, found, _ = cv2.calcOpticalFlowPyrLK(
        previous, current, points, None, winSize=(25, 25), maxLevel=3
    )
    if moved is None:
        return 0
    returned, recovered, _ = cv2.calcOpticalFlowPyrLK(
        current, previous, moved, None, winSize=(25, 25), maxLevel=3
    )
    if returned is None:
        return 0
    consistent = (
        found[:, 0]
        & recovered[:, 0]
        & (np.linalg.norm(returned[:, 0] - points[:, 0], axis=1) < 1.5)
    )
    displacement = (moved - points)[consistent.astype(bool), 0]
    if len(displacement) < max(10, len(points) // 5):
        return 0
    axis = 0 if edge in ("left", "right") else 1
    outward = displacement[:, axis]
    if edge in ("left", "top"):
        outward = -outward
    if np.mean(outward > 2) < 0.70:
        return 0
    return float(np.median(outward))


def outbound_edge(
    box: BoundingBox, velocity: tuple[float, float], shape: tuple[int, int]
) -> str | None:
    height, width = shape
    dx, dy = velocity
    if box.x <= 2 and dx < -0.035:
        return "left"
    if box.x + box.width >= width - 2 and dx > 0.035:
        return "right"
    if box.y <= 2 and dy < -0.035:
        return "top"
    if box.y + box.height >= height - 2 and dy > 0.035:
        return "bottom"
    return None


class RecoveringFaceTracker(_RecoveringTracker):
    """Keep unknown face gaps and boundary departures protected."""

    def boundary_search(self, width: int, height: int) -> tuple[BoundingBox, ...]:
        regions = []
        for track in self._tracks.values():
            box = track.box
            margin = max(16, min(box.width, box.height) // 3)
            if min(box.x, box.y, width - box.x - box.width, height - box.y - box.height) <= margin:
                regions.append(box)
            if len(regions) == 2:
                break
        return tuple(regions)


class RecoveringTextTracker(_RecoveringTracker):
    """Keep OCR gaps independent of faces and require two unique local matches."""

    track_prefix = "text"
    recovery_window_ms = 3000
    recovery_min_score = 0.65
    require_detection = False
    corroborate_ocr = True
