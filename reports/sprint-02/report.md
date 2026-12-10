# Sprint 02/07 — MFA, import i walidacja materiału

Data: 2026-12-09, Europe/Warsaw. Stan wejściowy był czysty, HEAD `7ef07ae`. Repo oraz dokumentację/DIW i raporty S1 przejrzano przed zmianami. Potwierdzono zdalny CI S1 [47554736346 — success](https://github.com/Macusek/ReportersWatch/actions/runs/47554736346). S2 wykonano lokalnie, bez tworzenia commitów/PR-ów ani pushu; wyników S2 nie przypisujemy historycznemu CI.

## 1. Cel i zakres

Działające lokalne logowanie hasłem i TOTP, wygasająca sesja, serwerowy RBAC/CSRF, pojedynczy upload, wybór cech/profilu, walidacja mediów i trwałe metadane. Przyjęty oryginał szyfrujemy przed trwałym zapisem. Pipeline nadal daje SAFE_BLOCKED bez wyniku anonimowego i bez eksportu. Oddzielny rzeczywisty baseline OpenCV nie odblokowuje publikacji.

Przed implementacją zapisano podział i interfejsy w `docs/sprint-02-plan.md`. Trzy obszary rozwijano równolegle; root integrował konfigurację, Compose/CI, dokumentację i testy. Nazwiska poniżej oznaczają właścicieli obszarów i artefakty do ich prezentacji; nie twierdzimy, że osoby osobiście wykonały kod lub ludzkie review agentów.

## 2. Mikołaj Dorosz — backend/bezpieczeństwo

- Lokalne konta: scrypt z losową solą, zaszyfrowane sekrety TOTP, kontrola replay licznika i ograniczenie prób logowania. Błędy nie odsyłają hasła/kodu ani surowego wejścia Pydantic.
- Sesje w DB: hash losowego tokenu, wygaśnięcie, cookie HttpOnly/SameSite Strict, logout/revokacja. CSRF związany z sesją, kontrola Origin. RBAC importu EDITOR/ADMIN; ORIGINAL_RECOVERY dostaje 403. Zadania właściciela, ADMIN widzi wszystkie; cudzy UUID daje 404.
- Multipart po auth/RBAC, limit pamięci i jeden import naraz. Surowe bufory wyłącznie w pamięci/tmpfs; przy braku bezpiecznego bufora 503. Sygnatura/rozszerzenie, wszystkie strumienie, czas/wymiary/kodeki i decode sprawdza realny media_core. Wynik poprawnego importu: 201, UUID, cechy/profil, metadane, checksum w DB, expires_at, SAFE_BLOCKED.
- AES-256-GCM: trwały magazyn zawiera wyłącznie szyfrogram, klucz poza wolumenem i Git. Testy sprawdziły roundtrip, checksum i sprzątanie przy błędzie przetwarzania/szyfrowania/commitu. Nie ma endpointu odszyfrowania, pobierania oryginału, akceptacji ani eksportu.
- Migracja S1→S2, model sesji/throttle i audyt metadanych. Dev bootstrap jawny, idempotentny, bez resetu aktywnych kont i bez stałych haseł. OpenAPI 0.2 opisuje sesję, CSRF, multipart i błędy; UI generuje typy z tego kontraktu.

Do pokazania: rzeczywisty login TOTP, chronione `/jobs`, 403 roli odzyskiwania, metadane zadania i Swagger. Proces API działa jako UID/GID 1000; root wykonuje tylko migrację/bootstrap przed obniżeniem uprawnień.

## 3. Jacob Czajka — media

`validate_file(Path, original_filename)` sprawdza nagłówki i zgodność rozszerzenia, marki kontenera, wszystkie ścieżki AV, H.264/H.265/AAC lub samodzielny MP3, długości <=30 min i wideo 720p–4K. Początkowe 0,5 s każdej ścieżki dekoduje lokalny FFmpeg. Brak binariów daje kontrolowaną niedostępność, a nie pozorną walidację. Testowano realne MP4/MOV/MP3/HEVC i negatywne dodatkowe ścieżki, 320x240 oraz 40-minutową oś czasu.

`HaarFaceDetector` korzysta z lokalnej kaskady OpenCV, implementuje wymienny Detector i wykonuje rzeczywistą inferencję. Na własnym geometrycznym fixture zwrócił **0 detekcji** — wynik zachowano w JSON i obrazie; nie zastąpiono go mockiem. To baseline bez trackingu, biometrii i wykazanej jakości. Confidence=0 jest niekalibrowanym sentinelem. OCR/tablice mają jawnie niewdrożone adaptery. Fixture są własne, syntetyczne, CC0; źródła/licencje opisano w demo_data/README.md i media_core/THIRD_PARTY.md.

Do pokazania: validate MP4/MOV/MP3, JSON kodeków/czasu/wymiarów, odrzucenie over-30min.mp4 oraz CLI detect z jawnym wynikiem 0 i ograniczeniami. Nie ma twierdzeń o recall, WER ani skuteczności anonimizacji.

## 4. Maciej Antosz — UI/testy/DevOps

Prawdziwy formularz hasło+TOTP (maskowane pola), odtworzenie i wylogowanie sesji, formularz pliku/cech/profilu demo, stan walidacji bez fikcyjnego procentu, błędy/fokus i lista/szczegóły zadań z UUID i expires_at. UI opisuje SAFE_BLOCKED, brak eksportu i placeholder reportera. Limit 256 MiB oraz pojedynczy import są widoczne. Brak tokenu sesji w localStorage.

Nginx przekazuje Host dla kontroli Origin, wyłącza buforowanie proxy i używa tmpfs na cache/bufory. API ma osobny tmpfs; trwały wolumen zawiera szyfrogramy. Zachowano bazę i nazwę projektu Compose reporterswatch-sprint01, aby aktualizacja nie tworzyła pustej bazy w miejsce S1. To nazwa infrastruktury, nie zakres sprintu.

Typy UI są generowane z OpenAPI; dodano Prettier, zachowano ESLint/Vitest/Playwright. Zgodne aktualizacje zależności przechodnich usunęły zgłoszenia npm audit bez `--force`. CI obejmuje nowe testy i rzeczywiste MFA/import z prywatną konfiguracją dev. Nowego zdalnego CI nie uruchomiono bez pushu; wszystkie poniższe wyniki wykonano lokalnie.

## 5. Rzeczywista demonstracja i kolejność

1. Wspólnie: `python scripts/configure_dev.py`, `docker compose up --build`; UI localhost:8081, API localhost:8001. Konta/sekrety czytać prywatnie, nie dołączać ich do pokazu ani raportu.
2. Mikołaj: MFA redaktora, sesja po odświeżeniu, `/docs`; następnie konto ORIGINAL_RECOVERY i 403 przy imporcie z poprawną sesją/CSRF.
3. Jacob: probe/validate trzech formatów i odrzucenie 40-minutowego fixture; pokazać ograniczenie Haar na rysunku syntetycznym.
4. Maciej: upload w UI, wybór FACE/TEXT/VOICE/profilu, walidacja, stabilny UUID/cechy/metadane/retencja i SAFE_BLOCKED. Nieprawidłowy plik daje błąd; brak sesji/CSRF nie pozwala ominąć serwera.

Szczegóły i fallback: `demo-script.md`.

## 6. Pliki i moduły na podstawie rzeczywistego stanu Git

`artifacts/changed-files.txt` obejmuje `git diff --name-status HEAD` i nowe pliki z `git ls-files --others --exclude-standard`; zwykły diff nie obejmuje plików untracked. Nie utworzono fikcyjnych commitów ani PR-ów.

| Obszar | Rzeczywiste zmiany |
|---|---|
| backend/ | auth.py, security.py, importer.py, http_safety.py; main/config/models/schemas/dev_accounts; migracja 2a0200000001; entrypoint/Dockerfile; README i testy auth/importu/migracji |
| contracts/ | wygenerowany OpenAPI 0.2 z sesją/CSRF/błędami; statusy zachowane |
| media_core/ | walidacja wszystkich ścieżek i sygnatur, decode smoke, detektory, CLI, zależności OpenCV/NumPy, testy i THIRD_PARTY |
| demo_data/ | generator i własny synthetic-face.png, opis źródeł/licencji |
| frontend/ | MFA/sesja, Dashboard/ImportForm, typy/API, style, testy jednostkowe/E2E, nginx, formatter i lockfile |
| scripts/ | upgrade prywatnej konfiguracji/secrets oraz 3 testy bez rotacji istniejących sekretów |
| Compose/CI/docs | tmpfs, wolumen szyfrogramów, bootstrap; testy/CI; README, architektura, decyzje/pytania/WF-NFW; plan i raport |

## 7. Polecenia i faktyczne wyniki

Host Windows x64, lokalny Python 3.12.14/runtime Codex; testy Linux: Python 3.12.16, Docker Desktop Linux. Nie wykonywano benchmarku CPU/GPU ani pomiarów jakości. Dokładne polecenia środowisk agentów i nieudane próby znajdują się w artifacts/*-validation.txt.

| Komenda / sprawdzenie | Wynik |
|---|---|
| `python scripts/configure_dev.py` | PASS, stare hasło/klucz zachowane, brakujące sekrety wygenerowane bez wypisywania |
| `docker compose up --build -d --wait --wait-timeout 240` | PASS na końcowych kontenerach |
| `docker compose config --quiet` | PASS |
| `ruff check backend media_core demo_data scripts` | PASS |
| `ruff format --check backend media_core demo_data scripts` | PASS, 35 plików |
| `pytest backend/tests media_core/tests scripts/tests -ra` w kontenerze z osobnym PostgreSQL | **89 PASS, zero SKIP**, 3 ostrzeżenia deprecacji, 19,83 s |
| Lokalny backend przed integracją PG | PASS 31, SKIP 1; następnie 2 regresje PASS, w tym aktualizacja S1. Finalny Linux wyżej obejmuje wszystkie 33 testy backendu. |
| Lokalny media_core | 53 PASS, rzeczywiste binaria i OpenCV |
| frontend: api:check, format:check, lint, build | PASS |
| frontend: `npm test` | **12 PASS** |
| frontend: `RW_E2E_BASE_URL=http://127.0.0.1:8081 RW_E2E_CREDENTIALS_FILE=../secrets/demo-accounts.json npm run test:e2e` | **4 PASS, zero SKIP, 43,5 s**, dokładny końcowy Compose: 2 kontrolowane UI i 2 rzeczywiste scenariusze MFA/import/RBAC |
| Rzeczywisty upload 40-minutowego syntetycznego MP4 przez API | **422**, zero nowych zadań; `server-over-30min.json` |
| `npm audit` | PASS, 0 zgłoszonych podatności; nie zastępuje pełnego audytu bezpieczeństwa |
| `/health`, `/ready`, UID procesu i mounty tmpfs | PASS: API/DB ok, proces UID1000, bufory API/nginx tmpfs |
| Kontrola magazynu po testach | PASS: 0 plików raw w stagingu, 12 obiektów z nagłówkiem szyfrogramu; roundtrip/tamper sprawdzają testy backendu |
| `git diff --check` | PASS |
| Gitleaks i kontrola zgodności z prywatnymi sekretami dev | PASS, zero wykryć; artifacts/security-check.txt i gitleaks-current.json |
| Zdalny GitHub Actions dla S2 | SKIP — nie wykonano commit/push; workflow przygotowany, lokalne testy go nie zastępują |
| Recall/WER/re-identyfikacja/4K/live15s/full WCAG | NIE ZMIERZONO / SKIP |

Testy Linux uruchomiono przez `docker compose run --rm --no-deps --entrypoint sh` z montowaniem repo read-only, wyłączonym bootstrapem i zależnościami pytest/httpx w tmpfs. Helper ustawiał RW_TEST_DATABASE_URL z lokalnej konfiguracji, bez wypisywania DSN/hasła; nową bazę rw_sprint02_final_<id> tworzono przed testami i usuwano po nich. Nie testowano na bazie aplikacji. Polecenie i końcowy output odtwarza `python-final-linux.log` oraz opis w `verification.md`.

### Nieudane próby, poprawki i ograniczenia dowodu

- Zaktualizowany runtime Windows unieważnił stare venv; użyto nowych środowisk. Native wheel SQLAlchemy blokowała kontrola aplikacji Windows — źródłowy wheel rozwiązał problem. DNS/socketpair/Docker pipe wymagały dopuszczonego wykonania poza sandboxem, bez osłabiania kodu.
- Pierwsza wspólna próba Linux: 87 PASS / 1 FAIL — test MP3 oczekiwał 1000 ms, Debian FFprobe zwrócił 1080 ms paddingu. Ograniczony test nominalnej sekundy dopuszcza teraz 1000–1150 ms; MP4/MOV nadal 2000 ms. Produkcyjny limit 1 800 000 ms nie zmienił się. Finalny przebieg obejmuje też nową regresję migracji i ma 89 PASS.
- Początkowy rzeczywisty E2E trafił na przebudowę web i odmowę połączenia. Kolejna łączona próba skończyła timeoutem przy ręcznie zarządzanym drugim kontekście/cleanup; pierwotnej przyczyny wydłużenia nie potwierdzono. Rozdzielono niezależne scenariusze redaktora i odzyskiwania na standardowe konteksty fixture, bez usuwania asercji. Następny przebieg ujawnił nieprecyzyjny selektor nagłówka recovery; poprawiono exact:true. Końcowy wspólny przebieg 4 PASS jest zapisany, wcześniejszych błędów nie usunięto z logu.
- Nginx wymagał zachowania Host dla kontroli Origin i ochrony własnych buforów raw. Zweryfikowano konfigurację i tmpfs w działającym Compose.
- npm audit początkowo zgłosił podatności przechodnie; zgodna aktualizacja lockfile bez force dała końcowo 0. To nie jest deklaracja produkcyjnego bezpieczeństwa.

## 8. Artefakty demonstracyjne

Wszystkie ścieżki względem reports/sprint-02/:

- `artifacts/dashboard-compose.png`: rzeczywisty post-login upload, zapisane dane i SAFE_BLOCKED; nie mock. Przejrzano wizualnie, bez przycięć.
- `artifacts/login.png`: pusty formularz; `dashboard-mocked.png`, `dashboard-mobile-mocked.png`: rzeczywiste zrzuty kontrolowanych scenariuszy UI, jawnie oznaczone jako mockowane dane.
- `artifacts/frontend-e2e-final.txt`, `frontend-checks-final.txt`, `frontend-validation.txt`, `frontend-audit.txt`, `frontend-privacy.txt`: wyniki i wcześniejsze błędy.
- `artifacts/python-final-linux.log`, `python-initial-linux.log`, `backend-validation.txt`, `media-validation.txt`, `python-lint-final.txt`, `python-format-final.txt`: testy i ograniczenia środowiska.
- `artifacts/validate-{mp4,mov,mp3}.json`, `haar-baseline.json`, `haar-baseline.png`, `validation-fixtures/over-30min.mp4`, `over-30min-rejection.txt`, `server-over-30min.json`: faktyczne fixture/wyjścia, nie wyniki anonimizacji.
- `artifacts/compose-build.log`, `compose-status.txt`, `api-readiness.json`, `api-process.txt`: rzeczywisty start, DB i UID. Sekrety dev i surowe prywatne multimedia nie są artefaktami raportu.
- `artifacts/storage-check.json`, `nginx-build-options.txt`, `security-check.txt`, `gitleaks-current.json`: sprzątanie stagingu, faktyczna ścieżka bufora nginx w tmpfs oraz kontrola sekretów.

## 9. Ryzyka i wymagania WF/NFW

Mapa: `docs/requirements.md`, kwestie Q-01..14 w OPEN_QUESTIONS. WF-01..03 działają w lokalnym dev; WF-05..08 mają prawdziwą walidację/import i zapis cech. WF-09 tylko baseline bez trackingu; WF-04/15..17 to interfejs/placeholder, bez biometrii. WF-30 ma szyfrowany magazyn, WF-35 częściowy audyt. WF-22/NFW-17: przy braku pipeline'u blokujemy wynik.

Nie ukończono pipeline'u/OCR/tablic/ASR/głosu, przeglądu/korekt/akceptacji/eksportu/odzyskania ani RTSP. Brak automatycznego kasowania, rotacji/backupów kluczy, obsługi osieroconych szyfrogramów po awarii, produkcyjnego MFA enrollmentu/resetu, TLS i audytu niezmienialności. Hasła/sesje to implementacja demo, nie deklaracja pełnego hardeningu. Swap hosta wymaga zabezpieczenia przed realnymi danymi. Limity 256 MiB/jeden import/max8 ścieżek/obsługiwane marki ftyp zawężają profil demonstracyjny; nie zmieniamy docelowych wymagań klienta. NFW-09/pełne NFW-14/15 nie są spełnione jako system produkcyjny. Brak pomiarów NFW-01..07/18..19.

## 10. Kryteria wyjścia i plan Sprintu 3

Techniczne kryteria S2 spełnione: MFA działa w dev, serwer odrzuca zły profil materiału niezależnie od UI, poprawny plik ma trwały UUID i zapisane cechy, a UI nie omija auth/CSRF/RBAC/walidacji. Baseline jest uruchamialny, ale brak dodatnich detekcji na rysunku i brak benchmarku pozostają jawnym ograniczeniem. Review integracyjne agentów wykonano; ludzkie code review drugiej osoby wymaga potwierdzenia zespołu. Nie rozpoczęto implementacji Sprintu 3.

Plan zgodny z harmonogramem S3: Mikołaj — RQ, lifecycle QUEUED/PROCESSING/IN_REVIEW/FAILED i chroniony wynik roboczy, wykorzystując szyfrowanie S2; Jacob — twarze/tracking IoU/czarne maski, wymienne OCR/ASR, regex PII i audio z jawnymi etykietami placeholderów; Maciej — player, oś czasu, zdarzenia i korekty oraz E2E upload→processing→review. Przed kodem wspólne kontrakty, integracja w połowie tygodnia i wspólne review przed pokazem. Każda osoba ma pokazać nowy działający artefakt. Eksport nadal wymaga osobnej akceptacji redaktora; live dopiero po bezpiecznym przepływie plikowym.
