import type { MaskCorrection } from "./api";
import { boxAt } from "./editorGeometry";

export type Interval = { start: number; end: number };
export type EditorMask = MaskCorrection & { protectedId?: string };
export type ProtectedPlan = Interval & {
  id: string;
  operation: "remove" | "replace";
};
export type Grant = Interval & {
  id: string;
  segmentId: string;
  receipt: string;
  deadline: number;
  watched: boolean;
};
export type EditorDraft = {
  masks: EditorMask[];
  protectedPlans: ProtectedPlan[];
};
export type History = {
  past: EditorDraft[];
  present: EditorDraft;
  future: EditorDraft[];
};

export function stepHistory(history: History, redo: boolean): History {
  const { past, present, future } = history;
  const next = redo ? future[0] : past.at(-1);
  if (!next) return history;
  return redo
    ? { past: [...past, present], present: next, future: future.slice(1) }
    : { past: past.slice(0, -1), present: next, future: [present, ...future] };
}

export function applyPlan(
  draft: EditorDraft,
  plan: ProtectedPlan,
  masks = draft.masks,
): EditorDraft {
  return {
    masks,
    protectedPlans: [
      ...draft.protectedPlans.filter((current) => current.id !== plan.id),
      plan,
    ].sort((a, b) => a.start - b.start),
  };
}

export function inside(time: number, interval: Interval) {
  return interval.start <= time && time < interval.end;
}

export function contains(outer: Interval, inner: Interval) {
  return (
    outer.start <= inner.start &&
    inner.start < inner.end &&
    inner.end <= outer.end
  );
}

export function freeInterval(
  segment: Interval,
  at: number,
  plans: Interval[],
): Interval {
  let { start, end } = segment;
  for (const plan of plans) {
    if (plan.end <= at) start = Math.max(start, plan.end);
    if (plan.start > at) end = Math.min(end, plan.start);
  }
  return { start, end };
}

export function grantReady(grant: Grant | undefined, now: number) {
  return !!grant && grant.deadline > now && grant.watched;
}

export function resizeTimedMask(
  mask: EditorMask,
  start: number,
  end: number,
): EditorMask {
  const keys = mask.keyframes ?? [];
  const kept = keys.filter((key) => key.at_ms >= start && key.at_ms < end);
  if (keys.length && start > mask.start_ms && kept[0]?.at_ms !== start)
    kept.unshift({ at_ms: start, bbox: boxAt(mask.bbox, keys, start) });
  if (keys.length && end < mask.end_ms && kept.at(-1)?.at_ms !== end - 1)
    kept.push({ at_ms: end - 1, bbox: boxAt(mask.bbox, keys, end - 1) });
  return {
    ...mask,
    start_ms: start,
    end_ms: end,
    ...(keys.length ? { keyframes: kept } : {}),
  };
}

export function ordinaryChanges(previous: EditorMask[], current: EditorMask[]) {
  const before = new Map(previous.map((mask) => [mask.id, mask]));
  const changed = current.flatMap((mask) => {
    const old = before.get(mask.id);
    before.delete(mask.id);
    if (JSON.stringify(old) === JSON.stringify(mask)) return [];
    const operation =
      mask.operation === "remove"
        ? "Usunięcie zwykłej maski"
        : old || mask.event_id || mask.track_id
          ? "Zmiana zwykłej maski"
          : "Dodanie zwykłej maski";
    return [{ id: mask.id, start: mask.start_ms, end: mask.end_ms, operation }];
  });
  return [
    ...changed,
    ...Array.from(before.values(), (mask) => ({
      id: mask.id,
      start: mask.start_ms,
      end: mask.end_ms,
      operation: "Wycofanie zwykłej korekty",
    })),
  ];
}
export function protectedPayload(
  draft: EditorDraft,
  grants: Grant[],
  now: number,
) {
  return draft.protectedPlans.map((plan) => {
    const grant = grants.find((item) => item.id === plan.id);
    if (!grant || !grantReady(grant, now))
      throw new Error(
        "Odtwórz do końca każdy chroniony fragment z ważnym dostępem.",
      );
    return {
      start_ms: plan.start,
      end_ms: plan.end,
      grant_start_ms: grant.start,
      grant_end_ms: grant.end,
      receipt: grant.receipt,
      decision: plan.operation,
      timed_boxes: draft.masks
        .filter((mask) => mask.protectedId === plan.id)
        .map((mask) => ({
          start_ms: mask.start_ms,
          end_ms: mask.end_ms,
          bbox: mask.bbox,
          keyframes: mask.keyframes,
        })),
    };
  });
}
