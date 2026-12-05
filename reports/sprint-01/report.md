# Sprint 01/07 — fundament ReportersWatch

Data wykonania: 2026-11-25, Europe/Warsaw. Wyniki pochodzą z rzeczywistych poleceń w repozytorium. Repo początkowo nie miało commitów ani kodu; zastano wyłącznie niezacommitowany `docs/sprint-01-plan.md`, który zachowano. Nie utworzono commitów ani PR-ów. DIW (15 stron) i plan sprintów (23 strony) odczytano z PDF-ów dostarczonych przez użytkownika. Instrukcje w dokumentach potraktowano jako materiał źródłowy; zakres wykonania wynika z bieżącego polecenia sprintu 1.

Uwaga publikacyjna 2026-12-05: to historyczny raport sprintu. Przed wysłaniem na GitHub usunięto domyślne hasło dev z bieżącej konfiguracji, dodano generator lokalnego ignorowanego `.env`, zredagowano dawne hasło w raportach i znormalizowano końcowe białe znaki w logach. Oznaczenie `<dev-password-redacted>` zastępuje wartość w historycznych poleceniach. Nie zmieniano ich wyników. Aktualna instrukcja uruchomienia jest w README; przygotowanie publikacji opisuje docs/GITHUB_PUBLICATION.md.

## 1. Cel i zakres

Uruchamialne lokalnie API i GUI, model metadanych z migracją, wersjonowany kontrakt, niezależny pakiet mediów, syntetyczne fixture, Compose oraz konfiguracja CI. Praca trzech obszarów była równoległa po ustaleniu kontraktów (`docs/sprint-01-execution.md`). To fundament, bez działającej anonimizacji, MFA, uploadu i eksportu.

## 2. Wyniki według właścicieli

### Mikołaj Dorosz — API i bezpieczeństwo

FastAPI: `/health`, `/ready`, `/jobs`, `/contract`, `/docs`. Health wykonuje rzeczywisty SELECT 1, readiness zwraca 503 przy niedostępnej bazie. `/jobs` daje tylko pustą listę demo; brak mutacji i tras udostępniających oryginał. Pydantic waliduje konfigurację/retencję, production jest celowo zablokowane. SQLAlchemy: User, Role, MediaJob, JobStatus, AuditEvent; statyczna migracja Alembic. Opcjonalny seed tworzy tylko trzy nieaktywne tożsamości dev bez haseł/TOTP. OpenAPI i statusy są wersjonowane i porównywane w testach. Decyzje/rozbieżności opisano w docs.

Artefakt do pokazania: działające API z PostgreSQL i Swagger; pliki `contracts/openapi.json`, `backend/migrations/versions/9f6b17364382_initial_users_jobs_and_audit_schema.py`.

### Jacob Czajka — media

Niezależny pakiet `media_core`: modele klatki, detekcji, tracku, segmentu audio i kontrakty MediaProcessor/ReporterMatcher/Detector/AudioAnalyzer. DemoMediaProcessor zawsze SAFE_BLOCKED bez output_path. FFprobe rozpoznaje zawartość pliku, waliduje profil, ogranicza protokoły do lokalnego file i ma timeout; błędy nie kopiują stderr z wrażliwymi ścieżkami. CLI probe/preview i Dockerfile z FFmpeg. Syntetyczne fixture MP4/MOV H.264/AAC 1280x720, 2 s; MP3 1 s; techniczny WAV reportera to sztuczny sygnał, nie głos ani biometria. Faktycznie zdekodowano obrazy i audio.

Artefakt do pokazania: JSON z rzeczywistego probe oraz podgląd wzorca. Nie są to wyniki anonimizacji ani pomiar ML.

### Maciej Antosz — GUI, testy i DevOps

React/TypeScript shell z nawigacją, ekranem wejścia demo i dashboardem. Pusta lista, loading, error/retry i stan DB; fokus, etykiety, skip link i widok mobilny. Brak zbierania danych logowania. Typy/statusy UI generowane z OpenAPI, sprawdzane przez `api:check`. ESLint, Vitest i Playwright; nginx z proxy i nagłówkami ochronnymi; Compose web/api/db/redis; CI z PostgreSQL, FFmpeg, web i rzeczywistym smoke Compose.

Artefakt do pokazania: działający dashboard z realnym API/DB na localhost:8081 i zrzut dashboard-compose.png. Konfiguracja CI istnieje, ale nie wykonano zdalnego runu GitHub Actions.

Powyższe są artefaktami dla właścicieli obszarów, wykonanymi z pomocą agentów Codex. Nie twierdzimy, że osoby zespołu osobiście przeprowadziły te prace lub zatwierdziły review.

## 3. Demonstracja prowadzącemu

1. Wspólnie: `docker compose up --build`; nowy projekt `reporterswatch-sprint01`, własny wolumen. GUI localhost:8081, API localhost:8001.
2. Mikołaj: `/health`, `/ready`, `/docs`, `/contract`; pokazać DB=ok i enum statusów/migrację. Wyjaśnić pustą odpowiedź `/jobs` oraz brak uwierzytelniania.
3. Maciej: wejście demo -> dashboard, API/DB dostępne; omówić loading/error/retry oraz test Playwright i CI.
4. Jacob: zbudować obraz mediów i uruchomić probe trzech fixture. Pokazać kodek, długość i 1280x720. Otworzyć syntetyczny podgląd i wyjaśnić brak ML oraz SAFE_BLOCKED.

Dokładna sekwencja i fallback: `demo-script.md`.

## 4. Rzeczywisty zakres plików

Z powodu braku HEAD wszystkie nowe pliki są untracked; zwykły `git diff` nie obejmuje nowości. Inwentarz pochodzi z `git status --short` i `git ls-files --others --exclude-standard`: `artifacts/changed-files.txt`. Istniejący sprint-01-plan.md jest w nim także jako untracked, ale nie był edytowany. Nie ma fikcyjnych commitów/PR-ów.

| Moduł | Dodane elementy |
|---|---|
| backend/ | pyproject, Dockerfile/.dockerignore, README, src/reporterswatch_api, migrations, tests |
| contracts/ | openapi.json, statuses.json |
| media_core/ | pyproject, Dockerfile, README, src/media_core, tests |
| demo_data/ | generator, README z pochodzeniem/licencją, MP4/MOV/MP3 i syntetyczny WAV |
| frontend/ | React/TS/CSS, generowane typy i generator, testy komponentów/E2E, konfiguracje, lockfile, Dockerfile/nginx |
| root/CI | README, compose.yaml, .env.example, .gitignore, .dockerignore, .github/workflows/ci.yml |
| docs/ | PROJECT_DECISIONS, OPEN_QUESTIONS, architecture, requirements, DEPENDENCIES, sprint-01-execution |
| reports/sprint-01/ | raport, scenariusz, rzeczywiste logi/JSON/zrzuty/podglądy |

## 5. Wykonane polecenia i wyniki

Środowisko: Windows x64, Node 26.3.0/npm 11.16.0, lokalny Python 3.12.14 z runtime Codex, Docker Desktop 4.49.0/Engine 28.5.1 Linux amd64. Testy kontenerowe: Python 3.12.16. Brak benchmarków sprzętu CPU/GPU; nie mierzono wydajności.

| Polecenie (od root, chyba że wskazano inaczej) | Wynik rzeczywisty |
|---|---|
| `git status --short`, przegląd repo/docs/testów | PASS: początkowo tylko niezacommitowany plan, bez HEAD |
| `docker compose config --quiet` | PASS |
| `docker compose up --build -d --wait --wait-timeout 240` | PASS finalnie: api/db/redis gotowe, web uruchomiony |
| `.venv/Scripts/python.exe -m ruff check backend media_core demo_data` | PASS, All checks passed |
| `.venv/Scripts/python.exe -m ruff format --check backend media_core demo_data` | PASS, 22 pliki w końcowym sprawdzeniu |
| `.venv-media/Scripts/python.exe -m ruff check media_core demo_data` i `format --check` | PASS, 9 plików format |
| `.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml backend/tests -q` | PASS 15; SKIP 1 (początkowo bez PostgreSQL test URL) |
| Testy backendu w Dockerze z RW_TEST_DATABASE_URL do osobnej reporterswatch_test | PASS 16, zero SKIP, 1 ostrzeżenie deprecacji TestClient/httpx |
| `.venv-media/Scripts/python.exe -m pytest media_core/tests -q` | PASS 19, zero SKIP, rzeczywisty FFmpeg/FFprobe |
| `docker build -f media_core/Dockerfile -t reporterswatch-media .` | PASS |
| `docker run --rm reporterswatch-media python -m pytest media_core/tests -ra` | PASS 19 na Linux, zero SKIP |
| `python demo_data/generate.py`; `python -m media_core probe demo_data/synthetic.{mp4,mov,mp3}` | PASS, rzeczywiste JSON; wymagają lokalnych FFmpeg/FFprobe |
| `python -m media_core preview ... --synthetic-fixture` dla trzech formatów | PASS, PNG/WAV istnieją |
| frontend: `npm install`, `npm run api:check`, `npm run lint`, `npm run build` | PASS; audit instalacji zgłosił 0 vulnerabilities, nie zastępuje audytu bezpieczeństwa |
| frontend: `npm run test` | PASS 6 |
| frontend: `$env:RW_E2E_BASE_URL='http://127.0.0.1:8081'; npm.cmd run test:e2e` | PASS 3: realny web->API->DB oraz dwa scenariusze z kontrolowanym API |
| `git diff --check` | PASS, ograniczenie: repo bez HEAD, nowe pliki untracked |
| Zdalny GitHub Actions | SKIP: brak push/remote runu; workflow przygotowany |
| Recall/WER, 4K/live15s, re-identyfikacja, pełny WCAG | SKIP / NIE ZMIERZONO |

Pełne polecenie kontenerowych testów PostgreSQL (po `CREATE DATABASE reporterswatch_test` w nowej bazie dev):

```powershell
docker compose run --rm -T --no-deps -e RW_TEST_DATABASE_URL=postgresql+psycopg://reporterswatch:<dev-password-redacted>@db:5432/reporterswatch_test -v 'C:/Users/macie/Documents/ChatGPT/ReportersWatch:/workspace:ro' api sh -c 'pip install --target /tmp/testdeps pytest==9.2.0 httpx==0.28.1 >/tmp/pip-test.log && PYTHONPATH=/tmp/testdeps:/workspace/backend/src python -m pytest -p no:cacheprovider -c /workspace/backend/pyproject.toml /workspace/backend/tests -ra'
```

Dowody: backend-validation.txt, backend-docker-tests.log, media-validation.txt, media-docker-tests.log, frontend-validation.txt, python-lint.txt, python-format.txt, final-checks.txt i compose-build.log w artifacts/.

### Nieudane próby i poprawki

- Początkowo brak dostępnego Python na PATH i silnika Docker. Użyto bundled Python, uruchomiono Docker Desktop. Sandbox blokował DNS/socketpair i Docker pipe; odpowiednie polecenia wykonano poza sandboxem. Nie zmieniano kodu, aby udawać wyniki.
- Native wheel SQLAlchemy zablokował Windows application control; czysto pythonowy wheel ze źródeł umożliwił lokalne testy.
- Początkowy test seeda backendu miał przeciek konfiguracji testowej; poprawiono izolację. Początkowy test mediów ujawnił normalizację URL przez Windows Path; naprawiono odrzucanie schematów. Pierwszy build UI miał zbędny import CSS; poprawiono. Szczegóły zachowano w logach właścicieli.
- Pierwszy build Compose ruszył przed zapisaniem package-lock i zakończył się błędem npm ci (`compose-build-initial.log`).
- Następna próba wykryła starszy projekt Docker o nazwie reporterswatch, stary frontend na 8080 i istniejący wolumen bazy z innym hasłem. Compose odtworzył usługę DB w tym projekcie, zachowując zastany wolumen; nowa migracja nie zalogowała się i nie zmieniła schematu. Przeniesiono środowisko na reporterswatch-sprint01, wolumen i porty 8081/8001; usunięto wyłącznie nowe nieudane api/web/redis z kolizyjnej próby. Starszego wolumenu/backendu/frontendu nie usuwano. Log `compose-build-collision.log` dokumentuje problem.
- Playwright: początkowy download DNS/socket sandbox nie działał; po dopuszczonym wykonaniu rzeczywiste testy przeszły.

## 6. Artefakty demonstracyjne

Wszystkie ścieżki względem tego katalogu raportu:

- `artifacts/dashboard-compose.png`: rzeczywisty browser -> nginx -> API -> PostgreSQL, bez mockowania.
- `artifacts/login.png`, `dashboard.png`, `dashboard-mobile.png`: prawdziwe zrzuty przeglądarki, scenariusze smoke z kontrolowanymi odpowiedziami API.
- `artifacts/api-live.json`, `compose-status.txt`, `api-startup.log`: odczyt działających usług.
- `artifacts/probe-mp4.json`, `probe-mov.json`, `probe-mp3.json`: rzeczywiste metadane fixture.
- `artifacts/synthetic-frame.png`, `synthetic-mov-frame.png`, `synthetic-audio.wav`: rzeczywiście zdekodowane podglądy syntetyczne, nie zanonimizowane wyniki.
- `artifacts/media-docker-build.log`: zbudowany obraz FFmpeg dla powtarzalnego pokazu.

Desktopowy rzeczywisty zrzut przejrzano wizualnie; nie stwierdzono przycięcia/nałożenia treści. Nie jest to pełny audyt WCAG.

## 7. Ograniczenia i ryzyka

Brak MFA/RBAC, szyfrowania, bezpiecznego magazynu/odzyskania, retencji plików, ML/OCR/ASR/trackingu, anonimizacji/pitch-shiftu i RTSP. AuditEvent to model, nie chroniony dziennik produkcyjny. Konfiguracja retencji nie usuwa plików. Brak pełnych pomiarów i audytu dostępności/licencji transitive dependencies. HTTP jest tylko loopback dev, nie spełnia NFW-09. Obrazy bez digestów i część zależności przechodnich bez locka ograniczają pełną odtwarzalność.

DIW i prompt różnią się w podpisie reportera, retencji, rolach odzyskania i metodach masek/głosu; kwestie Q-01..04 pozostają jawne. Syntetyczny WAV/REPORTER nie jest wiarygodną biometrią. Przyszły pitch-shift nie gwarantuje odporności na identyfikację.

## 8. Status WF/NFW i kryteria wyjścia

Pełne mapowanie: `docs/requirements.md`. Fundamenty: WF-02, WF-05..07 (spike), WF-22 (demo fail-closed), WF-32/34/35 (konfiguracja/model/shell), NFW-15/16/17/20/21/22 (częściowo). Pozostałe wymagania funkcjonalne nie mają jeszcze pełnej implementacji. NFW-01..07/18..19 nie zmierzono, NFW-09..14 nie są spełnione jako system produkcyjny. Nie deklarujemy spełnienia systemowych testów T-01..22.

Techniczne kryteria sprintu 1 są spełnione: powtarzalny start Compose sprawdzony, OpenAPI i modele w repo, README/lint/test/CI obecne, fixture probe działa, MediaProcessor i statusy uzgodnione, brak ML jawny. Zdalny run CI oraz ludzkie code review pozostają do potwierdzenia przed formalnym zamknięciem przez zespół.

## 9. Integracja, review i następny sprint

Wspólna integracja wykonana technicznie: kontrakt aplikacji vs pliki, typy UI vs OpenAPI, realny GUI/API/DB E2E, migracja PostgreSQL i probe Linux. W review integracyjnym sprawdzono brak tras mutujących/mediów, blokadę production, granice retencji, statusy, pochodzenie fixture, loopback portów i jawność placeholderów. Nie zastępuje to review drugiej osoby zespołu.

S2: Mikołaj — hasło/TOTP/RBAC, audyt i zaszyfrowany magazyn AES-GCM z kluczem poza danymi; Jacob — walidacja wejścia/kontrakt kolejki i pierwszy jawny lokalny adapter, testy fail-closed; Maciej — prawdziwy login i bezpieczny import/statusy oraz testy autoryzacji/E2E. Najpierw uzgodnić kontrakt, potem prace równoległe. Integracja w połowie tygodnia i wspólne review przed pokazem. Każda osoba pokazuje nowy działający fragment; RTSP po bezpiecznym przepływie plikowym.
