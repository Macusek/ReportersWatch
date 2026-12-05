# ReportersWatch

Lokalny prototyp akademicki automatycznej anonimizacji wideo i RTSP. **Sprint 1/7: fundament, bez anonimizacji i bez uwierzytelniania.** Używaj wyłącznie syntetycznych fixture. Ekran wejścia jest jawnie demonstracyjny; nie tworzy sesji ani nie zbiera haseł/TOTP. Nie ma uploadu, eksportu ani odzyskiwania oryginału.

## Uruchomienie lokalne

Wymagania: Python >=3.12 do jednorazowego utworzenia lokalnego sekretu, Docker Desktop z działającym silnikiem Linux, Docker Compose v2; wolne porty 8081 i 8001.

Przy pierwszym uruchomieniu:

```sh
python scripts/configure_dev.py
```

Skrypt tworzy losowe hasło w ignorowanym `.env`, nie wypisuje go i nie nadpisuje istniejącego pliku. `.env.example` zawiera wyłącznie pusty szablon. Dla istniejącego wolumenu PostgreSQL trzeba zachować jego dotychczasowe hasło w lokalnym `.env`; generator nie zmienia hasła bazy ani nie usuwa danych.

Potem start jednym poleceniem:

```sh
docker compose up --build
```

Otwórz [UI](http://localhost:8081), wybierz „Otwórz dashboard demo”. [API health](http://localhost:8001/health), [readiness](http://localhost:8001/ready), [Swagger/OpenAPI](http://localhost:8001/docs). Start API wykonuje migrację Alembic. `/health` raportuje rzeczywiste API/DB; przy awarii DB zwraca `degraded`, `/ready` zwraca 503. `/jobs` zawsze daje pustą listę demo, nie odczytuje prawdziwych zadań.

Porty są publikowane tylko na loopback. PostgreSQL i Redis nie mają portów hostowych. Hasło Compose pochodzi wyłącznie z lokalnej konfiguracji; nie jest zapisane w repozytorium. HTTP i brak MFA wykluczają wdrożenie z realnymi danymi. Nie udostępniaj aplikacji w sieci. Zatrzymanie: `docker compose down` (zachowuje dane bazy).

## Pokaz mediów bez lokalnej instalacji FFmpeg

```sh
docker build -f media_core/Dockerfile -t reporterswatch-media .
docker run --rm reporterswatch-media
docker run --rm reporterswatch-media python -m media_core probe demo_data/synthetic.mov
docker run --rm reporterswatch-media python -m media_core probe demo_data/synthetic.mp3
docker run --rm reporterswatch-media pytest media_core/tests -ra
```

Obraz generuje własne syntetyczne MP4/MOV/MP3, następnie probe wypisuje JSON kodeków, długości i rozdzielczości. Dołączenie FFmpeg w obrazie wymaga pobrania zależności podczas budowy; żadne multimedia nie są wysyłane na zewnątrz. Szczegóły lokalnego CLI i podglądu: [media_core/README.md](media_core/README.md). `reporter_voice_reference.wav` to sztuczny ton, **nie próbka głosu i nie biometria**. Preview to niezanonimizowany podgląd techniczny wyłącznie syntetycznego wzorca, nie wynik publikacyjny.

## Praca developerska bez Compose

Python >=3.12, Node.js 22+ (lub 24 LTS), PostgreSQL dla rzeczywistej gotowości API, FFmpeg i FFprobe na PATH dla mediów.

```sh
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e "./backend[dev]" -e "./media_core[dev]"
uvicorn reporterswatch_api.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

W osobnym terminalu:

```sh
cd frontend
npm ci
npm run dev
```

Vite: [localhost:5173](http://localhost:5173), proxy `/api` do backendu. Bez DB dashboard pokaże „Baza niedostępna”, API pozostanie diagnostycznie dostępne. Konfiguracja backendu: `RW_ENV=dev|test`, `RW_DATABASE_URL=postgresql+psycopg://...`, `RW_REDIS_URL=redis://...`, `RW_RETENTION_SECONDS=86400` (5..604800). Tryb production celowo blokowany przed wdrożeniem zabezpieczeń. Sekretów nie commitujemy. Konta przykładowe są nieaktywne; instrukcje opt-in w [backend/README.md](backend/README.md).

## Weryfikacja

```sh
ruff check backend media_core
ruff format --check backend media_core
pytest backend/tests media_core/tests -ra
docker compose config --quiet
```

Test PostgreSQL wymaga osobnej bazy testowej przez `RW_TEST_DATABASE_URL` (nigdy bazy z danymi). Testy mediów wymagają FFmpeg/FFprobe; niedostępne zależności są jawnie SKIP. Backend sprawdza zgodność `contracts/openapi.json` z aplikacją.

```sh
cd frontend
npm run lint
npm run api:check
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

Smoke UI używa kontrolowanych odpowiedzi API. Rzeczywistą integrację uruchom po starcie Compose: ustaw `RW_E2E_BASE_URL=http://127.0.0.1:8081` i wykonaj `npm run test:e2e` w frontend (PowerShell: `$env:RW_E2E_BASE_URL='http://127.0.0.1:8081'`). CI (`.github/workflows/ci.yml`) uruchamia testy Python z PostgreSQL/FFmpeg, web i Compose. Konfiguracja CI w repo nie oznacza wykonanego zdalnego runu. Rzeczywiste wyniki sesji: [raport sprintu 01](reports/sprint-01/report.md), [scenariusz pokazu](reports/sprint-01/demo-script.md).

## Architektura i odpowiedzialność

- Mikołaj Dorosz: backend, modele, migracja, OpenAPI i konfiguracja bezpieczeństwa.
- Jacob Czajka: niezależny media_core, kontrakty przetwarzania, FFprobe i syntetyczne fixture.
- Maciej Antosz: React/TypeScript, testy UI, Docker/CI, integracja i dokumentacja.

Zobacz [architekturę](docs/architecture.md), [decyzje](docs/PROJECT_DECISIONS.md), [otwarte kwestie](docs/OPEN_QUESTIONS.md), [mapowanie WF/NFW](docs/requirements.md) i [zależności/licencje](docs/DEPENDENCIES.md). Każdy sprint wymaga wspólnej integracji i review drugiej osoby.

Cele recall, WER, odporności na re-identyfikację oraz live <=15 s **nie zostały zmierzone**. Kolejny sprint zaczyna od auth/MFA/RBAC, szyfrowanego magazynu i bezpiecznego importu; RTSP jest późniejszym zakresem.
