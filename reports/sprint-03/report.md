# Sprint 03/07 — pierwszy pionowy przepływ offline

Data: 2026-12-10, Europe/Warsaw. HEAD nadal `7ef07ae`; niezacommitowane S2 oraz częściowy kod S3 zastany przy wznowieniu zachowano. Najpierw odczytano Git/README/decyzje/pytania/raporty/testy i istniejący plan `docs/sprint-03-plan.md`. Snapshot S2 w ignorowanym tmp/sprint03-baseline pozwala oddzielić zakres S3 od starszych zmian. Nie utworzono commitów, PR-ów ani pushu. Nie przedstawiamy historycznego CI S1 jako CI bieżącego kodu.

## 1. Cel i zakres

Działający przepływ własnego syntetycznego fixture: MFA → upload/walidacja → szyfrowany oryginał → Redis/RQ → worker obrazu/audio → szyfrowany draft → IN_REVIEW → chroniony player/timeline/lokalny model maski. Nie ma akceptacji ani eksportu. Kolejka i worker są rzeczywiste; fixture face/OCR/ASR są jawnie kontrolowanymi placeholderami. Obraz i audio są naprawdę przekształcane, nie podmieniane opisem ani surowym oryginałem.

Prace przez kontrakty były równoległe. Nazwiska oznaczają właścicieli obszarów i artefakty do ich prezentacji; nie twierdzimy, że osoby osobiście wykonały kod lub ludzkie review agentów. Root integrował Compose/CI, dokumentację, testy i kontrolę bezpieczeństwa.

## 2. Mikołaj Dorosz — backend/bezpieczeństwo

- RQ z JSONSerializer i ograniczonym typem zadania. Redis dostaje tylko kanoniczny UUID, bez multimediów, transkrypcji, ścieżek czy sekretów. Odrzucane są inne funkcje, dodatkowe argumenty, instancje i arbitralne callbacki/webhooki. Jeden worker offline na istniejącym Redis; kolejka ma wolumen AOF.
- Trwały lifecycle i historia NEW→VALIDATING→QUEUED→PROCESSING→IN_REVIEW/FAILED/SAFE_BLOCKED. Czasy są rzeczywistymi momentami etapów, bez fikcyjnego postępu. Enqueue następuje po commicie metadanych; awaria jest widoczna i nie udostępnia draftu. Worker atomowo zajmuje QUEUED, nie przetwarza drugi raz gotowego zadania.
- AES-256-GCM zachowane z S2, osobne originals/ i drafts/. Zgodność starych szyfrogramów S2 zachowana. Raw/pośrednie klatki/audio tylko w zweryfikowanym tmpfs. Oryginał jest uwierzytelniany przed przetwarzaniem, draft przed pierwszym bajtem podglądu; złe tagi/AAD nie dają plaintext.
- GET /jobs/{id}, /review, /preview: MFA, właściciel/ADMIN, status i retencja; pojedynczy Range 206, private/no-store, inline. Cudzy zasób 404, brak draftu 409, wygasły 410, bez sesji 401. Termin sesji/retencji ogranicza również stream. Pliki preview sprzątane po końcu lub rozłączeniu.
- Migracja S2→S3, audyt metadanych, bezpieczne błędy i callbacki awarii/timeoutu. Błąd cleanup cofa gotowy draft do FAILED. OpenAPI 0.3 jest źródłem typów UI. Procesy API/worker działają jako UID/GID1000 po migracjach/bootstrapie.

Artefakt do pokazania: rzeczywisty status/historia, szyfrogram originals/drafts bez klucza w magazynie, kontrolowany preview 206 i 401 po logout. Testy integralności/dostępu/sprzątania są częścią pełnego zestawu Linux.

## 3. Jacob Czajka — obraz/audio

OfflineMediaProcessor używa rozdzielonych modułów: obraz → detektor → IoU → czarne maski z marginesem 16 px; audio → ASR adapter → regex PII → cisza z marginesem → prototypowy pitch-shift. Zachowuje flagi użytkownika, usuwa metadane/chapters z muxu i weryfikuje czas/wymiary wyniku. Niepewność Haar/utrata tracku daje konserwatywny pełny czarny kadr; brak wymaganego OCR/ASR lub budżetu blokuje wynik.

Własny `demo_data/offline-demo.mp4` to 3 s, 1280x720, 6 fps, geometryczna twarz/tekst i tony, bez osób/nagrań zewnętrznych. Manifest i film są powiązane SHA256; sama nazwa ani wybór UI nie uruchamia placeholderów. Kanonicznego filmu nie regeneruje się w Dockerze. Fixture detekcji/OCR/ASR jest jawnie ręczny/syntetyczny, confidence=null. Dla zwykłych materiałów działa baseline Haar; brak realnego OCR/ASR nie jest udawany pustą listą. Reporter pozostaje UNCERTAIN, bez biometrii i automatycznego wyłączenia.

Na fixture powstał MP4/H.264/AAC z 38 zdarzeniami: FACE/TEXT oraz AUDIO_PII/VOICE. Rzeczywiste pomiary wyłącznie syntetycznych pikseli/tonów: średnia regionów masek 0, RMS wewnątrz interwału PII 7205,18→0, szczyt tonu 440→524 Hz; oba dekodowane audio miały 48128 próbek. To dowód transformacji fixture, nie recall, WER, jakość mowy ani odporność na re-identyfikację. Dane i skrypt pomiaru są w artifacts/synthetic-transform-checks.json i measure-synthetic-draft.py.

Do pokazania: kanoniczny input/draft MP4, czarne maski podążające za fixture, zdarzenie OCR, przedział ciszy i zmiana tonu. Gałąź MP3 istnieje, lecz nie deklarujemy pełnego MP3 end-to-end z rzeczywistym ASR; nieznany MP3 z VOICE pozostaje blokowany bez adaptera.

## 4. Maciej Antosz — frontend/testy/DevOps

Polling co 2 s przez aktywne stany, historia/status/błąd workera, player video/audio korzystający z sesji i dokładnego względnego URL preview. Brak tokenów w URL/localStorage i brak fallbacku do oryginału. Oś czasu pokazuje kategorie, czasy, bbox, track i adapter; nie wyświetla transkrypcji/OCR. Placeholder jest jawny, niekalibrowana pewność nie udaje procentu.

Model korekty: dodanie/usunięcie maski, x/y/wymiary/czasy, strzałki (Shift=10 px), ograniczenia do kadru/czasu. Czarna nakładka zmienia lokalny podgląd, **nie zapisuje ani nie przelicza pliku** i nie zmienia wersji/zdarzeń serwera. UI stale to opisuje. Nie dodano fikcyjnego PATCH/akceptacji/eksportu.

Zachowano MFA/import/negatywne testy S2. Dodano testy statusów, review, audio, expiry, błędów i lokalnego modelu. Rzeczywisty E2E sprawdza kanoniczny upload→RQ→IN_REVIEW, 206/private no-store, dekodowany kadr, zdarzenia, zmianę lokalnej maski przy niezmienionym raporcie oraz 401 po logout. Przegląd desktop/mobile obejrzano; prywatne formularze nie są zrzutami raportu.

## 5. Integracja, zmienione pliki i pokaz

Kontrakty opisano przed integracją w docs/sprint-03-plan.md: ProcessingRequest/Result/ReviewReport, historia statusów, /review i /preview. Wspólny review techniczny sprawdził granice adapterów, UUID-only JSON RQ, GCM-before-plaintext, tmpfs, auth/retencję, brak publikacji i etykiety UI. Nie zastępuje to ludzkiego review drugiej osoby.

`artifacts/changed-files.txt` zawiera zarówno rzeczywisty Git diff/status względem HEAD, jak i porównanie do snapshotu S2. Dzięki temu stare niezacommitowane pliki S2 nie są przypisywane jako nowe S3. Główne zmiany S3:

| Obszar | Pliki/moduły |
|---|---|
| Backend | lifecycle.py, queueing.py, worker.py, storage.py, preview.py, decrypt_verified, import/status/schema/models, migracja 3a0300000001, entrypoint/Dockerfile, test_offline.py i regresje S2 |
| Media | pipeline.py, tracking.py, audio.py, fixtures.py, rozszerzenie modeli/CLI, test_pipeline.py i test_tracking_audio.py |
| Fixture | generate_offline.py, offline-demo.mp4/json z SHA, źródła/licencje |
| Frontend | ReviewPanel/testy, polling Dashboard, API/generowane typy, style i E2E |
| Integracja | Compose worker/AOF/tmpfs, CI Redis DB15 i realny review E2E, README/docs/WF-NFW oraz raport/artefakty |

Kolejność pokazu: wspólny start Compose → Mikołaj (MFA, encrypted storage/status/RQ) → Jacob (input/draft, maski i audio) → Maciej (player, timeline, lokalna maska i brak zapisu/eksportu). Szczegóły: demo-script.md.

## 6. Polecenia i faktyczne wyniki

Środowisko: Windows x64, lokalny Python 3.12.14; integracja Docker Desktop Linux, Python 3.12.16, rzeczywiste PostgreSQL/Redis/FFmpeg/OpenCV. Brak benchmarku sprzętu CPU/GPU. Dokładne polecenia i nieudane próby w artifacts/*-validation.txt.

| Sprawdzenie / komenda | Wynik |
|---|---|
| `docker compose up --build -d --wait --wait-timeout 240` | PASS, web/api/db/redis/worker gotowe |
| `docker compose config --quiet` i moduł healthcheck workera | PASS |
| `ruff check backend media_core demo_data scripts` | PASS |
| `ruff format --check backend media_core demo_data scripts` | PASS, 49 plików |
| `pytest backend/tests media_core/tests scripts/tests -ra` w Linux z osobnymi PG/Redis | **136 PASS, zero SKIP, 3 ostrzeżenia deprecacji**, 32,63 s |
| Lokalny backend | PASS52/SKIP2 (PG/Redis brak), potem rozszerzone offline PASS23/SKIP1; końcowa integracja wyżej wykonała wszystkie 57 testów backendu |
| Lokalny i świeży Docker media_core | **76 PASS** na każdej platformie, zero SKIP; prawdziwe piksele/audio/flags/cleanup/budżety |
| frontend: api:check/format:check/lint/build | PASS |
| frontend: `npm test` | **23 PASS** |
| frontend z RW_E2E_BASE_URL=8081 i prywatnym plikiem kont: `npm run test:e2e` | **7 PASS, zero SKIP**, 1,6 min; 4 kontrolowane przypadki i 3 rzeczywiste integracje |
| Rzeczywisty helper API na finalnym Compose | POST201 QUEUED→IN_REVIEW, 38 zdarzeń, Range206/1024 bajty, private no-store, preview401 po logout |
| `git diff --check` | PASS |
| Kontrola sekretów i stagingu | PASS: zero wykryć; po testach API/worker 0 raw, 26 obiektów z nagłówkiem szyfrogramu, kolejka0. security-check.txt i storage-api.json/storage-worker.json |
| Zdalny GitHub Actions dla S3 | SKIP — bez commit/push; zaktualizowany workflow nie jest wynikiem zdalnego runu |
| Recall/WER/re-identyfikacja/30min4K/live15s/full WCAG | NIE ZMIERZONO / SKIP |

Testy Linux używały nowej bazy rw_sprint03_<losowy id>, usuniętej po testach, oraz Redis DB15 zamiast aplikacyjnego DB0. Test Redis usuwa tylko własny UUID/entry, bez FLUSHDB. Repo montowano read-only; helper ustawił DSN w pamięci, bez wypisania hasła. Procedura: verification.md. Ostrzeżenia dotyczą zależności OpenTelemetry/TestClient i adaptera datetime SQLite; nie zostały wyciszone.

### Nieudane próby i poprawki

- Nieobsługiwany argument RQ3 log_result_lifespan wykryto w źródle pakietu i usunięto przed poprawnym uruchomieniem workera. Sprawdzono API faktycznie zainstalowanych wersji, nie zgadywano zgodności.
- Testy mediów początkowo uruchomiono na starym obrazie S1/S2, który nie miał nowych modułów. Przebudowano świeży obraz; Linux76 PASS. Początkowe problemy lint/format skorygowano i zachowano w logach.
- Mock review ujawnił seek przed loadedmetadata i niepełny mock Range. Dodano bramkę metadata i prawdziwe odpowiedzi 206 w mocku, bez sztucznego playera. Dalsza kolizja poprzedniego Vite teardown/goto została usunięta przez sekwencyjne uruchomienie. Ostatnie mocked4 oraz cały zestaw7 PASS.
- Pierwszy helper API używał case-sensitive odczytu nazw nagłówków i nie zapisał Range/cache. Poprawiono wyłącznie helper; finalny rzeczywisty odczyt ma `bytes 0-1023/73678` i private/no-store. Status206/podgląd działały już wcześniej.
- Nie deklarujemy zakończenia etapów na podstawie samych makiet: końcowy test użył realnego Redis, workera, szyfrogramu i natywnego dekodera przeglądarki.

## 7. Artefakty demonstracyjne

Ścieżki względem reports/sprint-03/:

- `artifacts/review-compose.png`, `dashboard-compose.png`: rzeczywisty przegląd końcowego Compose po MFA. Widoczne maski i jawna lokalna korekta; bez wypełnionych sekretów. Przejrzano wizualnie.
- `artifacts/review-mocked.png`, `review-mobile-mocked.png`, `dashboard-mocked.png`, `dashboard-mobile-mocked.png`, `login.png`: rzeczywiste zrzuty kontrolowanych scenariuszy UI, jawnie nazwane; login pusty.
- `artifacts/draft-from-api.mp4`, `api-offline-flow.json`: realny draft i historia pobrane przez autoryzowany endpoint na własnym SHA-zweryfikowanym fixture. Nie są to dane zewnętrzne ani anonimowy wynik produkcyjny.
- `artifacts/offline-result.json`, `offline-cli.json`, `draft-*.mp4`, `offline-input-frame.png`, `offline-draft-frame.png`, `synthetic-transform-checks.json`: rzeczywisty wynik/pomiary syntetyczne Jacoba.
- `artifacts/python-final-linux.log`, `backend-validation.txt`, `media-validation.txt`, `media-pytest*.txt`, `frontend-validation.txt`, `frontend-scope.md`, `frontend-privacy.txt`, `python-lint-final.txt`, `python-format-final.txt`: wyniki i ograniczenia dowodu.
- `artifacts/compose-build.log`, `compose-status.txt`, `api-process.txt`, `worker-process.txt`, `api-readiness.json`: rzeczywisty start, DB/worker i nieuprzywilejowane procesy.
- `artifacts/storage-api.json`, `storage-worker.json`, `security-check.txt`, `gitleaks-current.json`: faktyczny stan buforów/magazynu i kontrola sekretów.

Nie dołączono kluczy, haseł, pliku kont, TOTP ani prawdziwych materiałów reporterskich. Pliki diagnostyczne plaintext dotyczą wyłącznie własnego kanonicznego fixture; runtime upload/worker/preview używa zweryfikowanego tmpfs i szyfrowanego trwałego magazynu.

## 8. Ryzyka i wymagania WF/NFW

Aktualna mapa: docs/requirements.md; zachowano pytania Q-01..20. WF-09 częściowo: Haar/manual fixture + IoU/maski, bez wykazanej jakości. WF-11/12: OCR/ASR na fixture to jawne placeholdery. WF-13/14: rzeczywista cisza i pitch-shift, ale brak dowodu skutecznej anonimizacji głosu. WF-18/23: działający draft i review na jednym MP4. WF-24 tylko model lokalny; WF-25/26/27 nie są ukończone. WF-22/NFW-17: błędy blokują wynik, brak raw passthrough. WF-30/NFW-10/11: oryginały/drafty zaszyfrowane, chroniony podgląd. WF-34/35: historia/status/audyt bez treści.

Pozostają: zapis/przeliczenie korekt i nowa wersja, akceptacja/eksport, kontrolowane odzyskanie oryginału, pełna retencja/kasowanie, rekonsyliacja po awarii hosta, rotacja/backup kluczy, TLS i audyt niezmienialności. Swap hosta wymaga zabezpieczenia. Brak RTSP, pełnego OCR/ASR/diarizacji i referencyjnego zbioru jakości. CFR, max240 klatek,128MiB na pojedynczy rawvideo i64MiB audio oraz budżet eventów ograniczają proces; to nie realizacja dowolnych30min/4K. Brak NFW-01..07/18..19 jako potwierdzonych pomiarów. NFW-09/pełne14/15 nie są spełnione produkcyjnie.

Podgląd jest dla uprawnionego redaktora; przeglądarka technicznie odbiera bajty i nie jest DLP. IN_REVIEW nigdy nie oznacza zatwierdzenia/publikacji. Reporter nie jest rozpoznawany biometrycznie; niepewny głos nie staje się REPORTER. Pitch-shift nie gwarantuje odporności na re-identyfikację.

## 9. Kryteria wyjścia i kolejny sprint

Techniczne kryteria S3 spełnione: rzeczywisty offline flow fixture, oryginał bez trwałego plaintext, rozdzielone moduły obrazu/audio, awarie bez eksportowalnego wyniku, UI pokazuje draft do review. Nie rozpoczęto S4. Ludzkie code review pozostaje do potwierdzenia przez zespół.

Plan S4 zgodny z harmonogramem beta: Mikołaj — zapis korekt/audyt, akceptacja osobno każdego pliku, eksport dopiero APPROVED, odzyskanie oryginału dla każdej roli po ponownym TOTP i uzasadnieniu; Jacob — przeliczenie zsynchronizowanej wersji MP4/MP3 i jawne reguły reporter/OTHER/UNCERTAIN, raport ograniczeń; Maciej — workflow korekta→nowa wersja→akceptacja→pobranie i negatywny eksport przed zgodą, smoke beta. Przed implementacją kontrakty, integracja w połowie tygodnia i review drugiej osoby przed pokazem. Każda osoba pokazuje nowy działający artefakt; live dopiero w późniejszym sprincie.
