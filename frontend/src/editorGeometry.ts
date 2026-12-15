import type { ReviewBox } from "./api";

export type Point = { x: number; y: number };
export type Bounds = { width: number; height: number };
export type Handle =
  "move" | "draw" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w" | "nw";
export type Keyframe = { at_ms: number; bbox: ReviewBox };
export const limit = (value: number, min: number, max: number) =>
  Math.min(max, Math.max(min, value));

export function sourcePoint(
  view: Bounds & { left: number; top: number },
  source: Bounds,
  position: Point,
  clamp = false,
): Point | null {
  const scale = Math.min(
    view.width / source.width,
    view.height / source.height,
  );
  if (!scale) return null;
  const x =
    (position.x - view.left - (view.width - source.width * scale) / 2) / scale;
  const y =
    (position.y - view.top - (view.height - source.height * scale) / 2) / scale;
  if (!clamp && (x < 0 || y < 0 || x > source.width || y > source.height))
    return null;
  return {
    x: Math.round(limit(x, 0, source.width)),
    y: Math.round(limit(y, 0, source.height)),
  };
}

export function transformBox(
  box: ReviewBox,
  from: Point,
  to: Point,
  handle: Handle,
  bounds: Bounds,
): ReviewBox {
  const dx = to.x - from.x,
    dy = to.y - from.y;
  if (handle === "move")
    return {
      ...box,
      x: limit(box.x + dx, 0, bounds.width - box.width),
      y: limit(box.y + dy, 0, bounds.height - box.height),
    };
  if (handle === "draw") {
    const x = Math.min(from.x, to.x, bounds.width - 1);
    const y = Math.min(from.y, to.y, bounds.height - 1);
    return {
      x,
      y,
      width: Math.max(1, Math.abs(dx)),
      height: Math.max(1, Math.abs(dy)),
    };
  }
  let { x, y } = box;
  let right = x + box.width,
    bottom = y + box.height;
  if (handle.includes("w")) x = limit(x + dx, 0, right - 1);
  if (handle.includes("e")) right = limit(right + dx, x + 1, bounds.width);
  if (handle.includes("n")) y = limit(y + dy, 0, bottom - 1);
  if (handle.includes("s")) bottom = limit(bottom + dy, y + 1, bounds.height);
  return { x, y, width: right - x, height: bottom - y };
}

export function boxAt(
  bbox: ReviewBox,
  keys: Keyframe[] | undefined,
  at: number,
): ReviewBox {
  if (!keys?.length) return bbox;
  const rightIndex = keys.findIndex((key) => key.at_ms > at);
  if (rightIndex === 0) return keys[0].bbox;
  if (rightIndex === -1) return keys[keys.length - 1].bbox;
  const left = keys[rightIndex - 1],
    right = keys[rightIndex];
  const a = left.bbox,
    b = right.bbox;
  const duration = right.at_ms - left.at_ms;
  const offset = at - left.at_ms;
  const mix = (x: number, y: number) =>
    Math.floor(
      (x * (duration - offset) + y * offset + Math.floor(duration / 2)) /
        duration,
    );
  const x = mix(a.x, b.x),
    y = mix(a.y, b.y);
  return {
    x,
    y,
    width: mix(a.x + a.width, b.x + b.width) - x,
    height: mix(a.y + a.height, b.y + b.height) - y,
  };
}
