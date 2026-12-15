import { useEffect, useState, type FormEvent } from "react";
import * as api from "./api";
export default function RetentionSettings({
  session,
  onUnauthorized,
}: {
  session: api.AuthSession;
  onUnauthorized: () => void;
}) {
  const [value, setValue] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api
      .getRetention(controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setValue(result.seconds);
      })
      .catch((failure) => {
        if (!controller.signal.aborted) {
          if (failure instanceof api.ApiError && failure.status === 401)
            onUnauthorized();
          else
            setError(
              failure instanceof Error
                ? failure.message
                : "Nie można pobrać polityki retencji.",
            );
        }
      });
    return () => controller.abort();
  }, [onUnauthorized]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const seconds = Number(new FormData(event.currentTarget).get("seconds"));
    if (!Number.isInteger(seconds) || seconds < 5 || seconds > 604800) {
      setError("Retencja musi wynosić od 5 do 604800 sekund.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api.setRetention(seconds, session.csrf_token);
      setValue(result.seconds);
      setNotice(
        `Zapisano ${result.seconds} s dla przyszłych importów. Terminy istniejących zadań nie zmieniły się.`,
      );
    } catch (failure) {
      if (failure instanceof api.ApiError && failure.status === 401)
        onUnauthorized();
      else
        setError(
          failure instanceof Error
            ? failure.message
            : "Zmiana retencji nie powiodła się.",
        );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="retention-panel" aria-labelledby="retention-heading">
      <h2 id="retention-heading">Polityka retencji</h2>
      <p>
        Oryginały i wyniki wygasają według terminu zadania. Zmiana dotyczy
        wyłącznie nowych importów.
      </p>
      {value !== null && (
        <p>
          Aktualna polityka: <strong>{value} s</strong>
        </p>
      )}
      {session.user.role === "ADMIN" && value !== null && (
        <form onSubmit={submit}>
          <label>
            Retencja nowych importów (sekundy)
            <input
              key={value}
              name="seconds"
              type="number"
              min="5"
              max="604800"
              step="1"
              defaultValue={value}
              disabled={busy}
              required
            />
          </label>
          <button disabled={busy}>
            {busy ? "Zapisywanie…" : "Zapisz retencję"}
          </button>
        </form>
      )}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
