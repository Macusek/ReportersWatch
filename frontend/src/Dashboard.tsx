import { useEffect, useRef, useState } from "react";
import * as api from "./api";
import ImportForm from "./ImportForm";
import { featureNames } from "./features";
import ReviewPanel from "./ReviewPanel";
const date = (value: string) => new Date(value).toLocaleString("pl-PL");
export default function Dashboard({
  session,
  onUnauthorized,
}: {
  session: api.AuthSession;
  onUnauthorized: () => void;
}) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [jobs, setJobs] = useState<api.Job[]>([]);
  const [profiles, setProfiles] = useState<api.Profile[]>([]);
  const [health, setHealth] = useState<api.HealthResponse>();
  const [selected, setSelected] = useState<api.Job | null>(null);
  const [notice, setNotice] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const result = useRef<HTMLDivElement>(null);
  const active = jobs.some((job) =>
    ["NEW", "VALIDATING", "QUEUED", "PROCESSING"].includes(job.status),
  );
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const list = await api.getJobs(controller.signal);
        if (!controller.signal.aborted) {
          setJobs(list.items);
          setSelected((current) =>
            current
              ? (list.items.find((job) => job.id === current.id) ?? current)
              : null,
          );
        }
      } catch (failure) {
        if (!controller.signal.aborted) {
          if (failure instanceof api.ApiError && failure.status === 401)
            onUnauthorized();
          else
            setNotice(
              "Nie udało się odświeżyć statusów. Ponawiamy sprawdzenie; brak automatycznego eksportu.",
            );
        }
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 2000);
    }
    timer = setTimeout(poll, 2000);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [active, onUnauthorized]);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  useEffect(() => {
    if (notice) result.current?.focus();
  }, [notice]);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api.getJobs(controller.signal),
      api.getHealth(controller.signal),
      api.getProfiles(controller.signal),
    ])
      .then(([list, diagnostic, reporterProfiles]) => {
        if (!controller.signal.aborted) {
          setJobs(list.items);
          setHealth(diagnostic);
          setProfiles(reporterProfiles.items);
          setState("ready");
        }
      })
      .catch((failure) => {
        if (!controller.signal.aborted) {
          if (failure instanceof api.ApiError && failure.status === 401)
            onUnauthorized();
          else {
            setError(failure.message);
            setState("error");
          }
        }
      });
    return () => controller.abort();
  }, [attempt, onUnauthorized]);
  async function inspect(id: string) {
    try {
      setSelected(await api.getJob(id));
    } catch (failure) {
      if (failure instanceof api.ApiError && failure.status === 401)
        onUnauthorized();
      else
        setNotice(
          failure instanceof Error
            ? failure.message
            : "Nie można pobrać zadania.",
        );
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">STUDIO REDAKCYJNE / 03</p>
          <h1 ref={heading} tabIndex={-1}>
            Twoje materiały
          </h1>
          <p>Bezpieczny materiał zaczyna się od uważnego przeglądu.</p>
        </div>
        <span className="tag">Sprint 03 · draft i przegląd</span>
      </div>
      <section className="notice" aria-label="Ograniczenia prototypu">
        <span className="notice-icon" aria-hidden="true">
          i
        </span>
        <div>
          <strong>Prototyp akademicki — draft wymaga kontroli</strong>
          <p>
            Import zapisuje zaszyfrowany oryginał. Worker może przygotować
            chroniony draft z jawnymi adapterami demonstracyjnymi. Błąd blokuje
            podgląd; oryginał i eksport pozostają niedostępne. Używaj
            syntetycznych fixture’ów.
          </p>
        </div>
      </section>
      <div className="summary-grid">
        <section className="summary">
          <span>Środowisko</span>
          <strong>Lokalne</strong>
          <small>Przetwarzanie on-premises</small>
        </section>
        <section className="summary">
          <span>Widoczne zadania</span>
          <strong>
            {jobs.length}
            <span className="unit"> plików</span>
          </strong>
          <small>
            {session.user.role === "ADMIN"
              ? "Wszystkie zadania (ADMIN)"
              : "Tylko Twoje zadania"}
          </small>
        </section>
        <section className="summary">
          <span>Połączenie API / baza</span>
          <strong className="connection">
            {state === "loading"
              ? "Sprawdzanie…"
              : state === "error"
                ? "Błąd połączenia"
                : health?.db === "ok"
                  ? "Dostępne"
                  : "Baza niedostępna"}
          </strong>
          <small>
            {health
              ? `API: ${health.api} · DB: ${health.db}`
              : "Stan z endpointu /health"}
          </small>
        </section>
      </div>
      {state === "loading" && (
        <div className="empty" role="status">
          <span className="spinner" />
          <h3>Wczytywanie zadań</h3>
        </div>
      )}
      {state === "error" && (
        <div className="empty" role="alert">
          <h3>Nie udało się pobrać danych</h3>
          <p>{error}</p>
          <button
            onClick={() => {
              setState("loading");
              setAttempt((value) => value + 1);
            }}
          >
            Spróbuj ponownie
          </button>
        </div>
      )}
      {state === "ready" && (
        <>
          <ImportForm
            session={session}
            profiles={profiles}
            onUnauthorized={onUnauthorized}
            onCreated={(job) => {
              setJobs((current) => [job, ...current]);
              setSelected(job);
              setNotice(
                `Zaimportowano zadanie ${job.id}. Status: ${job.status}. Eksport niedostępny.`,
              );
            }}
          />
          {notice && (
            <div ref={result} tabIndex={-1} role="status" className="notice">
              {notice}
            </div>
          )}
          {active && (
            <p className="processing-notice" role="status">
              Trwa walidacja, oczekiwanie w kolejce lub przetwarzanie. Statusy
              odświeżane co 2 sekundy.
            </p>
          )}
          <section className="jobs" aria-labelledby="jobs-heading">
            <div className="section-heading">
              <h2 id="jobs-heading">Lista zadań</h2>
              <span>Pliki offline</span>
            </div>
            {!jobs.length ? (
              <div className="empty">
                <span className="empty-symbol" aria-hidden="true">
                  ▤
                </span>
                <h3>Tu pojawią się Twoje materiały</h3>
                <p>
                  Zaimportuj syntetyczny plik. Eksport wymaga wyniku i
                  akceptacji redaktora.
                </p>
              </div>
            ) : (
              <div className="job-list">
                {jobs.map((job) => (
                  <article key={job.id}>
                    <div>
                      <button
                        className="job-link"
                        onClick={() => inspect(job.id)}
                      >
                        Zadanie {job.id}
                      </button>
                      <p>
                        {job.selected_features
                          .map((feature) => featureNames[feature])
                          .join(" · ")}{" "}
                        · wersja {job.version}
                      </p>
                    </div>
                    <strong className="blocked">{job.status}</strong>
                    <p>
                      Wygasa:{" "}
                      <time dateTime={job.expires_at}>
                        {date(job.expires_at)}
                      </time>
                    </p>
                  </article>
                ))}
              </div>
            )}
          </section>
          {selected && (
            <section className="job-detail" aria-labelledby="detail-heading">
              <h2 id="detail-heading">Szczegóły zadania</h2>
              <p className="job-id">{selected.id}</p>
              <p>
                <strong className="blocked">{selected.status}</strong> —{" "}
                {selected.warning}
              </p>
              <dl>
                <dt>Ważność danych</dt>
                <dd>{date(selected.expires_at)}</dd>
                <dt>Cechy</dt>
                <dd>
                  {selected.selected_features
                    .map((feature) => featureNames[feature])
                    .join(", ")}
                </dd>
                <dt>Profil reportera</dt>
                <dd>{selected.reporter_profile_id ?? "Brak"}</dd>
                <dt>Kontener / kodeki</dt>
                <dd>
                  {selected.metadata.container} /{" "}
                  {selected.metadata.video_codec ?? "bez wideo"} /{" "}
                  {selected.metadata.audio_codec ?? "bez audio"}
                </dd>
                <dt>Czas / rozdzielczość</dt>
                <dd>
                  {(selected.metadata.duration_ms / 1000).toFixed(2)} s ·{" "}
                  {selected.metadata.width && selected.metadata.height
                    ? `${selected.metadata.width} × ${selected.metadata.height}`
                    : "audio"}
                </dd>
              </dl>
              <p>
                {selected.processing_error && (
                  <>Błąd przetwarzania: {selected.processing_error}. </>
                )}
                Eksport i odzyskanie oryginału są niedostępne. Podgląd roboczy
                jest dostępny wyłącznie po ukończeniu przetwarzania.
              </p>
              <h3>Historia statusów</h3>
              <ol className="status-history">
                {selected.status_history?.map((entry, index) => (
                  <li key={`${entry.status}-${index}`}>
                    {entry.status} ·{" "}
                    <time dateTime={entry.at}>{date(entry.at)}</time>
                  </li>
                ))}
              </ol>
              {selected.status !== "IN_REVIEW" && (
                <p>Brak gotowego podglądu. Status: {selected.status}.</p>
              )}
            </section>
          )}
          {selected?.status === "IN_REVIEW" && selected.preview_available && (
            <ReviewPanel
              key={`${selected.id}-${selected.version}`}
              job={selected}
              onUnauthorized={onUnauthorized}
            />
          )}
        </>
      )}
      <section className="next-step">
        <span className="eyebrow">ZASADA PRACY</span>
        <h2>Najpierw kontrola. Potem publikacja.</h2>
        <p>
          Każdy plik to osobne zadanie. Wynik po korekcie będzie wymagał
          ponownej akceptacji przed eksportem.
        </p>
      </section>
    </>
  );
}
