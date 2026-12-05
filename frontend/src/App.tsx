import { useEffect, useRef, useState } from 'react'
import { getDashboard, type HealthResponse } from './api'

type DashboardState = { state: 'loading' } | { state: 'error' } | { state: 'ready'; health: HealthResponse }

function Dashboard() {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<DashboardState>({ state: 'loading' })
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [])
  useEffect(() => {
    const controller = new AbortController()
    getDashboard(controller.signal).then(({ health }) => { if (!controller.signal.aborted) setResult({ state: 'ready', health }) }).catch(() => { if (!controller.signal.aborted) setResult({ state: 'error' }) })
    return () => controller.abort()
  }, [attempt])
  return <>
    <div className="page-heading"><div><p className="eyebrow">STUDIO REDAKCYJNE / 01</p><h1 ref={heading} tabIndex={-1}>Twoje materiały</h1><p>Bezpieczny materiał zaczyna się od uważnego przeglądu.</p></div><span className="tag">Sprint 01 · fundament</span></div>
    <section className="notice" aria-label="Ograniczenia prototypu"><span className="notice-icon" aria-hidden="true">i</span><div><strong>Prototyp akademicki — tryb demonstracyjny</strong><p>Anonimizacja, logowanie MFA, upload i eksport nie są jeszcze dostępne. Nie przesyłaj prawdziwych materiałów ani danych osobowych.</p></div></section>
    <div className="summary-grid"><section className="summary"><span>Środowisko</span><strong>Lokalne</strong><small>Przetwarzanie on-premises</small></section><section className="summary"><span>Zadania demonstracyjne</span><strong>0<span className="unit"> plików</span></strong><small>Bez zapisanych multimediów</small></section><section className="summary"><span>Połączenie API / baza</span><strong className="connection">{result.state === 'loading' ? 'Sprawdzanie…' : result.state === 'error' ? 'Brak połączenia' : result.health.db === 'ok' ? 'Dostępne' : 'Baza niedostępna'}</strong><small>{result.state === 'ready' ? `API: ${result.health.api} · DB: ${result.health.db}` : 'Stan z endpointu /health'}</small></section></div>
    <section className="jobs" aria-labelledby="jobs-heading"><div className="section-heading"><h2 id="jobs-heading">Lista zadań</h2><span>Pliki offline</span></div><div className="table-heading" aria-hidden="true"><span>Materiał</span><span>Status</span><span>Retencja</span></div>
      {result.state === 'loading' && <div className="empty" role="status"><span className="spinner" aria-hidden="true"/><h3>Wczytywanie zadań</h3><p>Łączymy się z lokalnym API.</p></div>}
      {result.state === 'error' && <div className="empty" role="alert"><span className="empty-symbol" aria-hidden="true">!</span><h3>Nie udało się pobrać danych</h3><p>Sprawdź, czy backend działa, i spróbuj ponownie.</p><button onClick={() => { setResult({ state: 'loading' }); setAttempt(value => value + 1) }}>Spróbuj ponownie</button></div>}
      {result.state === 'ready' && <div className="empty"><span className="empty-symbol" aria-hidden="true">▤</span><h3>Tu pojawią się Twoje materiały</h3><p>Lista jest pusta. Import i przetwarzanie plików<br/>zostaną dodane w kolejnych sprintach.</p><span className="subtle-tag">Eksport wymaga akceptacji redaktora</span></div>}
    </section>
    <section className="next-step"><span className="eyebrow">ZASADA PRACY</span><h2>Najpierw kontrola. Potem publikacja.</h2><p>Każdy plik będzie osobnym zadaniem. Wynik po korekcie będzie wymagał ponownej akceptacji przed eksportem.</p><div className="steps" aria-label="Planowany przepływ"><span>01 Import</span><span>02 Anonimizacja</span><span>03 Przegląd</span><span>04 Akceptacja</span></div></section>
  </>
}

export default function App() {
  const [demo, setDemo] = useState(false)
  return <div className="app"><a className="skip-link" href="#main">Przejdź do treści</a><aside className="sidebar"><a className="brand" href="/" aria-label="ReportersWatch — początek"><span className="brand-mark" aria-hidden="true">RW<span/></span><span>Reporters<span className="brand-light">Watch</span><small>STUDIO ANONIMIZACJI</small></span></a><div className="workspace-label">PRZESTRZEŃ ROBOCZA</div><nav aria-label="Nawigacja główna"><button className={demo ? 'nav-item active' : 'nav-item'} onClick={() => setDemo(true)} aria-current={demo ? 'page' : undefined}><span aria-hidden="true">▦</span> Materiały<span className="nav-count">0</span></button><span className="nav-item unavailable"><span aria-hidden="true">◉</span> Transmisje live<small>W planie</small></span></nav><div className="sidebar-bottom"><span className="local-dot"/> Środowisko lokalne<p>Demo bez danych wrażliwych</p><span className="version">PROTOTYP · v0.1</span></div></aside><div className="content"><header className="topbar"><span>ReportersWatch / {demo ? 'Materiały' : 'Dostęp'}</span><span className="demo-badge">DEMO</span></header><main id="main">{demo ? <Dashboard/> : <section className="login"><p className="eyebrow">ODPOWIEDZIALNA PUBLIKACJA</p><div className="login-mark" aria-hidden="true">RW</div><h1>Przestrzeń bezpiecznej redakcji.</h1><p className="login-intro">Lokalne narzędzia do ochrony tożsamości w materiałach reporterskich.</p><div className="login-card"><span className="tag">Ekran logowania · podgląd</span><h2>Poznaj środowisko demonstracyjne</h2><p>To fundament aplikacji. Logowanie hasłem i TOTP nie jest jeszcze zaimplementowane. Demo nie tworzy sesji i nie zbiera danych logowania.</p><button onClick={() => setDemo(true)}>Otwórz dashboard demo <span aria-hidden="true">→</span></button><small>Brak ML i rozpoznawania biometrycznego w tym sprincie.</small></div><p className="login-footer">Projekt akademicki · Sprint 1 z 7</p></section>}</main><footer>ReportersWatch <span>Ochrona tożsamości wymaga kontroli redaktora.</span></footer></div></div>
}
