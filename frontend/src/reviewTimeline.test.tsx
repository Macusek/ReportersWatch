import { expect, it } from "vitest";
import {
  activeEvents,
  projectTimeline,
  type ReviewEvent,
} from "./timelineProjection";

function frame(
  id: string,
  start: number,
  end: number,
  override: Partial<ReviewEvent> = {},
): ReviewEvent {
  return {
    id,
    start_ms: start,
    end_ms: end,
    kind: "FACE",
    track_id: "face-01",
    bbox: { x: start % 300, y: 10, width: 30, height: 40 },
    is_placeholder: false,
    adapter: "yunet",
    ...override,
  };
}

it("projects 100 variable PTS intervals into one segment and preserves IDs and boxes", () => {
  let time = 0;
  const events = Array.from({ length: 100 }, (_, i) => {
    const end = time + (i % 3 === 0 ? 77 : 31);
    const event = frame(`f-${i}`, time, end);
    time = end;
    return event;
  });
  const index = projectTimeline([...events].reverse());
  expect(index.segments).toHaveLength(1);
  expect(index.segments[0].events).toEqual(events);
  expect(index.segments[0].end).toBe(time);
  expect(activeEvents(index, 76.99)).toEqual([events[0]]);
  expect(activeEvents(index, 77)).toEqual([events[1]]);
});

it("keeps all 418 variable-PTS frames from 3.792 to 17.553 in one protected interval", () => {
  const protectedFrames = Array.from({ length: 418 }, (_, index) => {
    const boundary = (n: number) => 3792 + Math.floor((n * 13761) / 418);
    return frame(`safe-frame-${index}`, boundary(index), boundary(index + 1));
  });
  const { segments } = projectTimeline(protectedFrames);
  expect(segments).toHaveLength(1);
  expect(segments[0]).toMatchObject({
    start: 3792,
    end: 17553,
    events: protectedFrames,
  });
});

it("splits a long protected interval at real frame boundaries and does not bridge a gap", () => {
  const frameCount = 100;
  const events = Array.from({ length: frameCount }, (_, index) =>
    frame(`safe-frame-${index}`, index * 413, (index + 1) * 413),
  );
  events.push(frame("safe-frame-later", 42000, 43000));
  const { segments } = projectTimeline(events);
  expect(segments.map(({ start, end }) => [start, end])).toEqual([
    [0, 29736],
    [29736, 41300],
    [42000, 43000],
  ]);
  expect(segments.flatMap((segment) => segment.events)).toEqual(events);
});

it("keeps actual gaps, independent events, categories, tracks and protected intervals distinct", () => {
  const items = [
    frame("a", 0, 40),
    frame("b", 50, 80),
    frame("other-person", 50, 80, { track_id: "face-02" }),
    frame("text", 50, 80, { kind: "TEXT" }),
    frame("untracked1", 0, 40, { track_id: null }),
    frame("untracked2", 40, 80, { track_id: null }),
    frame("safe-frame-a", 75, 96),
    frame("protected-b", 96, 130, { is_fail_safe: true }),
    frame("safe-frame-c", 133, 140),
    frame("voice", 85, 140, {
      kind: "VOICE",
      track_id: null,
      adapter: "pitch-uncertain",
    }),
  ];
  const index = projectTimeline(items);
  expect(
    index.segments.filter((segment) => segment.lane === "FACE"),
  ).toHaveLength(5);
  expect(
    index.segments.filter((segment) => segment.lane === "TEXT"),
  ).toHaveLength(1);
  expect(
    index.segments.filter((segment) => segment.lane === "AUDIO"),
  ).toHaveLength(1);
  expect(
    index.segments
      .filter((segment) => segment.lane === "UNCERTAIN")
      .map(({ start, end }) => [start, end]),
  ).toEqual([
    [75, 130],
    [85, 140],
    [133, 140],
  ]);
  expect(activeEvents(index, 96)).toEqual([items[9], items[7]]);
});
