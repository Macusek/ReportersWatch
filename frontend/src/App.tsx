import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import * as api from "./api";
import Dashboard from "./Dashboard";

function Login({
  onLogin,
  initialError,
}: {
  onLogin: (session: api.AuthSession) => void;
  initialError: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(initialError);
  const alert = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (error) alert.current?.focus();
  }, [error]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true);
    setError("");
    try {
      const session = await api.login({
        login: String(values.get("login")),
        password: String(values.get("password")),
        totp: String(values.get("totp")),
      });
      form.reset();
      onLogin(session);
    } catch (failure) {
      form.querySelector<HTMLInputElement>("[name=totp]")!.value = "";
      setError(
        failure instanceof Error
          ? failure.message
          : "Logowanie nie powiodło się.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="login">
      <p className="eyebrow">ODPOWIEDZIALNA PUBLIKACJA</p>
      <div className="login-mark" aria-hidden="true">
        RW
      </div>
      <h1>Przestrzeń bezpiecznej redakcji.</h1>
      <p className="login-intro">
        Lokalne narzędzia do ochrony tożsamości w materiałach reporterskich.
      </p>
      <div className="login-card">
        <span className="tag">Sprint 03 · dostęp chroniony MFA</span>
        <h2>Zaloguj się do redakcji</h2>
        <p>
          Użyj lokalnego konta i aktualnego kodu z aplikacji TOTP. Sesja
          powstaje dopiero po sprawdzeniu obu składników.
        </p>
        <form onSubmit={submit} aria-busy={busy}>
          <label>
            Login
            <input
              name="login"
              autoComplete="username"
              required
              maxLength={100}
              disabled={busy}
            />
          </label>
          <label>
            Hasło
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={1024}
              disabled={busy}
            />
          </label>
          <label>
            Kod TOTP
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
            <div role="alert" tabIndex={-1} ref={alert} className="form-error">
              {error}
            </div>
          )}
          <button disabled={busy}>
            {busy ? "Weryfikowanie…" : "Zaloguj się"}
          </button>
          {busy && (
            <span role="status">Trwa weryfikacja dwóch składników.</span>
          )}
        </form>
        <small>
          Prototyp akademicki. Korzystaj wyłącznie z syntetycznych nagrań. Brak
          automatycznej biometrii.
        </small>
      </div>
    </section>
  );
}
export default function App() {
  const [session, setSession] = useState<api.AuthSession | null>(null);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");
  const clearSession = useCallback(() => {
    setSession(null);
    setError("Sesja wygasła. Zaloguj się ponownie.");
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    api
      .getSession(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setSession(value);
      })
      .catch((failure) => {
        if (
          !controller.signal.aborted &&
          (!(failure instanceof api.ApiError) || failure.status !== 401)
        )
          setError(failure.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setChecking(false);
      });
    return () => controller.abort();
  }, []);
  async function signOut() {
    if (!session) return;
    try {
      await api.logout(session.csrf_token);
      setSession(null);
      setError("");
    } catch (failure) {
      if (failure instanceof api.ApiError && failure.status === 401)
        clearSession();
      else
        setError(
          failure instanceof Error
            ? failure.message
            : "Wylogowanie nie powiodło się.",
        );
    }
  }
  return (
    <div className="app">
      <a className="skip-link" href="#main">
        Przejdź do treści
      </a>
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="ReportersWatch — początek">
          <span className="brand-mark" aria-hidden="true">
            RW
            <span />
          </span>
          <span>
            Reporters<span className="brand-light">Watch</span>
            <small>STUDIO ANONIMIZACJI</small>
          </span>
        </a>
        <div className="workspace-label">PRZESTRZEŃ ROBOCZA</div>
        <nav aria-label="Nawigacja główna">
          <span
            className={`nav-item ${session ? "active" : "unavailable"}`}
            aria-current={session ? "page" : undefined}
          >
            <span aria-hidden="true">▦</span> Materiały
          </span>
          <span className="nav-item unavailable">
            <span aria-hidden="true">◉</span> Transmisje live
            <small>W planie</small>
          </span>
        </nav>
        <div className="sidebar-bottom">
          <span className="local-dot" /> Środowisko lokalne
          <p>Tylko dane syntetyczne</p>
          <span className="version">PROTOTYP · v0.3</span>
        </div>
      </aside>
      <div className="content">
        <header className="topbar">
          <span>
            ReportersWatch /{" "}
            {session
              ? `${session.user.login} · ${session.user.role}`
              : "Dostęp"}
          </span>
          <div className="session-controls">
            <span className="demo-badge">PROTOTYP</span>
            {session && <button onClick={signOut}>Wyloguj</button>}
          </div>
        </header>
        <main id="main">
          {checking ? (
            <div role="status" className="empty">
              Sprawdzanie sesji…
            </div>
          ) : session ? (
            <>
              {error && (
                <div role="alert" className="form-error">
                  {error}
                </div>
              )}
              <Dashboard session={session} onUnauthorized={clearSession} />
            </>
          ) : (
            <Login
              onLogin={(value) => {
                setError("");
                setSession(value);
              }}
              initialError={error}
            />
          )}
        </main>
        <footer>
          ReportersWatch{" "}
          <span>Ochrona tożsamości wymaga kontroli redaktora.</span>
        </footer>
      </div>
    </div>
  );
}
