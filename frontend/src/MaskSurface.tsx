import { useRef, useState, type PointerEvent } from "react";
import type { ReviewBox } from "./api";
import {
  sourcePoint,
  transformBox,
  type Bounds,
  type Handle,
  type Point,
} from "./editorGeometry";

export type SurfaceMask = {
  id: string;
  label: string;
  box: ReviewBox;
  locked?: boolean;
  planned?: boolean;
};
type Drag = {
  id: string | null;
  handle: Handle;
  anchor: Point;
  box: ReviewBox;
  pointer: number;
  locked?: boolean;
  moving?: boolean;
};
const handles = [
  ["nw", 0, 0],
  ["n", 0.5, 0],
  ["ne", 1, 0],
  ["e", 1, 0.5],
  ["se", 1, 1],
  ["s", 0.5, 1],
  ["sw", 0, 1],
  ["w", 0, 0.5],
] as const;

export default function MaskSurface({
  bounds,
  masks,
  selected,
  drawing,
  disabled,
  onSelect,
  onEditStart,
  onChange,
  onLockedChange,
  onCancel,
}: {
  bounds: Bounds;
  masks: SurfaceMask[];
  selected: string | null;
  drawing: boolean;
  disabled?: boolean;
  onSelect: (id: string) => void;
  onEditStart?: () => void;
  onChange: (id: string | null, box: ReviewBox) => void;
  onLockedChange?: (id: string) => void;
  onCancel: () => void;
}) {
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<Drag | null>(null);
  const [ghost, setGhost] = useState<{
    id: string | null;
    box: ReviewBox;
  } | null>(null);
  function point(event: PointerEvent, clamp = false) {
    return (
      svg.current &&
      sourcePoint(
        svg.current.getBoundingClientRect(),
        bounds,
        { x: event.clientX, y: event.clientY },
        clamp,
      )
    );
  }
  function start(
    event: PointerEvent,
    mask?: SurfaceMask,
    handle: Handle = "move",
  ) {
    if (event.button !== 0 || disabled) return;
    event.stopPropagation();
    const anchor = point(event);
    if (!anchor) return;
    if (!drawing && !mask) return;
    if (!drawing && mask) onSelect(mask.id);
    const draw = drawing || !mask;
    const box = draw ? { ...anchor, width: 1, height: 1 } : mask.box;
    drag.current = {
      id: draw ? null : mask.id,
      handle: draw ? "draw" : handle,
      anchor,
      box,
      pointer: event.pointerId,
      locked: !draw && mask?.locked,
    };
    svg.current?.setPointerCapture?.(event.pointerId);
  }
  function cancel() {
    const current = drag.current;
    if (current && svg.current?.hasPointerCapture?.(current.pointer))
      svg.current.releasePointerCapture(current.pointer);
    drag.current = null;
    setGhost(null);
    onCancel();
  }
  const selectedMask = masks.find((mask) => mask.id === selected);
  const selectedBox =
    ghost?.id === selected && ghost ? ghost.box : selectedMask?.box;
  return (
    <svg
      ref={svg}
      className={`editor-overlay${drawing ? " drawing" : ""}`}
      viewBox={`0 0 ${bounds.width} ${bounds.height}`}
      aria-label="Maski na obrazie"
      onPointerDown={(event) => start(event)}
      onPointerMove={(event) => {
        const current = drag.current,
          next = point(event, true);
        if (current && next && !current.locked) {
          if (
            !current.moving &&
            Math.abs(next.x - current.anchor.x) +
              Math.abs(next.y - current.anchor.y) >
              1
          ) {
            current.moving = true;
            onEditStart?.();
          }
          setGhost({
            id: current.id,
            box: transformBox(
              current.box,
              current.anchor,
              next,
              current.handle,
              bounds,
            ),
          });
        }
      }}
      onPointerUp={(event) => {
        const current = drag.current,
          next = point(event, true);
        if (!current || !next) return;
        const changed =
          Math.abs(next.x - current.anchor.x) +
            Math.abs(next.y - current.anchor.y) >
          1;
        if (changed && current.locked && current.id)
          onLockedChange?.(current.id);
        else if (changed)
          onChange(
            current.id,
            transformBox(
              current.box,
              current.anchor,
              next,
              current.handle,
              bounds,
            ),
          );
        cancel();
      }}
      onPointerCancel={cancel}
      onKeyDown={(event) => {
        if (event.key === "Escape" && (drag.current || drawing)) {
          event.stopPropagation();
          cancel();
        }
      }}
    >
      {masks.map((mask) => (
        <rect
          key={mask.id}
          data-mask-id={mask.id}
          role="button"
          tabIndex={disabled ? -1 : 0}
          aria-label={mask.label}
          aria-pressed={selected === mask.id}
          className={`editor-box${selected === mask.id ? " selected" : ""}${mask.locked ? " locked protected" : ""}${mask.planned ? " planned" : ""}`}
          {...(ghost?.id === mask.id ? ghost.box : mask.box)}
          onPointerDown={(event) => start(event, mask)}
          onKeyDown={(event) => {
            if (!disabled && ["Enter", " "].includes(event.key)) {
              event.preventDefault();
              event.stopPropagation();
              onSelect(mask.id);
            }
          }}
        />
      ))}
      {selectedBox &&
        selectedMask &&
        !drawing &&
        !disabled &&
        handles.map(([handle, x, y]) => (
          <circle
            key={handle}
            data-handle={handle}
            className={`editor-handle handle-${handle}`}
            cx={selectedBox.x + selectedBox.width * x}
            cy={selectedBox.y + selectedBox.height * y}
            r={Math.max(4, bounds.width * 0.007)}
            onPointerDown={(event) => start(event, selectedMask, handle)}
          />
        ))}
      {ghost && !ghost.id && (
        <rect
          className="editor-box selected"
          {...ghost.box}
          pointerEvents="none"
        />
      )}
    </svg>
  );
}
