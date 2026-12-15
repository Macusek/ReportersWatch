# Sprint 04/07 — beta v0.1: zintegrowany cykl plikowy

Data: 2026-12-13, Europe/Warsaw. Stan wejściowy Git czysty, HEAD `bd72d36` (opublikowane S2/S3). Odczytano README, decyzje/pytania, poprzednie raporty i testy; przed implementacją zapisano `docs/sprint-04-plan.md`. Wykorzystano mapowanie wcześniej odczytanej DIW i zachowano rozbieżności, bez samowolnej zmiany wymagań. Prace backend/media/frontend wykonywano równolegle przez uzgodniony kontrakt API 0.4.

Nazwiska poniżej oznaczają właścicieli obszarów/prezentacji. Nie twierdzimy, że osoby osobiście wykonały kod agentów ani ludzkie review. Root wykonał integrację i techniczny przegląd bezpieczeństwa; ludzkie code review pozostaje do potwierdzenia przez zespół.

## 1. Cel i zakres

Beta lokalnej aplikacji plikowej: MFA → import/cechy → szyfrowany oryginał → RQ → zsynchronizowany draft → review → trwała korekta/nowa wersja → osobna akceptacja → eksport. Odzyskanie oryginału jest niezależną operacją dla każdej roli, z nowym MFA i uzasadnieniem. Domyślna retencja 24 h, ADMIN 5 s–7 dni, automatyczne usuwanie i niezależna czasowa bramka dostępu.

Detekcje/OCR/ASR/tożsamość w pokazie używają jawnych kontrolowanych fixture. Maskowanie, tracking, redakcja audio, wersjonowanie, szyfrowanie i pobieranie wykonują się rzeczywiście. Brak live RTSP, pełnych modeli oraz deklaracji jakości/latencji. Kod ma marker `VERSION=0.1.0-beta`; końcowe oznaczenie i odbiór opisano w sekcji 10.

## 2. Mikołaj Dorosz — backend/bezpieczeństwo

API 0.4 dodaje `/jobs/{id}/corrections`, `/approve`, `/export`, `/recover` oraz GET/PUT `/settings/retention`. Migracja `4a0400000001` zachowuje dotychczasowe dane i dodaje wersję akceptowaną, zapisany pełny model korekt, oryginalne rozszerzenie i bezpieczne metadane audytu/politykę. PostgreSQL przechowuje metadane, binaria pozostają poza DB.

Korekta sprawdza aktualny stan/wersję, ID zdarzeń, duplikaty, czas i granice obrazu; atomowo zwiększa wersję i cofa akceptację/dostęp do starego draftu. Worker przelicza zaszyfrowany oryginał. Akceptacja wymaga jawnego potwierdzenia dokładnej wersji; eksport przed nią lub po nowej korekcie daje 409. Blokady/CAS i ponowna kontrola stanu zapobiegają publikacji niezatwierdzonej wersji podczas wyścigu. RQ ma osobny UUID wykonania, aby zakończenie starego wykonania nie usuwało nowej korekty; argumentem kolejki jest nadal wyłącznie UUID MediaJob.

Odzyskanie: EDITOR własne, ADMIN i ORIGINAL_RECOVERY wszystkie. Każda rola musi podać nowe nieużyte TOTP oraz przycięte uzasadnienie 10–500 znaków. Wspólny atomowy licznik z logowaniem blokuje powtórzenie; pięć nieudanych prób daje limit. ORIGINAL_RECOVERY widzi metadane i odzyskanie, bez praw importu/review/korekt/akceptacji/eksportu. Audyt zawiera aktora/zadanie/wynik i HMAC-SHA256/długość uzasadnienia zamiast tekstu (Q-21).

Download przechodzi pełne sprawdzenie GCM przed pierwszym bajtem, używa tmpfs i cleanup także po przerwaniu. Każdy chunk ponownie sprawdza sesję/aktywność/MFA, rolę/właściciela, retencję, wersję i akceptację. JSON mutacji ograniczony do 128 KiB, login do 16 KiB, Origin także dla PUT; błędy nie odsyłają wrażliwego wejścia.

Polityka dotyczy nowych importów; korekty nie przedłużają retencji. Lokalny sweeper usuwa wszystkie szyfrogramy wersji wygasłego UUID i powiązane bufory, raportuje błędy, ponawia usuwanie i nie zalewa audytu identycznymi błędami. Worker pod blokadą wiersza sprawdza termin ponownie po szyfrowaniu, nie przywraca IN_REVIEW po EXPIRED. Dostęp blokuje deadline nawet bez skutecznego kasowania.

Artefakt prezentacji: OpenAPI, wersje/statusy, 409 eksportu, byte-exact recovery trzech ról, audyt i szyfrogramy; testy wyścigów, manipulacji GCM i retencji. Dowody: `artifacts/backend-validation.txt`, `python-final-linux.log`, `api-contract.json`, `runtime-source-check.json`.

## 3. Jacob Czajka — obraz/audio

Pipeline 0.4 generuje MP4/H.264/AAC z MP4/MOV oraz MP3 z MP3. Osobne adaptery obrazu i audio, IoU, czarne maski z marginesem, regex PII, cisza i prototypowy pitch-shift. Ręczne korekty działają przed maskowaniem źródła, zastępują zdarzenie albo dodają maskę; plik v2 różni się od v1 i powstaje z oryginału. Usunięcie maski baseline wymaga jawnego zastąpienia, bez cichego wyłączania detekcji.

Dodano własne CC0 `beta-demo.mp4/.mov/.mp3` z manifestami SHA256, dwiema geometrycznymi twarzami i tonami. Wyjątek reportera działa wyłącznie po wyborze profilu i dopasowaniu kanonicznych bajtów fixture/manual adnotacji. Dowolny napis REPORTER/nazwa pliku/niepewny ASR nie dowodzą tożsamości. OTHER i UNCERTAIN podlegają pitch; PII również reportera jest wyciszane. Ręczna segmentacja ma etykietę placeholder, rzeczywisty adapter transformacji nie udaje modelu rozpoznawania.

Rzeczywiste pomiary wyłącznie tego syntetycznego przykładu: REPORTER 440→440 Hz, OTHER około 550→652 Hz, UNCERTAIN 660→784 Hz; RMS wewnątrz obu przedziałów PII = 0. Obraz w dawnym miejscu maski: średnia źródło/v1/v2 168,53→0→166,49 po celowym przesunięciu maski; nowe obszary pozostają czarne. To dowód przeliczenia z oryginału i potrzeby ponownej akceptacji, nie skuteczności decyzji redaktora. Zgodne długości/dekodowane próbki/kodeki zapisano w JSON.

Artefakty: `beta-signal-pixel-codec-checks.json`, `beta-input-frame.png`, `beta-v1-frame.png`, `beta-v2-correction-frame.png`, syntetyczne drafty MP4/MP3, `measure-beta.py`, `media-model-limitations.md`. Kanoniczny plik S3 i jego hash nie zostały zmienione. Brak realnego plate detectora; ręczna maska PLATE nie udaje automatycznej detekcji.

## 4. Maciej Antosz — frontend/testy/DevOps

GUI zapisuje pełny model korekt, pozwala zastąpić zdarzenie/dodać/przesunąć maskę, odpytuje nową wersję i odtwarza chroniony draft. Checkbox świadomej akceptacji i pobieranie POST z CSRF są związane z dokładną bieżącą wersją; lokalnie niezapisane zmiany nie udają gotowego wyniku. Nowa korekta unieważnia poprzednią akceptację. Błędy/stare wersje są widoczne, bez fallbacku do oryginału.

Odzyskanie ma osobny formularz TOTP/uzasadnienia i chronione pobranie dla każdej roli. Rola odzyskiwania ma metadane bez kontrolek edycji. ADMIN ma formularz retencji. Statystyki to faktyczne zdarzenia i czas procesu, bez liczby osób/recall. Zachowano etykiety, fokus, klawiaturę, player/timeline i responsywność; pełny audyt WCAG nie został wykonany.

Compose nadal obejmuje tylko web/api/worker/db/redis. Opcjonalne porty i katalog prywatnych kont umożliwiły odrębny projekt `reporterswatch-beta-fresh-s04`, porty 8082/8002 i nowe wolumeny. Zastane dane projektu na 8081/8001 zachowano. `scripts/package_beta.py` pakuje źródła widoczne dla Git, odmawia prywatnych ścieżek/kluczy i wyklucza lokalne środowisko. CI zachowuje wszystkie testy, artefakty obejmują S4.

Testy komponentów: 33 PASS. Mockowane E2E: 5 PASS. Końcowy wspólny przebieg Playwright: **9 PASS w 4,2 min**, w tym cztery rzeczywiste scenariusze na świeżym Compose. Potwierdzono poprawne/niepoprawne importy MP4/MOV/MP3, zakaz importu roli odzyskiwania, chroniony player/206, korektę v2, checkbox/eksport, cofnięcie akceptacji po v3, byte-exact odzyskanie wszystkich trzech ról oraz politykę ADMIN 5 s i przywrócenie 24 h bez zmiany terminów starych zadań.

## 5. Integracja, zmienione pliki i pokaz

Rzeczywista lista diffu względem czystego `bd72d36`, wraz z nowymi plikami: `artifacts/changed-files.txt`. Główne moduły:

| Obszar | Zmiany |
|---|---|
| API | models/schemas/main/auth, editorial/workflow/retention, preview/importer/queueing/worker, migracja, test_beta i regresje |
| Media | modele MaskCorrection/ProcessingRequest, corrections/audio/fixtures/pipeline, test_beta_pipeline/test_corrections i zachowane regresje |
| Fixture | generate_beta, beta-demo MP4/MOV/MP3 i manifesty, źródła/licencje |
| UI | ReviewPanel, RecoveryControl, RetentionSettings, OperationalStatistics, Dashboard/App/ImportForm, api/generowane typy, style, testy komponentów/E2E i konfiguracja Playwright |
| Integracja | Compose, Docker ignore, CI artefakty, marker VERSION, pakowanie i jego testy, README/docs/mapowanie oraz raporty/artefakty |

Techniczny przegląd root sprawdził GCM-before-plaintext, uprawnienia trzech ról, CAS/wyścigi, deadline i cleanup, inicjalizację polityki, limity JSON, bezpieczne błędy oraz etykiety fixture. Test hashy wykrył nieaktualną kopię pipeline w pierwszym obrazie; po przebudowie wszystkie 31 źródeł API/media w każdym z dwóch kontenerów API/worker zgadzają się z checkoutem (62 porównania).

Pokaz 10–15 min: start/health/MFA (Mikołaj) → upload/przetwarzanie i maski/audio (Jacob) → GUI korekta/v2/checkbox/eksport oraz próba przed approve (Maciej) → odzyskanie na trzech rolach i retencja (wspólnie). Dokładny scenariusz i bezpieczny fallback: `demo-script.md`.

## 6. Polecenia i faktyczne wyniki

Środowisko: Windows x64, Python 3.12.14; Docker Desktop Linux, Python 3.12.16, rzeczywiste PostgreSQL 17/Redis 7.2/FFmpeg/OpenCV. Brak benchmarku sprzętu CPU/GPU. Dokładne komendy/logi ownerów i integracji są w artifacts/. Testowa baza `rw_sprint04_root` była odrębna od bazy aplikacji, Redis DB15 odrębny od kolejki DB0.

| Komenda / kontrola | Rzeczywisty wynik |
|---|---|
| `ruff check backend media_core demo_data scripts` | PASS, python-lint.txt |
| `ruff format --check backend media_core demo_data scripts` | PASS, 60 plików; początkowy brak formatowania testu pakowania poprawiony, zachowany python-format-initial.txt |
| `pytest backend/tests media_core/tests scripts/tests -ra` w Linux z osobnymi PG/Redis | PASS **176**, **0 SKIP**, 96,58 s, 3 ostrzeżenia; 76 backend +92 media +8 scripts, python-final-linux.log |
| Pierwszy pełny Linux przed trzema dodatkowymi testami bezpieczeństwa | PASS 173, 100,68 s, python-full-linux.log |
| `pytest media_core/tests` Windows / Linux | PASS 92 /92; media-validation.txt i media-pytest*.txt |
| `npm run api:check`, format:check, lint, test, build | PASS; testy komponentów 33, frontend-validation.txt |
| `npm run test:e2e -- e2e/smoke.spec.ts e2e/beta.spec.ts` | PASS 5, 28,1 s; wszystkie asercje zachowane |
| `RW_E2E_BASE_URL=http://127.0.0.1:8082 RW_E2E_CREDENTIALS_FILE=<prywatny plik> npm run test:e2e`, świeży Compose | PASS **9**, 4,2 min: 5 mock +4 realne integracyjne; frontend-validation.txt, bez skip |
| `docker compose --env-file tmp/beta-fresh-sprint04/.env -p reporterswatch-beta-fresh-s04 config --quiet` | PASS |
| Ten sam Compose `up --build -d --wait --wait-timeout 240` | PASS, nowe wolumeny; compose-fresh-build.log i kolejne końcowe rebuildy |
| `/health`, `/api/ready`, `/contract` | PASS, rzeczywiste DB ok /API0.4; JSON artefakty |
| `python reports/sprint-04/artifacts/verify-runtime-source.py` | PASS, 62 porównania w API/worker bez różnic po rebuildzie; runtime-source-check.json |
| `gitleaks git --log-opts=--all --redact --ignore-gitleaks-allow` | PASS, brak wykrytych sekretów, 3 zastane commity |
| `python tmp/sprint04_retention_demo.py` i sprawdzenie magazynu API/worker | PASS, nowe MP3 wygasa po 5 s; preview410, metadane200/EXPIRED, brak oryginału/draftów/buforów, audyt SUCCESS; retencja wróciła do86400 s |
| `python scripts/package_beta.py`, kontrola ZIP i `gitleaks dir tmp/beta-package-scan/ReportersWatch --redact --ignore-gitleaks-allow` | PASS, brak wykrytych sekretów, kanoniczny fixture bajtowo zgodny; package-check.json, gitleaks-current.json |
| Exact-match znanych sekretów z obu lokalnych konfiguracji | PASS, 16 wartości porównywanych wyłącznie w pamięci, 0 trafień; privacy-check.json |

Początkowe dwa uruchomienia mock E2E miały timeout `page.goto`/`ERR_ABORTED` podczas oczekiwania na load, w różnych starszych scenariuszach, przed logowaniem. Przejście na build+preview i DOMContentLoaded z asercjami gotowego UI dało 5 PASS; nie usunięto testów, nie dodano skip ani nie osłabiono sprawdzeń aplikacji. Logi wcześniejszych nieudanych prób zachowano. Lokalny backend miał SKIP integracji PG/Redis, ale pełny końcowy Linux wykonał je bez SKIP. Ostrzeżenia: OpenTelemetry _logs, Starlette/httpx, SQLite datetime adapter; nie wyciszano ich w celu ukrycia błędów.

Pierwsze dodatkowe sprawdzenie retencji zakończyło się FAIL pomocniczego skryptu: oczekiwał 410 od metadanych `/jobs/{id}`, które celowo pozostają dostępne jako EXPIRED. Odczyt rzeczywistej DB potwierdził wygasły stan i brak klucza oryginału. Poprawione sprawdzenie wymaga 410 od `/preview`, metadanych200/EXPIRED i fizycznego usunięcia. Przeszło bez zmian kodu aplikacji; nie obchodzono bramki czasu ani schedulera. Dowody: retention-real-flow.json i storage-retention-check.json. Jednorazową bazę testową usunięto, bazę aplikacji zachowano.

## 7. Artefakty demonstracyjne i prywatność

`artifacts/compose-fresh-status.json` zawiera wyłącznie usługę/stan/health/porty, bez env/mountów/ścieżek sekretów. Pomiary obrazu/audio odnoszą się wyłącznie do własnego CC0 fixture. Screenshoty komponentów/mocków są jawnie tak nazwane; obrazy dekodowane z pipeline są rzeczywistymi obrazami syntetycznego materiału. `frontend-beta-v2-exported.png` pokazuje zapisane maski i akceptację/aktywny eksport przy ponownie ładującym się playerze, nie stanowi dowodu dekodowanej klatki. Odtwarzanie potwierdzają osobne asercje player-ready/206 i artefakty mediów. Testy prawdziwych kont wyłączają trace/video/autoscreenshot wrażliwych formularzy i zapisują wyłącznie zamierzone obrazy po zalogowaniu.

Prywatne hasła/TOTP/klucz/baza są czytane tylko w pamięci, bez umieszczania w logach. Exact-match porównuje także sekrety oddzielnego świeżego projektu. Gitleaks i porównanie znanych wartości nie są dowodem braku każdego możliwego sekretu; produkcyjny przegląd pozostaje wymagany. Końcowy ZIP: `dist/reporterswatch-v0.1.0-beta.zip`, ignorowany przez Git, z markerem wersji/Compose/README/fixture, bez gotowych poświadczeń i metadanych Git. Sprawdzenie zawartości: package-check.json; po rozpakowaniu nowe sekrety generuje konfigurator.

## 8. Ograniczenia i ryzyka

Jawne placeholdery detekcji/OCR/ASR/manual reportera, brak produkcyjnej biometrii i plate detectora. Pitch-shift nie gwarantuje odporności na re-identyfikację. Nie zmierzono recall/WER/4K/live15s ani jakości diarizacji/mowy. Limity pipeline: CFR, <=60 FPS, 240 klatek, 128 MiB na surowe wideo/64 MiB etap audio, 5000 zdarzeń, 100 korekt, timeout FFmpeg60s. Import do256MiB; wiele prawidłowych 30-minutowych/4K materiałów zostanie zablokowanych.

Jedno API i worker, bez HA/distributed transaction gwarantujących dowolne skalowanie. RQ/AOF nie zastępuje rekonsyliacji po katastrofie. Lokalny scheduler nie zapewnia fizycznego nadpisania SSD ani kompletnego sprzątania obiektów bez DB. Brak produkcyjnego TLS, rotacji/backupów kluczy, resetu/enrollmentu MFA, zabezpieczenia swapu i niezmienialnego audytu. Preview uprawnionego użytkownika nie gwarantuje DLP. Reason przechowywany jedynie jako HMAC (Q-21). Rozbieżności DIW i otwarte kwestie nie zostały usunięte.

## 9. WF/NFW i następny sprint

Aktualne mapowanie w `docs/requirements.md`: WF-23..28 obejmuje rzeczywiste review/korekty/akceptację/eksport/statystyki; WF-30..35 szyfrowanie/odzyskanie/retencję/audyt w granicach lokalnej bety. WF-09..18 pozostaje baseline/fixture, nie pełnym odbiorem jakości. WF-19..21/29/36 i progi NFW nie są zadeklarowane jako spełnione. NFW-09 TLS oraz produkcyjne klucze/audyt/awarie i pełny WCAG pozostają nieukończone.

Plan S5 po zamknięciu bety: Mikołaj — rekonsyliacja kolejki/osieroconych stanów, dalszy hardening i kontrakt live; Jacob — dobór lokalnych modeli i niezależny oznaczony zbiór, adapter bezpiecznych segmentów; Maciej — integracja testowego RTSP/MediaMTX zgodnie z kontraktem, E2E awarii, dostępność/monitoring. Wspólna integracja i code review, bez deklaracji live15s przed pomiarem na opisanym sprzęcie. S5 nie rozpoczęto.

## 10. Bramka beta

Kryteria techniczne **PASS w zakresie jawnej bety syntetycznej**: świeże wolumeny startują przez Compose; MFA/import→RQ→review→korekta→v2→approve→export działa bez ręcznego DB; przed approve i po kolejnej korekcie eksport jest blokowany; trzy role odzyskują identyczny oryginał po nowym MFA/reason; retencja i fizyczne usunięcie potwierdzone; ograniczenia są jawne. Oznaczenie źródeł: `VERSION=0.1.0-beta`, lokalny commit wydania i tag `v0.1.0-beta` po kontrolach końcowych. Repozytorium pozostaje lokalnie gotowe do prezentacji/późniejszego pushu.

Nie przedstawiamy historycznego CI S2/S3 jako CI tego kodu. W tym sprincie nie wykonano pushu ani zdalnego GitHub Actions; lokalne wyniki są osobnym dowodem. Brak produkcyjnego odbioru i ludzkiego review nie jest zamaskowany zielonymi testami fixture. S5 nie rozpoczęto.
