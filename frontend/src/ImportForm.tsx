import { useEffect, useRef, useState, type FormEvent } from "react";
import * as api from "./api";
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
  const alert = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (error) alert.current?.focus();
  }, [error]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const file =
      form.querySelector<HTMLInputElement>("[name=file]")?.files?.[0];
    if (!(file instanceof File) || !file.size) {
      setError("Wybierz jeden niepusty plik.");
      return;
    }
    if (!features.length) {
      setError("Wybierz co najmniej jedną cechę do anonimizacji.");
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
            Import wymaga roli EDITOR lub ADMIN. Odzyskiwanie oryginału nie jest
            jeszcze dostępne w tym sprincie.
          </p>
        </div>
      </section>
    );
  return (
    <section className="import-panel" aria-labelledby="import-heading">
      <h2 id="import-heading">Importuj materiał</h2>
      <p>
        MP4 / MOV (H.264 lub H.265, AAC) lub MP3 · maks. 30 min · wideo 720p–4K.
        Serwer sprawdza rzeczywistą zawartość pliku. Limit prototypu: 256 MiB na
        plik i jeden import naraz.
      </p>
      <form onSubmit={submit} aria-busy={busy}>
        <fieldset disabled={busy}>
          <label>
            Plik do importu
            <input type="file" name="file" accept=".mp4,.mov,.mp3" required />
          </label>
          <fieldset className="features">
            <legend>Cechy do anonimizacji — co najmniej jedna</legend>
            {(Object.keys(featureNames) as api.Feature[]).map((feature) => (
              <label key={feature}>
                <input
                  type="checkbox"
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
              </label>
            ))}
          </fieldset>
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
            {busy ? "Przesyłanie i walidacja…" : "Importuj bezpiecznie"}
          </button>
        </fieldset>
        {busy && (
          <p role="status">
            Trwa przesyłanie, walidacja i szyfrowanie oryginału. Nie zamykaj
            strony.
          </p>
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
