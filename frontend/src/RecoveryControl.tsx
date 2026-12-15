import { useEffect, useRef, useState, type FormEvent } from "react";
import * as api from "./api";

export default function RecoveryControl({
  job,
  session,
  onUnauthorized,
}: {
  job: api.Job;
  session: api.AuthSession;
  onUnauthorized: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        className="secondary"
        disabled={job.status === "EXPIRED"}
        onClick={() => setOpen(true)}
      >
        Odzyskaj oryginał
      </button>
      {open && (
        <RecoveryDialog
          job={job}
          session={session}
          onUnauthorized={onUnauthorized}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
function RecoveryDialog({
  job,
  session,
  onUnauthorized,
  onClose,
}: {
  job: api.Job;
  session: api.AuthSession;
  onUnauthorized: () => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    if (typeof dialog.current?.showModal === "function")
      dialog.current.showModal();
    else dialog.current?.setAttribute("open", "");
    dialog.current?.querySelector<HTMLTextAreaElement>("textarea")?.focus();
    return () => {
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const reason = String(data.get("reason") ?? "").trim();
    const totp = String(data.get("totp") ?? "");
    form.querySelector<HTMLInputElement>("[name=totp]")!.value = "";
    if (reason.length < 10 || reason.length > 500) {
      setError("Uzasadnienie musi mieć od 10 do 500 znaków.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const blob = await api.recoverJob(
        job.id,
        totp,
        reason,
        session.csrf_token,
      );
      api.downloadBlob(
        blob,
        `oryginal-${job.id}.${blob.type.includes("mpeg") ? "mp3" : blob.type.includes("quicktime") ? "mov" : "mp4"}`,
      );
      form.reset();
      onClose();
    } catch (failure) {
      if (failure instanceof api.ApiError && failure.status === 401) {
        try {
          await api.getSession();
        } catch (sessionFailure) {
          if (
            sessionFailure instanceof api.ApiError &&
            sessionFailure.status === 401
          ) {
            onUnauthorized();
            return;
          }
        }
      }
      setError(
        failure instanceof Error
          ? failure.message
          : "Nie udało się odzyskać oryginału.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-labelledby="recovery-heading"
      aria-modal="true"
      className="recovery-dialog"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <h2 id="recovery-heading">Kontrolowane odzyskanie oryginału</h2>
      <p>
        Oryginał zawiera dane sprzed anonimizacji. Operacja jest audytowana.
        Wymagany jest świeży, nieużyty kod TOTP — inny niż kod z logowania.
      </p>
      <form onSubmit={submit} aria-busy={busy}>
        <label>
          Uzasadnienie odzyskania
          <textarea
            name="reason"
            minLength={10}
            maxLength={500}
            required
            disabled={busy}
          />
        </label>
        <p className="field-help">
          10–500 znaków. Nie wpisuj danych osobowych ani sekretów.
        </p>
        <label>
          Świeży kod TOTP
          <input
            name="totp"
            type="password"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            minLength={6}
            maxLength={6}
            required
            disabled={busy}
          />
        </label>
        {error && (
          <p role="alert" className="form-error">
            {error}
          </p>
        )}
        <div className="button-row">
          <button disabled={busy}>
            {busy
              ? "Weryfikacja i pobieranie…"
              : "Potwierdź i pobierz oryginał"}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={onClose}
          >
            Anuluj
          </button>
        </div>
      </form>
    </dialog>
  );
}
