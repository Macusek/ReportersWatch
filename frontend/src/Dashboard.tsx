import { useEffect, useRef, useState } from "react";
import * as api from "./api";
import ImportForm from "./ImportForm";
import MaterialDetail from "./MaterialDetail";
import OperationalStatistics from "./OperationalStatistics";
import RetentionSettings from "./RetentionSettings";
import {
  displayDate,
  materialName,
  materialPath,
  statusLabels,
} from "./materials";
import { featureNames } from "./features";

type Access = { session: api.AuthSession; onUnauthorized: () => void };
type Resource<T> = { data?: T; error?: string; reload: () => void };

function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  onUnauthorized: () => void,
): Resource<T> {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ data?: T; error?: string }>({});
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data });
      })
      .catch((failure) => {
        if (controller.signal.aborted) return;
        if (failure instanceof api.ApiError && failure.status === 401)
          onUnauthorized();
        else
          setState({
            error:
              failure instanceof Error
                ? failure.message
                : "Nie można pobrać danych.",
          });
      });
    return () => controller.abort();
  }, [load, onUnauthorized, attempt]);
  return {
    ...state,
    reload: () => {
      setState({});
      setAttempt((value) => value + 1);
    },
  };
}

function ResourceState({
  error,
  reload,
}: {
  error?: string;
  reload: () => void;
}) {
  return error ? (
    <div className="empty" role="alert">
      <strong>Nie udało się pobrać danych</strong>
      <p>{error}</p>
      <button onClick={reload}>Spróbuj ponownie</button>
    </div>
  ) : (
    <p className="empty" role="status">
      Wczytywanie danych…
    </p>
  );
}

function MaterialsList({ session, onUnauthorized }: Access) {
  const list = useResource(api.getJobs, onUnauthorized);
  const canImport = session.user.role !== "ORIGINAL_RECOVERY";
  return (
    <>
      <div className="workspace-heading">
        <div>
          <h1 tabIndex={-1}>Moje materiały</h1>
          <p>
            {session.user.role === "EDITOR"
              ? "Materiały zaimportowane przez Ciebie."
              : "Materiały dostępne dla Twojej roli."}
          </p>
        </div>
        {canImport && (
          <a className="workspace-action" href="/import" data-route>
            Nowe zadanie
          </a>
        )}
      </div>
      {!list.data ? (
        <ResourceState {...list} />
      ) : !list.data.items.length ? (
        <section className="empty workspace-surface">
          <h2>Tu pojawią się Twoje materiały</h2>
          <p>
            {canImport
              ? "Rozpocznij od zaimportowania pliku."
              : "Brak materiałów dostępnych do odzyskania."}
          </p>
        </section>
      ) : (
        <ul className="material-list workspace-surface">
          {list.data.items
            .slice()
            .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
            .map((job) => (
              <li key={job.id}>
                <div className="material-name">
                  <a data-route href={materialPath(job.id)}>
                    {materialName(job)}
                  </a>
                  <small>
                    {job.selected_features
                      .map((feature) => featureNames[feature])
                      .join(" · ")}
                  </small>
                </div>
                <div>
                  <span className="material-status" data-status={job.status}>
                    {statusLabels[job.status]}
                  </span>
                  <small>Wersja {job.version}</small>
                </div>
                <div>
                  <small>Dodano</small>
                  <time dateTime={job.created_at}>
                    {displayDate(job.created_at)}
                  </time>
                </div>
                <div>
                  <small>Retencja do</small>
                  <time dateTime={job.expires_at}>
                    {displayDate(job.expires_at)}
                  </time>
                </div>
              </li>
            ))}
        </ul>
      )}
    </>
  );
}

function ImportView({
  session,
  onUnauthorized,
  onCreated,
}: Access & { onCreated: (job: api.Job) => void }) {
  const profiles = useResource(api.getProfiles, onUnauthorized);
  return (
    <>
      <div className="workspace-heading">
        <div>
          <h1 tabIndex={-1}>Nowe zadanie</h1>
          <p>Wybierz materiał i zakres anonimizacji.</p>
        </div>
      </div>
      {profiles.data ? (
        <ImportForm
          session={session}
          profiles={profiles.data.items}
          onUnauthorized={onUnauthorized}
          onCreated={onCreated}
        />
      ) : (
        <ResourceState {...profiles} />
      )}
    </>
  );
}

function StatisticsView({ onUnauthorized }: Access) {
  const list = useResource(api.getJobs, onUnauthorized);
  const totals: Record<string, number> = {};
  for (const job of list.data?.items ?? []) {
    if (job.status === "EXPIRED") continue;
    for (const [key, value] of Object.entries(job.statistics ?? {})) {
      if (typeof value === "number") totals[key] = (totals[key] ?? 0) + value;
    }
  }
  return (
    <>
      <div className="workspace-heading">
        <div>
          <h1 tabIndex={-1}>Statystyki</h1>
          <p>Podsumowanie dostępnych materiałów przed wygaśnięciem.</p>
        </div>
      </div>
      {list.data ? (
        <div className="workspace-surface workspace-inset">
          <p>
            Materiały w widoku:{" "}
            {list.data.items.filter((job) => job.status !== "EXPIRED").length}
          </p>
          <OperationalStatistics statistics={totals} />
        </div>
      ) : (
        <ResourceState {...list} />
      )}
    </>
  );
}

export default function Dashboard({
  session,
  onUnauthorized,
  path,
  navigate,
}: Access & { path: string; navigate: (path: string) => void }) {
  const [seed, setSeed] = useState<api.Job | null>(null);
  const view = useRef<HTMLDivElement>(null);
  useEffect(() => {
    view.current?.querySelector("h1")?.focus();
  }, [path]);
  const access = { session, onUnauthorized };
  const id = /^\/materials\/([A-Za-z0-9_-]+)\/?$/.exec(path)?.[1];
  const edit = session.user.role !== "ORIGINAL_RECOVERY";
  let content;
  if (id)
    content = (
      <MaterialDetail
        key={id}
        {...access}
        id={id}
        initial={seed?.id === id ? seed : null}
      />
    );
  else if (path === "/import" && edit)
    content = (
      <ImportView
        {...access}
        onCreated={(job) => {
          setSeed(job);
          navigate(materialPath(job.id));
        }}
      />
    );
  else if (path === "/statistics" && edit)
    content = <StatisticsView {...access} />;
  else if (path === "/settings" && session.user.role === "ADMIN")
    content = (
      <>
        <div className="workspace-heading">
          <div>
            <h1 tabIndex={-1}>Ustawienia</h1>
            <p>Polityka obowiązująca przy kolejnych importach.</p>
          </div>
        </div>
        <RetentionSettings {...access} />
      </>
    );
  else if (path === "/" || path === "/materials")
    content = <MaterialsList {...access} />;
  else
    content = (
      <div className="workspace-heading">
        <div>
          <h1 tabIndex={-1}>Widok niedostępny</h1>
          <p>Sprawdź adres i uprawnienia konta.</p>
          <a href="/materials" data-route>
            Wróć do materiałów
          </a>
        </div>
      </div>
    );
  return (
    <div ref={view} className="workspace">
      {content}
    </div>
  );
}
