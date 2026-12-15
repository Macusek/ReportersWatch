import { memo, useMemo, useRef, useState, type CSSProperties } from "react";
import type { Review } from "./api";
import { limit } from "./editorGeometry";
import type { Interval } from "./editorSession";
import {
  isProtected,
  kinds,
  lanes,
  seconds,
  type ReviewEvent,
  type Segment,
} from "./timelineProjection";

const SEGMENTS_PER_PAGE = 48;
const EVENTS_PER_PAGE = 24;
const laneOrder = Object.entries(lanes) as [keyof typeof lanes, string][];
type Edge = "start" | "end";

function TrimHandle({
  edge,
  segment,
  duration,
  onTrim,
}: {
  edge: Edge;
  segment: Segment;
  duration: number;
  onTrim: (segment: Segment, edge: Edge, time: number) => void;
}) {
  const drag = useRef<{ x: number; width: number } | null>(null);
  const [offset, setOffset] = useState(0);
  const label = edge === "start" ? "początek" : "koniec";
  return (
    <button
      type="button"
      className={`editor-trim trim-${edge}`}
      aria-label={`Przesuń ${label} segmentu`}
      title={`Przesuń ${label} segmentu · strzałki`}
      style={{ translate: `${offset}px 0` }}
      onPointerDown={(event) => {
        if (event.button !== 0) return;
        const width = event.currentTarget
          .closest(".review-track-bars")
          ?.getBoundingClientRect().width;
        if (!width) return;
        drag.current = { x: event.clientX, width };
        event.currentTarget.setPointerCapture?.(event.pointerId);
      }}
      onPointerMove={(event) => {
        if (drag.current) setOffset(event.clientX - drag.current.x);
      }}
      onPointerUp={(event) => {
        const origin = drag.current;
        if (origin && Math.abs(event.clientX - origin.x) > 1)
          onTrim(
            segment,
            edge,
            segment[edge] +
              ((event.clientX - origin.x) * duration) / origin.width,
          );
        drag.current = null;
        setOffset(0);
      }}
      onPointerCancel={() => {
        drag.current = null;
        setOffset(0);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          drag.current = null;
          setOffset(0);
        }
        if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
          event.preventDefault();
          onTrim(
            segment,
            edge,
            segment[edge] +
              (event.key === "ArrowLeft" ? -1 : 1) *
                (event.shiftKey ? 100 : 10),
          );
        }
      }}
    />
  );
}

const TimelinePlot = memo(function TimelinePlot({
  segments,
  duration,
  selected,
  disabled,
  onSelect,
  onTrim,
  canTrim,
}: {
  segments: Segment[];
  duration: number;
  selected: string | null;
  disabled: boolean;
  onSelect: (segment: Segment) => void;
  onTrim?: (segment: Segment, edge: Edge, time: number) => void;
  canTrim?: (segment: Segment) => boolean;
}) {
  return laneOrder.map(([lane, label]) => {
    if (lane === "PLATE" && !segments.some((segment) => segment.lane === lane))
      return null;
    const rows: number[] = [];
    const items = segments
      .filter((segment) => segment.lane === lane)
      .map((segment) => {
        let row = rows.findIndex((end) => end <= segment.start);
        if (row === -1) row = rows.length;
        rows[row] = Math.max(segment.end, segment.start + duration * 0.035);
        return { segment, row };
      });
    return (
      <div className="review-track" key={lane}>
        <span className="review-track-label">{label}</span>
        <div
          className="review-track-bars"
          style={{ minHeight: Math.max(1, rows.length) * 28 + 6 }}
        >
          {items.map(({ segment, row }) => {
            const range = `${seconds(segment.start)} – ${seconds(segment.end)}`;
            const track = segment.events[0].track_id;
            const caption = `${segment.label}, ${range}${track ? `, ścieżka ${track}` : ""}`;
            return (
              <div
                className="editor-segment-wrap"
                key={segment.id}
                style={{
                  left: `${(segment.start / duration) * 100}%`,
                  width: `${((segment.end - segment.start) / duration) * 100}%`,
                  top: row * 28 + 4,
                }}
              >
                <button
                  type="button"
                  className={`review-segment lane-${lane.toLowerCase()}`}
                  disabled={disabled}
                  aria-label={`Przejdź do ${caption}`}
                  title={caption}
                  aria-pressed={selected === segment.id}
                  onClick={() => onSelect(segment)}
                >
                  <span>{segment.label}</span>
                  {segment.keyframes?.map((at) => (
                    <i
                      className="editor-key-marker"
                      key={at}
                      title={`Klatka kluczowa · ${seconds(at)}`}
                      style={{
                        left: `${(100 * (at - segment.start)) / (segment.end - segment.start)}%`,
                      }}
                    />
                  ))}
                </button>
                {!disabled &&
                  selected === segment.id &&
                  onTrim &&
                  canTrim?.(segment) &&
                  (["start", "end"] as const).map((edge) => (
                    <TrimHandle
                      key={edge}
                      edge={edge}
                      segment={segment}
                      duration={duration}
                      onTrim={onTrim}
                    />
                  ))}
              </div>
            );
          })}
        </div>
      </div>
    );
  });
});

export function ReviewTimeline({
  segments,
  duration,
  time,
  disabled,
  selected,
  onSelect,
  onSeek,
  onTrim,
  canTrim,
  audioOnly,
  range,
  rangeMode,
  onToggleRange,
  onRange,
}: {
  segments: Segment[];
  duration: number;
  time: number;
  disabled: boolean;
  selected: Segment | null;
  onSelect: (segment: Segment) => void;
  onSeek: (ms: number) => void;
  onTrim?: (segment: Segment, edge: Edge, time: number) => void;
  canTrim?: (segment: Segment) => boolean;
  audioOnly?: boolean;
  range?: Interval | null;
  rangeMode?: boolean;
  onToggleRange?: () => void;
  onRange?: (range: Interval) => void;
}) {
  const [page, setPage] = useState(0);
  const [zoom, setZoom] = useState(1);
  const grid = useRef<HTMLDivElement>(null);
  const anchor = useRef<number | null>(null);
  const [stretch, setStretch] = useState<Interval | null>(null);
  const marked = stretch ?? range;
  function timeAt(event: React.PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    return Math.round(
      limit(rect.width ? (event.clientX - rect.left) / rect.width : 0, 0, 1) *
        duration,
    );
  }
  function ordered(first: number, last: number) {
    return { start: Math.min(first, last), end: Math.max(first, last) };
  }
  const count = Math.ceil(segments.length / SEGMENTS_PER_PAGE);
  const currentPage = Math.min(page, Math.max(0, count - 1));
  const visible = useMemo(
    () =>
      segments.slice(
        currentPage * SEGMENTS_PER_PAGE,
        (currentPage + 1) * SEGMENTS_PER_PAGE,
      ),
    [segments, currentPage],
  );
  return (
    <section className="review-timeline" aria-labelledby="timeline-heading">
      <div className="review-timeline-heading">
        <h3 id="timeline-heading">Oś czasu wykryć i transformacji</h3>
        <span className="review-time">
          {seconds(time)} / {seconds(duration)}
        </span>
        <div className="editor-zoom">
          {!audioOnly && onToggleRange && (
            <button
              type="button"
              aria-pressed={!!rangeMode}
              title="Zaznacz zakres na podziałce czasu"
              onClick={() => {
                anchor.current = null;
                setStretch(null);
                onToggleRange();
              }}
            >
              Wybierz zakres
            </button>
          )}
          <button
            type="button"
            aria-label="Oddal oś czasu"
            disabled={zoom === 1}
            onClick={() => setZoom(zoom / 2)}
          >
            −
          </button>
          <span>{zoom}×</span>
          <button
            type="button"
            aria-label="Przybliż oś czasu"
            disabled={zoom === 8}
            onClick={() => {
              setZoom(zoom * 2);
              requestAnimationFrame(() => {
                if (grid.current)
                  grid.current.scrollLeft =
                    (time / duration) * grid.current.scrollWidth -
                    grid.current.clientWidth / 2;
              });
            }}
          >
            +
          </button>
        </div>
      </div>
      {marked && (
        <p className="editor-marked-range">
          Zakres · {seconds(marked.start)} – {seconds(marked.end)}
        </p>
      )}
      <div className="editor-time-scroll" ref={grid}>
        <div
          className="review-tracks"
          style={
            {
              "--playhead": `${Math.min(100, (time / duration) * 100)}%`,
              width: `${zoom * 100}%`,
            } as CSSProperties
          }
        >
          <div className="review-track editor-ruler">
            <span>Czas</span>
            <div
              className="editor-clock"
              data-range-mode={!!rangeMode}
              tabIndex={rangeMode ? 0 : undefined}
              aria-label={
                rangeMode
                  ? "Wybór zakresu na podziałce. Enter ustawia granicę w bieżącym czasie."
                  : undefined
              }
              onKeyDown={(event) => {
                if (!rangeMode || event.key !== "Enter") return;
                event.preventDefault();
                if (anchor.current === null) {
                  anchor.current = time;
                  setStretch({ start: time, end: time });
                } else {
                  if (anchor.current !== time)
                    onRange?.(ordered(anchor.current, time));
                  anchor.current = null;
                  setStretch(null);
                }
              }}
              onPointerDown={(event) => {
                if (disabled || event.button !== 0) return;
                event.currentTarget.setPointerCapture?.(event.pointerId);
                const at = timeAt(event);
                if (rangeMode) {
                  anchor.current = at;
                  setStretch({ start: at, end: at });
                } else onSeek(at);
              }}
              onPointerMove={(event) => {
                if (!disabled && event.buttons === 1) {
                  if (rangeMode && anchor.current !== null)
                    setStretch(ordered(anchor.current, timeAt(event)));
                  else if (!rangeMode) onSeek(timeAt(event));
                }
              }}
              onPointerUp={(event) => {
                if (rangeMode && anchor.current !== null) {
                  const interval = ordered(anchor.current, timeAt(event));
                  if (interval.end > interval.start) onRange?.(interval);
                  anchor.current = null;
                  setStretch(null);
                }
              }}
              onPointerCancel={() => {
                anchor.current = null;
                setStretch(null);
              }}
            >
              {marked && (
                <i
                  className="editor-range-band"
                  aria-hidden="true"
                  style={{
                    left: `${(100 * marked.start) / duration}%`,
                    width: `${(100 * (marked.end - marked.start)) / duration}%`,
                  }}
                />
              )}
              {Array.from({ length: 4 * zoom + 1 }, (_, index) => (
                <span
                  key={index}
                  style={{ left: `${(index / (4 * zoom)) * 100}%` }}
                >
                  {(((duration / 1000) * index) / (4 * zoom)).toFixed(1)} s
                </span>
              ))}
            </div>
          </div>
          <div className="review-track">
            <span className="review-track-label">
              {audioOnly ? "Dźwięk" : "Wideo"}
            </span>
            <div className="review-track-bars editor-source-track">
              <input
                className="review-scrubber"
                type="range"
                min={0}
                max={duration}
                step={1}
                aria-label="Pozycja na osi czasu"
                aria-valuetext={seconds(time)}
                disabled={disabled}
                value={Math.min(duration, Math.round(time))}
                onChange={(event) => onSeek(event.currentTarget.valueAsNumber)}
              />
            </div>
          </div>
          <TimelinePlot
            segments={visible}
            duration={duration}
            selected={selected?.id ?? null}
            disabled={disabled}
            onSelect={onSelect}
            onTrim={onTrim}
            canTrim={canTrim}
          />
        </div>
      </div>
      {!segments.length && <p>Brak zdarzeń w raporcie.</p>}
      {count > 1 && (
        <div className="timeline-pagination">
          <button
            type="button"
            disabled={currentPage === 0}
            onClick={() => setPage(currentPage - 1)}
          >
            Poprzednie segmenty
          </button>
          <span>
            Segmenty {currentPage * SEGMENTS_PER_PAGE + 1}–
            {Math.min(segments.length, (currentPage + 1) * SEGMENTS_PER_PAGE)} z{" "}
            {segments.length}
          </span>
          <button
            type="button"
            disabled={currentPage + 1 === count}
            onClick={() => setPage(currentPage + 1)}
          >
            Następne segmenty
          </button>
        </div>
      )}
      {selected && (
        <p className="timeline-selection">
          <strong>{selected.label}</strong> · {seconds(selected.start)} –{" "}
          {seconds(selected.end)} · Zdarzenia ({selected.events.length})
          {isProtected(selected.events[0]) && (
            <span> · Maska jest chroniona.</span>
          )}
        </p>
      )}
    </section>
  );
}

export function ReviewDiagnostics({
  report,
  selected,
  onSeek,
  onCorrect,
  canCorrect,
  disabled,
}: {
  report: Review;
  selected: Segment | null;
  onSeek: (ms: number) => void;
  onCorrect: (event: ReviewEvent) => void;
  canCorrect: (event: ReviewEvent) => boolean;
  disabled: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(0);
  const [selectedOnly, setSelectedOnly] = useState(true);
  const events = selectedOnly && selected ? selected.events : report.events;
  const last = Math.max(0, Math.ceil(events.length / EVENTS_PER_PAGE) - 1);
  const current = Math.min(page, last);
  return (
    <details
      className="review-diagnostics"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Szczegółowe wykrycia, adaptery i diagnostyka</summary>
      {open && (
        <>
          <p>{report.warning}</p>
          <h4>Użyte adaptery</h4>
          <ul className="adapter-list">
            {report.adapters.map((adapter, index) => (
              <li key={index}>
                {adapter.name} ·{" "}
                {adapter.modality === "image" ? "obraz" : "audio"} ·{" "}
                {adapter.is_placeholder
                  ? "placeholder demonstracyjny"
                  : "adapter bazowy"}
              </li>
            ))}
          </ul>
          {selected && (
            <label>
              <input
                type="checkbox"
                checked={selectedOnly}
                onChange={(e) => {
                  setSelectedOnly(e.target.checked);
                  setPage(0);
                }}
              />{" "}
              Tylko wybrany segment
            </label>
          )}
          <ol className="review-event-details">
            {events
              .slice(current * EVENTS_PER_PAGE, (current + 1) * EVENTS_PER_PAGE)
              .map((event) => (
                <li key={event.id}>
                  <button
                    type="button"
                    className="secondary"
                    disabled={disabled}
                    onClick={() => onSeek(event.start_ms)}
                  >
                    {seconds(event.start_ms)} – {seconds(event.end_ms)} ·{" "}
                    {isProtected(event)
                      ? "Pełna maska bezpieczeństwa"
                      : kinds[event.kind]}
                  </button>
                  <div className="event-meta">
                    <span>
                      {event.id}
                      {event.track_id ? ` · ${event.track_id}` : ""}
                    </span>
                    <span>
                      {event.is_placeholder
                        ? "Placeholder / fixture"
                        : "Adapter bazowy"}
                    </span>
                    <span>
                      {event.is_placeholder || event.confidence == null
                        ? "Pewność: brak oceny"
                        : `Pewność: ${event.confidence.toFixed(2)} (ocena adaptera)`}
                    </span>
                    <span>Adapter: {event.adapter}</span>
                    {event.bbox && (
                      <span>
                        Obszar: x {event.bbox.x}, y {event.bbox.y},{" "}
                        {event.bbox.width} × {event.bbox.height}
                      </span>
                    )}
                  </div>
                  {!isProtected(event) && event.bbox && (
                    <button
                      className="secondary"
                      disabled={!canCorrect(event)}
                      onClick={() => onCorrect(event)}
                    >
                      Skoryguj zdarzenie {event.id}
                    </button>
                  )}
                </li>
              ))}
          </ol>
          {last > 0 && (
            <div className="timeline-pagination">
              <button
                type="button"
                disabled={current === 0}
                onClick={() => setPage(current - 1)}
              >
                Poprzednie wykrycia
              </button>
              <span>
                Strona {current + 1} z {last + 1}
              </span>
              <button
                type="button"
                disabled={current === last}
                onClick={() => setPage(current + 1)}
              >
                Następne wykrycia
              </button>
            </div>
          )}
        </>
      )}
    </details>
  );
}
