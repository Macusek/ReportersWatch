import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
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
  const [testMode, setTestMode] = useState(false);
  const [loginName, setLoginName] = useState("");
  const alert = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    api
      .getTestMode(controller.signal)
      .then(({ enabled }) => {
        if (!controller.signal.aborted) setTestMode(enabled === true);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);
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
        totp:
          testMode && loginName === "test"
            ? undefined
            : String(values.get("totp")),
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
        <span className="tag">Beta v0.1 · dostęp chroniony MFA</span>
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
              onChange={(event) => setLoginName(event.currentTarget.value)}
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
              required={!testMode || loginName !== "test"}
              disabled={busy}
            />
          </label>
          {testMode && (
            <p role="status">
              Izolowany tryb testowy. Konto test może logować się bez TOTP.
            </p>
          )}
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
  const [path, setPath] = useState(() => window.location.pathname);
  const navigate = useCallback((next: string) => {
    if (window.location.pathname === next) return;
    window.history.pushState(null, "", next);
    setPath(next);
    window.scrollTo(0, 0);
  }, []);
  useEffect(() => {
    const restore = () => setPath(window.location.pathname);
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);
  function followLink(event: MouseEvent<HTMLDivElement>) {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.ctrlKey ||
      event.metaKey ||
      event.shiftKey ||
      event.altKey
    )
      return;
    const link = (event.target as Element).closest<HTMLAnchorElement>(
      "a[data-route]",
    );
    if (!link || link.origin !== window.location.origin) return;
    event.preventDefault();
    navigate(link.pathname);
  }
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
    <div className="app" onClick={followLink}>
      <a className="skip-link" href="#main">
        Przejdź do treści
      </a>
      <aside className="sidebar">
        <a
          className="brand"
          href="/materials"
          data-route
          aria-label="ReportersWatch — początek"
        >
          <span className="brand-mark" aria-hidden="true">
            RW
            <span />
          </span>
          <span>
            Reporters<span className="brand-light">Watch</span>
            <small>STUDIO ANONIMIZACJI</small>
          </span>
        </a>
        {session && (
          <nav aria-label="Nawigacja główna">
            {[
              ...(session.user.role !== "ORIGINAL_RECOVERY"
                ? [{ url: "/import", label: "Nowe zadanie" }]
                : []),
              { url: "/materials", label: "Moje materiały" },
              ...(session.user.role !== "ORIGINAL_RECOVERY"
                ? [{ url: "/statistics", label: "Statystyki" }]
                : []),
              ...(session.user.role === "ADMIN"
                ? [{ url: "/settings", label: "Ustawienia" }]
                : []),
            ].map(({ url, label }) => {
              const active =
                path === url ||
                (url === "/materials" &&
                  (path === "/" || path.startsWith("/materials/")));
              return (
                <a
                  key={url}
                  data-route
                  href={url}
                  className={`nav-item ${active ? "active" : ""}`}
                  aria-current={active ? "page" : undefined}
                >
                  {label}
                </a>
              );
            })}
          </nav>
        )}
        <div className="sidebar-bottom">
          <span className="local-dot" /> Środowisko lokalne
          <p>Tylko dane syntetyczne</p>
          <span className="version">BETA · v0.1</span>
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
            {session?.synthetic_clip_review && (
              <span className="demo-badge">
                UAT · TYLKO MATERIAŁY SYNTETYCZNE
              </span>
            )}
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
              <Dashboard
                session={session}
                onUnauthorized={clearSession}
                path={path}
                navigate={navigate}
              />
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
