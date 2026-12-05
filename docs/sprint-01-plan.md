# Sprint 01 — kontrakty i prace równoległe

Repozytorium początkowo zawiera wyłącznie `.git`, bez commitów, DIW, testów i konfiguracji. Źródłem decyzji jest prompt sprintu, zapisany w PROJECT_DECISIONS.md. Nie przypisujemy numerów WF/NFW bez DIW.

## Własność
- Mikołaj: `backend/`, `contracts/openapi.json`, decyzje i pytania. FastAPI, konfiguracja, modele DB, health/readiness, dev konta.
- Jacob: `media_core/`, `demo_data/`, testy mediów. Wymienne protokoły, FFprobe, syntetyczne fixture i podglądy.
- Maciej: `frontend/`, Compose, CI, README, architektura, integracja, raport i demonstracja.

## Kontrakt v0.1
- API prefix: brak. `GET /health`: `{status: "ok"|"degraded", api: "ok", db: "ok"|"unavailable"}` (200, diagnostyka). `GET /ready`: ten sam model, 200 lub 503.
- `GET /jobs`: `{items: [], total: 0}`. Sprint 1 zwraca wyłącznie pustą listę demonstracyjną, bez dostępu do mediów; prawdziwy endpoint wymaga uwierzytelniania w kolejnym sprincie.
- Role: EDITOR, ADMIN, ORIGINAL_RECOVERY.
- Statusy: NEW, VALIDATING, QUEUED, PROCESSING, IN_REVIEW, APPROVED, EXPORTED, FAILED, SAFE_BLOCKED, EXPIRED.
- UI: ekran logowania jawnie demonstracyjny, bez zbierania hasła/TOTP i bez pozorowania sesji; przycisk przechodzi do pustego dashboardu. Nie ma uploadu, eksportu ani odzyskiwania.
- Backend Python >=3.12, `backend/pyproject.toml`, aplikacja `reporterswatch_api.main:app`, port 8000; env `RW_ENV`, `RW_DATABASE_URL`, `RW_REDIS_URL`, `RW_RETENTION_SECONDS`. PostgreSQL + SQLAlchemy + Alembic.
- Media: niezależne `media_core/pyproject.toml`, pakiet `media_core`; bez importów backendu. `MediaProcessor` protocol: `process(request: ProcessingRequest) -> ProcessingResult`. Żaden placeholder nie zwraca oryginału jako zanonimizowanego wyniku.
- Metadane FFprobe: kontener, czas, kodeki, wymiary, bez logowania treści. CLI i fixture generator mają udokumentowane komendy.
- Integracja i review: wspólna weryfikacja nazw/statusów, OpenAPI, Compose i testów przed raportem. CI sprawdza zgodność wersjonowanego OpenAPI z aplikacją.
