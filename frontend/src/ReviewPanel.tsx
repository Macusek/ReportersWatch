import { useEffect, useRef, useState } from "react";
import * as api from "./api";

interface LocalMask {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  start_ms: number;
  end_ms: number;
}
const kinds = {
  FACE: "Twarz",
  PLATE: "Tablica",
  TEXT: "Tekst",
  AUDIO_PII: "Dane w mowie",
  VOICE: "Transformacja głosu",
};
const seconds = (value: number) => `${(value / 1000).toFixed(2)} s`;

export default function ReviewPanel({
  job,
  onUnauthorized,
}: {
  job: api.Job;
  onUnauthorized: () => void;
}) {
  const [report, setReport] = useState<api.Review | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [playerError, setPlayerError] = useState(false);
  const [playerReady, setPlayerReady] = useState(false);
  const [timeMs, setTimeMs] = useState(0);
  const [masks, setMasks] = useState<LocalMask[]>([]);
  const [maskError, setMaskError] = useState("");
  const [maskNotice, setMaskNotice] = useState("");
  const video = useRef<HTMLVideoElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    api
      .getReview(job.id, controller.signal)
      .then((value) => {
        if (value.preview_url !== `/jobs/${encodeURIComponent(job.id)}/preview`)
          throw new Error("Nieprawidłowy adres chronionego podglądu.");
        if (!controller.signal.aborted) setReport(value);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) {
          if (failure instanceof api.ApiError && failure.status === 401)
            onUnauthorized();
          else
            setError(
              failure instanceof Error
                ? failure.message
                : "Podgląd jest niedostępny.",
            );
        }
      });
    return () => controller.abort();
  }, [job.id, attempt, onUnauthorized]);
  function seek(ms: number) {
    const player = video.current ?? audio.current;
    if (player) {
      player.currentTime = ms / 1000;
      setTimeMs(ms);
      player.focus();
    }
  }
  function updateMask(
    id: string,
    field: keyof Omit<LocalMask, "id">,
    value: number,
  ) {
    if (!report || !Number.isFinite(value)) return;
    setMasks((current) =>
      current.map((mask) => {
        if (mask.id !== id) return mask;
        const next = { ...mask, [field]: Math.round(value) };
        next.x = Math.min(
          Math.max(0, next.x),
          Math.max(0, (report.width ?? 0) - 1),
        );
        next.y = Math.min(
          Math.max(0, next.y),
          Math.max(0, (report.height ?? 0) - 1),
        );
        next.width = Math.min(
          Math.max(1, next.width),
          (report.width ?? 1) - next.x,
        );
        next.height = Math.min(
          Math.max(1, next.height),
          (report.height ?? 1) - next.y,
        );
        next.start_ms = Math.min(
          Math.max(0, next.start_ms),
          report.duration_ms - 1,
        );
        next.end_ms = Math.min(
          report.duration_ms,
          Math.max(next.start_ms + 1, next.end_ms),
        );
        return next;
      }),
    );
    setMaskNotice(
      "Zmieniono lokalną maskę. Plik roboczy nie został przeliczony.",
    );
  }
  function addMask() {
    if (!report?.width || !report.height) {
      setMaskError("Maski obrazu wymagają wymiarów klatki wideo.");
      return;
    }
    setMasks((current) => [
      ...current,
      {
        id: crypto.randomUUID(),
        x: 0,
        y: 0,
        width: Math.min(120, report.width!),
        height: Math.min(120, report.height!),
        start_ms: 0,
        end_ms: report.duration_ms,
      },
    ]);
    setMaskNotice(
      "Dodano lokalną maskę. Korekty nie zostały zapisane ani wygenerowane w pliku.",
    );
  }
  if (error)
    return (
      <section className="review-panel">
        <div className="form-error" role="alert">
          {error}
        </div>
        <button
          onClick={() => {
            setError("");
            setAttempt((value) => value + 1);
          }}
        >
          Ponów pobranie podglądu
        </button>
      </section>
    );
  if (!report)
    return (
      <section className="review-panel" role="status">
        Wczytywanie chronionego podglądu…
      </section>
    );
  const visibleMasks = masks.filter(
    (mask) => mask.start_ms <= timeMs && timeMs < mask.end_ms,
  );
  return (
    <section className="review-panel" aria-labelledby="review-heading">
      <div className="section-heading">
        <h2 id="review-heading">Przegląd wersji roboczej</h2>
        <span className="tag">Wersja {report.version} · draft</span>
      </div>
      <div className="review-body">
        <div className="notice">
          <div>
            <strong>Draft demonstracyjny — bez akceptacji i eksportu</strong>
            <p>{report.warning}</p>
            <p>
              Placeholdery nie rozpoznają tożsamości reportera. Pitch-shift nie
              gwarantuje odporności na ponowną identyfikację. Progi jakości, 4K
              i opóźnienie live nie zostały tu zmierzone.
            </p>
          </div>
        </div>
        {playerError && (
          <p role="alert" className="form-error">
            Nie można odtworzyć chronionego draftu. Brak podglądu oryginału.
          </p>
        )}
        <div
          className="player-stage"
          style={
            report.width && report.height
              ? { aspectRatio: `${report.width} / ${report.height}` }
              : undefined
          }
        >
          {report.media_type === "video/mp4" ? (
            <video
              ref={video}
              controls
              controlsList="nodownload"
              onLoadedMetadata={() => setPlayerReady(true)}
              preload="metadata"
              src={`/api${report.preview_url}`}
              aria-label="Chroniony podgląd wersji roboczej"
              onTimeUpdate={(event) =>
                setTimeMs(event.currentTarget.currentTime * 1000)
              }
              onError={() => setPlayerError(true)}
            />
          ) : (
            <audio
              ref={audio}
              controls
              controlsList="nodownload"
              onLoadedMetadata={() => setPlayerReady(true)}
              preload="metadata"
              src={`/api${report.preview_url}`}
              aria-label="Chroniony podgląd wersji roboczej audio"
              onTimeUpdate={(event) =>
                setTimeMs(event.currentTarget.currentTime * 1000)
              }
              onError={() => setPlayerError(true)}
            />
          )}
          {!playerError && report.width && report.height && (
            <div className="local-mask-overlay" aria-hidden="true">
              {visibleMasks.map((mask) => (
                <span
                  key={mask.id}
                  style={{
                    left: `${(mask.x / report.width!) * 100}%`,
                    top: `${(mask.y / report.height!) * 100}%`,
                    width: `${(mask.width / report.width!) * 100}%`,
                    height: `${(mask.height / report.height!) * 100}%`,
                  }}
                />
              ))}
            </div>
          )}
        </div>
        <p className="field-help">
          Pozycja: {seconds(timeMs)} / {seconds(report.duration_ms)}. Odtwarzacz
          pokazuje chroniony draft, nigdy oryginał.
        </p>
        <section aria-labelledby="timeline-heading">
          <h3 id="timeline-heading">Oś czasu wykryć i transformacji</h3>
          {!report.events.length && <p>Brak zdarzeń w raporcie.</p>}
          <ol className="timeline">
            {report.events.map((event) => (
              <li key={event.id}>
                <button
                  disabled={!playerReady || playerError}
                  className="timeline-seek"
                  onClick={() => seek(event.start_ms)}
                  aria-label={`Przejdź do ${kinds[event.kind]} od ${seconds(event.start_ms)}`}
                >
                  <strong>{kinds[event.kind]}</strong>
                  <span>
                    {seconds(event.start_ms)} – {seconds(event.end_ms)}
                  </span>
                </button>
                <div className="event-meta">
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
              </li>
            ))}
          </ol>
        </section>
        <section aria-labelledby="adapters-heading">
          <h3 id="adapters-heading">Użyte adaptery</h3>
          <ul className="adapter-list">
            {report.adapters.map((adapter, index) => (
              <li key={`${adapter.name}-${index}`}>
                {adapter.name} ·{" "}
                {adapter.modality === "image" ? "obraz" : "audio"} ·{" "}
                {adapter.is_placeholder
                  ? "placeholder demonstracyjny"
                  : "adapter bazowy"}
              </li>
            ))}
          </ul>
        </section>
        <section className="local-editor" aria-labelledby="local-heading">
          <h3 id="local-heading">Lokalne korekty masek</h3>
          <p className="local-warning">
            Korekty lokalne, niezapisane i niewygenerowane. Czarne nakładki
            zmieniają wyłącznie ten podgląd w przeglądarce. Nie modyfikują
            draftu na serwerze i znikają po zamknięciu przeglądu.
          </p>
          {report.media_type === "video/mp4" ? (
            <button onClick={addMask} disabled={playerError}>
              Dodaj lokalną maskę
            </button>
          ) : (
            <p>Korekty masek obrazu nie dotyczą pliku audio.</p>
          )}
          {maskError && <p role="alert">{maskError}</p>}
          {maskNotice && <p role="status">{maskNotice}</p>}
          {masks.map((mask, index) => (
            <fieldset key={mask.id} className="mask-fields">
              <legend>Lokalna maska {index + 1} — niezapisana</legend>
              {(
                [
                  ["x", "X (px)"],
                  ["y", "Y (px)"],
                  ["width", "Szerokość (px)"],
                  ["height", "Wysokość (px)"],
                  ["start_ms", "Początek (ms)"],
                  ["end_ms", "Koniec (ms)"],
                ] as const
              ).map(([field, label]) => (
                <label key={field}>
                  {label}
                  <input
                    type="number"
                    step="1"
                    min={
                      field === "width" ||
                      field === "height" ||
                      field === "end_ms"
                        ? 1
                        : 0
                    }
                    value={mask[field]}
                    onChange={(event) =>
                      updateMask(
                        mask.id,
                        field,
                        event.currentTarget.valueAsNumber,
                      )
                    }
                  />
                </label>
              ))}
              <button
                className="mask-keyboard"
                aria-label={`Przesuń lokalną maskę ${index + 1} klawiszami strzałek`}
                onKeyDown={(event) => {
                  const change = {
                    ArrowLeft: ["x", -1],
                    ArrowRight: ["x", 1],
                    ArrowUp: ["y", -1],
                    ArrowDown: ["y", 1],
                  }[event.key];
                  if (change) {
                    event.preventDefault();
                    const axis = change[0] as "x" | "y";
                    updateMask(
                      mask.id,
                      axis,
                      mask[axis] +
                        Number(change[1]) * (event.shiftKey ? 10 : 1),
                    );
                  }
                }}
              >
                Przesuwanie strzałkami (Shift: 10 px)
              </button>
              <button
                onClick={() =>
                  setMasks((current) =>
                    current.filter((value) => value.id !== mask.id),
                  )
                }
              >
                Usuń lokalną maskę {index + 1}
              </button>
            </fieldset>
          ))}
        </section>
      </div>
    </section>
  );
}
