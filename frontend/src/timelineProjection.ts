import type { Review } from "./api";

export type ReviewEvent = Review["events"][number];
export const kinds = {
  FACE: "Twarz",
  PLATE: "Tablica",
  TEXT: "Tekst",
  AUDIO_PII: "Dane w mowie",
  VOICE: "Transformacja głosu",
};
export const seconds = (value: number) => `${(value / 1000).toFixed(3)} s`;
export const isProtected = (event: ReviewEvent) =>
  event.is_fail_safe ||
  event.id.startsWith("safe-frame-") ||
  event.adapter === "conservative-full-frame-on-uncertainty";

export const lanes = {
  FACE: "Twarze",
  TEXT: "Tekst",
  PLATE: "Tablice",
  AUDIO: "Głos i dane w mowie",
  UNCERTAIN: "Niepewność",
} as const;
export type Lane = keyof typeof lanes;
export type Segment = {
  id: string;
  lane: Lane;
  label: string;
  start: number;
  end: number;
  events: ReviewEvent[];
  keyframes?: number[];
};

const byTime = (a: ReviewEvent, b: ReviewEvent) =>
  a.start_ms - b.start_ms || a.end_ms - b.end_ms || a.id.localeCompare(b.id);

export const MAX_REVIEW_MS = 30_000;

function splitProtected(segment: Segment): Segment[] {
  if (
    !isProtected(segment.events[0]) ||
    segment.end - segment.start <= MAX_REVIEW_MS
  )
    return [segment];
  const result: Segment[] = [];
  for (let start = segment.start; start < segment.end;) {
    const limit = Math.min(start + MAX_REVIEW_MS, segment.end);
    const end =
      limit === segment.end
        ? limit
        : segment.events.reduce(
            (previous, event) =>
              event.end_ms > start && event.end_ms <= limit
                ? Math.max(previous, event.end_ms)
                : previous,
            start,
          ) || limit;
    const boundary = end > start ? end : limit;
    result.push({
      ...segment,
      id: `${segment.id}:${start}`,
      start,
      end: boundary,
      events: segment.events.filter(
        (event) => event.start_ms < boundary && start < event.end_ms,
      ),
    });
    start = boundary;
  }
  return result;
}

export function projectTimeline(events: ReviewEvent[]) {
  const sorted = [...events].sort(byTime);
  const segments: Segment[] = [];
  const last = new Map<string, Segment>();
  const maxEnd: number[] = [];
  for (const event of sorted) {
    maxEnd.push(Math.max(maxEnd.at(-1) ?? 0, event.end_ms));
    const protectedMask = isProtected(event);
    const lane = protectedMask
      ? "UNCERTAIN"
      : event.kind === "VOICE" || event.kind === "AUDIO_PII"
        ? "AUDIO"
        : event.kind;
    const key = protectedMask
      ? "full-frame"
      : event.track_id
        ? JSON.stringify([
            event.kind,
            event.track_id,
            event.adapter,
            event.is_placeholder,
          ])
        : null;
    const previous = key === null ? undefined : last.get(key);
    if (previous && event.start_ms <= previous.end) {
      previous.end = Math.max(previous.end, event.end_ms);
      previous.events.push(event);
      if (protectedMask && event.id.endsWith("-static-background"))
        previous.label = "Chroniony zakres · tło zastępcze";
    } else {
      const segment: Segment = {
        id: event.id,
        lane,
        label: protectedMask
          ? event.id.endsWith("-static-background")
            ? "Chroniony zakres · tło zastępcze"
            : "Pełna maska bezpieczeństwa"
          : kinds[event.kind],
        start: event.start_ms,
        end: event.end_ms,
        events: [event],
      };
      segments.push(segment);
      if (key !== null) last.set(key, segment);
    }
    if (
      !protectedMask &&
      event.kind === "VOICE" &&
      event.adapter.endsWith("-uncertain")
    ) {
      segments.push({
        id: `uncertain:${event.id}`,
        lane: "UNCERTAIN",
        label: "Niepewny mówca",
        start: event.start_ms,
        end: event.end_ms,
        events: [event],
      });
    }
  }
  return {
    segments: segments
      .flatMap(splitProtected)
      .sort((a, b) => a.start - b.start),
    sorted,
    maxEnd,
  };
}

export function activeEvents(
  { sorted, maxEnd }: ReturnType<typeof projectTimeline>,
  time: number,
) {
  let low = 0;
  let high = sorted.length;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    if (sorted[mid].start_ms <= time) low = mid + 1;
    else high = mid;
  }
  const active = [];
  for (let i = low - 1; i >= 0 && maxEnd[i] > time; i--) {
    if (sorted[i].end_ms > time) active.push(sorted[i]);
  }
  return active.reverse();
}
