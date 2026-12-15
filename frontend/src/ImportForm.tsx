import { useEffect, useRef, useState, type FormEvent } from "react";
import * as api from "./api";
import ActiveStage from "./ActiveStage";
import { featureNames } from "./features";
export default function ImportForm({
  session,
  profiles,
  onCreated,
  onUnauthorized,
}: {
  session: api.AuthSession;
  profiles: api.Profile[];
  onCreated: (job: api.Job) => void;
  onUnauthorized: () => void;
}) {
  const [features, setFeatures] = useState<api.Feature[]>([
    "FACE",
    "TEXT",
    "VOICE",
  ]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [available, setAvailable] = useState<api.AdapterReadiness | null>(null);
  const [readinessAttempt, setReadinessAttempt] = useState(0);
  const alert = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (error) alert.current?.focus();
  }, [error]);
  useEffect(() => {
    if (session.user.role === "ORIGINAL_RECOVERY") return;
    const controller = new AbortController();
    void api
      .getAdapters(controller.signal)
      .then(setAvailable)
      .catch(() => {
        if (!controller.signal.aborted) setAvailable(null);
      });
    return () => controller.abort();
  }, [session.user.role, readinessAttempt]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    if (!(file instanceof File) || !file.size) {
      setError("Wybierz jeden niepusty plik.");
      return;
    }
    if (!features.length) {
      setError("Wybierz co najmniej jedną cechę do anonimizacji.");
      return;
    }
    if (available?.worker_ready === false) {
      setError(
        "Worker jeszcze nie jest gotowy. Odśwież dostępność i spróbuj ponownie.",
      );
      return;
    }
    if (available && features.some((feature) => available[feature] === false)) {
      setError(
        "Co najmniej jedna wybrana funkcja jest niedostępna. Sprawdź dostępność przed importem.",
      );
      return;
    }
    setBusy(true);
    setError("");
    try {
      const job = await api.upload(
        file,
        features,
        String(data.get("profile") ?? ""),
        session.csrf_token,
      );
      form.reset();
      setFile(null);
      onCreated(job);
    } catch (failure) {
      if (failure instanceof api.ApiError && failure.status === 401)
        onUnauthorized();
      else
        setError(
          failure instanceof Error
            ? failure.message
            : "Import nie powiódł się.",
        );
    } finally {
      setBusy(false);
    }
  }
  if (session.user.role === "ORIGINAL_RECOVERY")
    return (
      <section className="notice">
        <div>
          <strong>Rola ORIGINAL_RECOVERY</strong>
          <p>
            Import wymaga roli EDITOR lub ADMIN. Możesz przeglądać metadane i
            odzyskać oryginał po ponownym MFA i uzasadnieniu.
          </p>
        </div>
      </section>
    );
  return (
    <section
      className="import-panel workspace-surface workspace-inset"
      aria-labelledby="import-heading"
    >
      <h2 id="import-heading">Plik i zakres anonimizacji</h2>
      <p>
        MP4 / MOV (H.264 lub H.265, AAC) lub MP3 · maks. 30 min · wideo 720p–4K.
        Serwer sprawdza rzeczywistą zawartość pliku. Limit prototypu: 256 MiB na
        plik i jeden import naraz.
      </p>
      <form onSubmit={submit} aria-busy={busy}>
        <fieldset disabled={busy}>
          <label
            className={`upload-target${dragging ? " dragging" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              if (!busy) setDragging(true);
            }}
            onDragLeave={(event) => {
              if (
                !event.currentTarget.contains(
                  event.relatedTarget as Node | null,
                )
              )
                setDragging(false);
            }}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              if (busy) return;
              if (event.dataTransfer.files.length !== 1) {
                setError("Przeciągnij jeden plik.");
                return;
              }
              setError("");
              setFile(event.dataTransfer.files[0]);
            }}
          >
            <strong>Plik do importu</strong>
            <span>Przeciągnij tutaj plik lub użyj przycisku wyboru.</span>
            <span className="upload-choose">Wybierz plik z dysku</span>
            <input
              type="file"
              name="file"
              aria-label="Plik do importu"
              accept=".mp4,.mov,.mp3"
              onChange={(event) => {
                if (event.currentTarget.files?.[0]) {
                  setFile(event.currentTarget.files[0]);
                  setError("");
                }
              }}
            />
          </label>
          {file && (
            <div className="selected-file" role="status">
              <strong>{file.name}</strong>
              <span>
                {new Intl.NumberFormat("pl-PL", {
                  maximumFractionDigits: 2,
                }).format(file.size / 1048576)}{" "}
                MiB
              </span>
            </div>
          )}
          <fieldset className="features">
            <legend>Cechy do anonimizacji — co najmniej jedna</legend>
            {(Object.keys(featureNames) as api.Feature[]).map((feature) => (
              <label key={feature}>
                <input
                  type="checkbox"
                  aria-label={featureNames[feature]}
                  aria-describedby={`availability-${feature}`}
                  checked={features.includes(feature)}
                  onChange={(event) =>
                    setFeatures((current) =>
                      event.target.checked
                        ? [...current, feature]
                        : current.filter((value) => value !== feature),
                    )
                  }
                />
                {featureNames[feature]}
                <small
                  className="feature-availability"
                  id={`availability-${feature}`}
                >
                  {available?.[feature] === undefined
                    ? "Brak potwierdzenia"
                    : available[feature]
                      ? "Dostępna"
                      : "Niedostępna"}
                </small>
              </label>
            ))}
          </fieldset>
          <button
            type="button"
            className="secondary"
            onClick={() => setReadinessAttempt((attempt) => attempt + 1)}
          >
            Odśwież dostępność funkcji
          </button>
          <label>
            Profil reportera
            <select name="profile" defaultValue="">
              <option value="">Bez profilu reportera</option>
              {profiles.map((profile) => (
                <option key={profile.id} value={profile.id}>
                  {profile.display_name}
                </option>
              ))}
            </select>
          </label>
          <p className="field-help">
            Profil demo i sygnał głosu są placeholderami technicznymi. Nie
            rozpoznają tożsamości; niepewny mówca nie jest uznawany za
            reportera.
          </p>
          <button disabled={busy}>
            {busy ? "Przesyłanie i walidacja…" : "Rozpocznij anonimizację"}
          </button>
        </fieldset>
        {busy && (
          <ActiveStage label="Import w toku · oczekiwanie na odpowiedź serwera" />
        )}
        {error && (
          <div className="form-error" role="alert" tabIndex={-1} ref={alert}>
            {error}
          </div>
        )}
      </form>
    </section>
  );
}
