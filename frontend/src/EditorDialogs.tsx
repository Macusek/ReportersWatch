import { useEffect, useRef, type FormEvent, type ReactNode } from "react";
import type { ordinaryChanges, ProtectedPlan } from "./editorSession";
import { seconds } from "./timelineProjection";

export function EditorDialog({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (element?.showModal) element.showModal();
    else element?.setAttribute("open", "");
  }, []);
  return (
    <dialog
      ref={dialog}
      className="editor-workflow-dialog editor-session-dialog"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h3>{title}</h3>
      {children}
    </dialog>
  );
}

export function SaveSessionDialog({
  plans,
  ordinary,
  busy,
  error,
  onClose,
  onSave,
}: {
  plans: ProtectedPlan[];
  ordinary: ReturnType<typeof ordinaryChanges>;
  busy: boolean;
  error?: string;
  onClose: () => void;
  onSave: (reason: string) => void;
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (data.has("acknowledged")) onSave(String(data.get("reason")).trim());
  }
  return (
    <EditorDialog title="Zapis wszystkich korekt" onClose={onClose}>
      {error && <p role="alert">{error}</p>}
      <ul className="editor-decision-list">
        {plans.map((plan) => (
          <li key={plan.id}>
            <strong>
              {plan.operation === "remove"
                ? "Usunięcie pełnej maski"
                : "Zastąpienie pełnej maski"}
            </strong>
            <span>
              {seconds(plan.start)} – {seconds(plan.end)}
            </span>
          </li>
        ))}
      </ul>
      {!!ordinary.length && (
        <ul className="editor-decision-list" aria-label="Zmiany zwykłych masek">
          {ordinary.map((change) => (
            <li key={change.id}>
              <strong>{change.operation}</strong>
              <span>
                {seconds(change.start)} – {seconds(change.end)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit}>
        <label>
          Uzasadnienie wszystkich zmian ochrony
          <textarea
            name="reason"
            minLength={10}
            maxLength={500}
            required
            disabled={busy}
          />
        </label>
        <label>
          <input name="acknowledged" type="checkbox" required disabled={busy} />
          Obejrzałem wszystkie wskazane fragmenty i świadomie osłabiam ich pełne
          maski.
        </label>
        <div className="editor-dialog-actions">
          <button
            type="button"
            className="editor-tool"
            disabled={busy}
            onClick={onClose}
          >
            Wróć do edycji
          </button>
          <button disabled={busy}>Potwierdź i przelicz wersję</button>
        </div>
      </form>
    </EditorDialog>
  );
}
