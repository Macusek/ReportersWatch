import { useEffect, useRef, useState } from "react";
import * as api from "./api";
import ActiveStage from "./ActiveStage";
import { featureNames } from "./features";
import {
  canReview,
  displayDate,
  isProcessing,
  materialName,
  statusLabels,
} from "./materials";
import OperationalStatistics from "./OperationalStatistics";
import RecoveryControl from "./RecoveryControl";
import ReviewPanel from "./ReviewPanel";

const stageLabels = {
  PREPARE: "Przygotowanie materiału",
  VIDEO: "Analiza i kodowanie obrazu",
  AUDIO_DECODE: "Dekodowanie dźwięku",
  ASR: "Rozpoznawanie mowy",
  AUDIO_REDACT: "Transformacja i redakcja dźwięku",
  ENCODE: "Łączenie ścieżek i zapis wyniku",
  STORE: "Szyfrowanie wyniku",
};

function failureMessage(failure: unknown) {
  if (failure instanceof api.ApiError) {
    switch (failure.status) {
      case 403:
        return "Twoje konto nie ma dostępu do tego widoku.";
      case 404:
        return "Materiał nie istnieje lub jest niedostępny dla Twojego konta.";
      case 409:
        return "Bieżąca wersja jest niedostępna. Odśwież stan materiału.";
      case 410:
        return "Retencja materiału wygasła.";
      case 0:
        return "Utracono połączenie z API. Ponawiamy sprawdzenie.";
      default:
        return failure.message;
    }
  }
  return "Nie udało się odczytać bieżącego stanu. Spróbuj ponownie.";
}

export default function MaterialDetail({
  id,
  initial,
  session,
  onUnauthorized,
}: {
  id: string;
  initial: api.Job | null;
  session: api.AuthSession;
  onUnauthorized: () => void;
}) {
  const [job, setJob] = useState(initial);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const editor =
    !!job && session.user.role !== "ORIGINAL_RECOVERY" && canReview(job);
  useEffect(() => {
    heading.current?.focus();
  }, [editor]);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const next = await api.getJob(id, controller.signal);
        if (controller.signal.aborted) return;
        setJob(next);
        setError("");
        const untilExpiry = Date.parse(next.expires_at) - Date.now();
        if (isProcessing(next)) timer = setTimeout(refresh, 2000);
        else if (untilExpiry > 0)
          timer = setTimeout(
            refresh,
            Math.min(untilExpiry + 100, 2_147_483_647),
          );
      } catch (failure) {
        if (controller.signal.aborted) return;
        if (failure instanceof api.ApiError && failure.status === 401) {
          onUnauthorized();
          return;
        }
        setError(failureMessage(failure));
        if (
          failure instanceof api.ApiError &&
          [403, 404, 409, 410].includes(failure.status)
        )
          setJob(null);
        else timer = setTimeout(refresh, 2000);
      }
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, onUnauthorized, attempt]);
  const recoveryOnly = session.user.role === "ORIGINAL_RECOVERY";
  const processing = job && isProcessing(job);
  const last = job?.status_history?.at(-1);
  const stage = job?.processing_stage;
  const queued = job?.status_history
    ?.filter((entry) => entry.status === "QUEUED")
    .at(-1);
  return (
    <article className="material-detail">
      <a className="workspace-back" href="/materials" data-route>
        ← Moje materiały
      </a>
      <div className="workspace-heading">
        <div>
          <h1 ref={heading} tabIndex={-1}>
            {job ? materialName(job) : "Materiał"}
          </h1>
          {job && (
            <p>
              {job.selected_features
                .map((feature) => featureNames[feature])
                .join(" · ")}{" "}
              <span aria-hidden="true">/</span> Wersja {job.version}
            </p>
          )}
        </div>
        {job && (
          <span
            className="material-status"
            data-status={job.status}
            role={processing ? undefined : "status"}
          >
            {statusLabels[job.status]}
          </span>
        )}
      </div>
      {error && (
        <div className="form-error material-load-error" role="alert">
          {error}{" "}
          <button
            className="secondary"
            onClick={() => setAttempt((value) => value + 1)}
          >
            Sprawdź ponownie
          </button>
        </div>
      )}
      {!job && !error && (
        <p className="empty" role="status">
          Wczytywanie materiału…
        </p>
      )}
      {job && (
        <>
          {editor && (
            <>
              <ReviewPanel
                key={`${job.id}-${job.version}-${job.status}`}
                job={job}
                session={session}
                onUnauthorized={onUnauthorized}
                onJobUpdated={(next) => {
                  setJob(next);
                  setAttempt((value) => value + 1);
                }}
              />
            </>
          )}
          {!editor && !recoveryOnly && (
            <section
              className="workspace-surface workspace-inset processing-view"
              aria-labelledby="process-heading"
            >
              <h2 id="process-heading">
                {processing
                  ? job.version > 1
                    ? "Przeliczanie korekt"
                    : "Przetwarzanie materiału"
                  : job.status === "EXPIRED"
                    ? "Dostęp wygasł"
                    : "Podgląd niedostępny"}
              </h2>
              {processing && (
                <>
                  <ActiveStage
                    label={
                      stage
                        ? [
                            stageLabels[stage.name],
                            ...(stage.name === "VIDEO"
                              ? [
                                  job.selected_features.includes("FACE")
                                    ? "detekcja i tracking twarzy"
                                    : "",
                                  job.selected_features.includes("TEXT")
                                    ? "OCR"
                                    : "",
                                ].filter(Boolean)
                              : []),
                          ].join(" · ")
                        : job.version > 1
                          ? `Regeneracja · ${statusLabels[job.status]}`
                          : statusLabels[job.status]
                    }
                    since={
                      stage
                        ? Date.parse(stage.at)
                        : last
                          ? Date.parse(last.at)
                          : undefined
                    }
                    totalSince={Date.parse(queued?.at ?? job.created_at)}
                  />
                  <p>
                    Możesz wrócić do listy materiałów. Ten ekran automatycznie
                    pokaże gotowy wynik.
                  </p>
                  <ol className="process-history">
                    {(job.status_history ?? []).map((entry, index) => (
                      <li key={index}>
                        <span>{statusLabels[entry.status]}</span>
                        <time dateTime={entry.at}>{displayDate(entry.at)}</time>
                      </li>
                    ))}
                  </ol>
                </>
              )}
              {last && (
                <p className="field-help">
                  Ostatnia zmiana{" "}
                  <time dateTime={last.at}>{displayDate(last.at)}</time>
                </p>
              )}
              {!processing && (
                <>
                  <p
                    className={job.processing_error ? "form-error" : undefined}
                    role={job.processing_error ? "alert" : undefined}
                  >
                    {job.processing_error ??
                      (job.status === "EXPIRED"
                        ? "Okres retencji zakończył się."
                        : "Bieżąca wersja nie ma dostępnego draftu.")}
                  </p>
                  {job.status === "SAFE_BLOCKED" &&
                    job.selected_features.length === 1 &&
                    job.selected_features[0] === "VOICE" &&
                    !job.metadata.audio_codec && (
                      <p>
                        Ten plik nie ma ścieżki audio. Wybierz Twarz lub Tekst
                        albo użyj pliku z dźwiękiem.
                      </p>
                    )}
                  <a className="workspace-action" href="/import" data-route>
                    Nowe zadanie
                  </a>
                </>
              )}
            </section>
          )}
          <details className="workspace-surface workspace-inset material-metadata">
            <summary>Szczegóły materiału i retencja</summary>
            <dl>
              <dt>Dodano</dt>
              <dd>{displayDate(job.created_at)}</dd>
              <dt>Retencja do</dt>
              <dd>{displayDate(job.expires_at)}</dd>
              <dt>Format</dt>
              <dd>
                {job.metadata.container.toUpperCase()} ·{" "}
                {[job.metadata.video_codec, job.metadata.audio_codec]
                  .filter(Boolean)
                  .join(" / ")}
              </dd>
              <dt>Profil reportera</dt>
              <dd>
                {job.reporter_profile_id
                  ? "Profil demonstracyjny"
                  : "Bez profilu"}
              </dd>
              <dt>Identyfikator</dt>
              <dd>{job.id}</dd>
            </dl>
            {!recoveryOnly && editor && (
              <OperationalStatistics statistics={job.statistics} />
            )}
          </details>
          <section
            className="workspace-surface workspace-inset material-recovery"
            aria-label="Odzyskanie oryginału"
          >
            <h2>Odzyskanie oryginału</h2>
            <p>Wymaga świeżego kodu MFA i uzasadnienia.</p>
            <RecoveryControl
              job={job}
              session={session}
              onUnauthorized={onUnauthorized}
            />
          </section>
        </>
      )}
    </article>
  );
}
