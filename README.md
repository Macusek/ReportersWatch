# ReportersWatch

Lokalny prototyp akademicki anonimizacji materiałów wideo i RTSP. **Sprint 3/7: pierwszy pionowy przepływ offline — upload → RQ → przetwarzanie → review.** Na własnym fixture powstaje rzeczywisty draft z czarnymi maskami i zmodyfikowanym audio. Kontrolowane detekcje/OCR/ASR są jawnie oznaczone placeholderami. Używaj wyłącznie syntetycznych materiałów; brak produkcyjnego TLS, kompletnej retencji i wykazanej jakości wyklucza wdrożenie produkcyjne. Nie ma akceptacji ani eksportu.

## Uruchomienie demonstracji

Wymagania: Python >=3.12 do konfiguracji, Docker Desktop Linux i Compose v2, wolne porty 8081/8001. Wszystkie multimedia, modele i klucze pozostają lokalnie.

```sh
python scripts/configure_dev.py
docker compose up --build
```

Konfigurator zachowuje istniejące hasło bazy i klucz; generuje brakujący klucz AES-256 i trzy konta dev z losowymi hasłami/TOTP. Prywatne `.env` i `secrets/demo-accounts.json` są ignorowane przez Git. Nie wypisuje sekretów. Nigdy nie usuwaj istniejącego klucza ani nie generuj nowego dla danych zaszyfrowanych starym kluczem. W istniejącym wolumenie PostgreSQL zachowaj dotychczasowe hasło.

Otwórz [UI](http://localhost:8081). Dane konta odczytaj prywatnie z lokalnego `secrets/demo-accounts.json`; dodaj jego `totp_secret` do lokalnego authenticatora (TOTP, SHA-1, 6 cyfr, 30 s). Zaloguj się hasłem i bieżącym kodem. Użyty kod nie zadziała ponownie; do kolejnego logowania zaczekaj na następny kod. Nie dołączaj pliku kont ani sekretów do raportów/zrzutów. Konta: `demo-editor`, `demo-admin`, `demo-original_recovery`.

Do pokazu S3 wybierz **demo_data/offline-demo.mp4**, zaznacz FACE/TEXT/VOICE i opcjonalny profil demo. Zobaczysz UUID i historię NEW→VALIDATING→QUEUED→PROCESSING→IN_REVIEW; potem player chronionego draftu, timeline i zdarzenia twarzy/tekstu/mowy. Dodaj lub przesuń maskę w modelu UI: korekta jest jawnie lokalna, nie zapisuje się i nie zmienia pliku/wersji serwerowej. Każdy materiał wymaga później osobnej akceptacji; S3 nie udostępnia eksportu.

Fixture rozpoznawany jest po SHA256 zawartości względem pakietowego manifestu, nie po nazwie. Nie regeneruj offline-demo.mp4 podczas budowy obrazu: film i manifest muszą być spójne. Inne pliki, w tym przykłady S2 synthetic.mp4/MOV/MP3, mogą kończyć jako SAFE_BLOCKED przy braku OCR/ASR albo budżetu; nigdy nie dostają oryginału jako wyniku. Profil reportera nie jest biometrią. ORIGINAL_RECOVERY dostaje 403 przy imporcie; odzyskiwanie będzie osobnym przepływem.

API: [health](http://localhost:8001/health), [readiness](http://localhost:8001/ready), [Swagger](http://localhost:8001/docs). `/health` faktycznie sprawdza DB, `/ready` odmawia gotowości przy awarii. `/jobs` wymaga MFA i pokazuje własne zadania (ADMIN wszystkie). Bootstrap tylko dev. Zatrzymanie: `docker compose down`, bez usuwania wolumenów.

## Granice bezpieczeństwa prototypu

Backend sprawdza hasło/TOTP, sesję, rolę, właściciela i CSRF. Cookie jest HttpOnly/SameSite Strict, token sesji w DB zahashowany, TOTP zaszyfrowany. UI nie może ominąć walidacji serwera. Oryginały w originals/ i drafty w drafts/ są szyfrowane AES-256-GCM; klucz pochodzi z env, poza wolumenem i Git. Redis przenosi tylko UUID, bez mediów/transkrypcji. Jeden worker RQ przetwarza offline. Preview wymaga auth/właściciela/retencji i IN_REVIEW; pełny tag GCM sprawdzany jest przed pierwszym bajtem plaintext. Pojedynczy Range wspiera player. Nie ma podglądu/odzyskania oryginału ani eksportu.

Multipart/probe używa pamięci i tmpfs w Linux. Bez zweryfikowanego RAM-backed bufora import jest blokowany, bez fallbacku do dysku Windows. Limit demonstracji: **256 MiB na plik i jeden import naraz**; to ograniczenie prototypu, nie pełna obsługa wszystkich 30-minutowych/4K plików. Walidacja sprawdza rzeczywisty format/rozszerzenie, wszystkie strumienie, czas <=30 min, wideo 1280x720–3840x2160 H.264/H.265 oraz AAC; samodzielny MP3. Krótkie dekodowanie nie wykrywa wszystkich późnych uszkodzeń. Termin retencji jest zapisany, ale automatyczne kasowanie nie jest kompletne.

HTTP tylko loopback dev, production nadal blokowane. Swap hosta, rotacja/backup kluczy, enrollment/reset MFA i pełny hardening pozostają do ukończenia. Obraz: wymienny detektor, IoU i czarne maski; audio: oddzielny ASR adapter, regex PII, cisza i prototypowy pitch-shift. Ten ostatni nie gwarantuje odporności na identyfikację. OCR/ASR fixture nie rozpoznają dowolnych materiałów. Reporter pozostaje niepewny, bez automatycznego wyłączenia z masek/głosu. Pipeline v0 ma jawne limity CFR/klatek/raw; wiele poprawnych 30-minutowych/4K plików zablokuje. Nie zmierzono recall/WER, re-identyfikacji, wydajności 4K ani RTSP <=15 s.

## Pakiet mediów i fixture

```sh
docker build -f media_core/Dockerfile -t reporterswatch-media .
docker run --rm reporterswatch-media
docker run --rm reporterswatch-media python -m media_core probe demo_data/synthetic.mov
docker run --rm reporterswatch-media python -m media_core probe demo_data/synthetic.mp3
docker run --rm reporterswatch-media pytest media_core/tests -ra
```

FFmpeg/FFprobe muszą być na PATH lub w RW_FFMPEG/RW_FFPROBE bez kontenerów. [media_core/README.md](media_core/README.md) opisuje walidację, decode i baseline; [demo_data/README.md](demo_data/README.md) podaje źródła/licencje. `reporter_voice_reference.wav` jest sztucznym tonem, nie głosem/biometrią. Podglądy nie są wynikami anonimizacji.

## Praca i testy

```sh
python -m venv .venv
# PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -e "./backend[dev]" -e "./media_core[dev]"
ruff check backend media_core demo_data scripts
ruff format --check backend media_core demo_data scripts
pytest backend/tests media_core/tests scripts/tests -ra
docker compose config --quiet
```

PostgreSQL test wymaga osobnej jednorazowej bazy RW_TEST_DATABASE_URL, nigdy bazy z materiałami. Media wymagają FFmpeg/FFprobe i OpenCV. Niedostępne zależności są jawnie SKIP. Szczegóły API/migracji: [backend/README.md](backend/README.md). Pełny upload do pokazu korzysta z Compose Linux; sam start API bez klucza/DB nie stanowi działającego importu.

```sh
cd frontend
npm ci
npm run api:check
npm run format:check
npm run lint
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

Rzeczywiste E2E po starcie Compose: ustaw RW_E2E_BASE_URL=http://127.0.0.1:8081 i RW_E2E_CREDENTIALS_FILE=../secrets/demo-accounts.json (PowerShell: `$env:RW_E2E_BASE_URL='http://127.0.0.1:8081'`, analogicznie drugi env), wykonaj `npm run test:e2e` w frontend. Testy liczą TOTP lokalnie i nie zapisują sekretów do artefaktów. Typy UI pochodzą z OpenAPI; api:check wykrywa rozbieżności.

CI obejmuje Python/PostgreSQL/Redis/FFmpeg/OpenCV, web i Compose z workerem. Opcjonalny RW_TEST_REDIS_URL wskazuje osobny Redis DB15 do testów, nigdy flush danych aplikacji. Potwierdzony zdalny CI S1: [47554736346 — success](https://github.com/Macusek/ReportersWatch/actions/runs/47554736346). Wyników lokalnych S2/S3 nie utożsamiamy z historycznym runem; bez pushu nie było nowego zdalnego CI.

## Dokumentacja i odpowiedzialność

- Mikołaj Dorosz: RQ/lifecycle, szyfrowane oryginały/drafty i chroniony review/preview.
- Jacob Czajka: obraz/tracking/maski, oddzielne audio/PII/pitch-shift i kontrolowane adaptery fixture.
- Maciej Antosz: player, timeline, lokalny model korekt i E2E upload→processing→review.

[Raport Sprintu 3](reports/sprint-03/report.md), [pokaz S3](reports/sprint-03/demo-script.md), [plan/kontrakty](docs/sprint-03-plan.md), [architektura](docs/architecture.md), [decyzje](docs/PROJECT_DECISIONS.md), [pytania](docs/OPEN_QUESTIONS.md), [WF/NFW](docs/requirements.md) i [zależności](docs/DEPENDENCIES.md). Każdy sprint wymaga wspólnej integracji i review drugiej osoby. Historyczne raporty S1/S2 pozostają w reports/.
