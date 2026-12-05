# Pokaz sprintu 01 — trzy osoby, około 10 minut

Przygotowanie: Docker Desktop Linux, repo, wolne porty 8081/8001. Od przygotowania publikacji GitHub 2026-12-05 należy jednorazowo uruchomić `python scripts/configure_dev.py` (dla istniejącej bazy zachować dotychczasowe hasło w `.env`). Dane tylko syntetyczne. Nie uruchamiać starego środowiska reporterswatch jako demonstracji tego sprintu; aktualny projekt Compose to reporterswatch-sprint01.

## 1. Wspólny start / Maciej (2 min)

```sh
docker compose up --build
```

Drugie okno: `docker compose ps`. Otworzyć http://localhost:8081. Pokazać jawny ekran wejścia demo, brak pól hasła/TOTP, komunikat „brak ML”. Wybrać „Otwórz dashboard demo”. Oczekiwane: pusta lista, API: ok / DB: ok, brak uploadu i eksportu. Pokazać fokus klawiatury i mobilny zrzut.

## 2. Mikołaj — endpointy, schemat i modele (3 min)

Otworzyć http://localhost:8001/health i /ready. Oczekiwane JSON: status=ok, api=ok, db=ok; DB sprawdzane rzeczywistym SELECT 1. /jobs: items=[], total=0. Swagger http://localhost:8001/docs, /contract: trzy role i dziesięć statusów. Otworzyć contracts/openapi.json i migrację backend/migrations/versions/. Wyjaśnić: readiness odmawia gotowości przy awarii DB; nie ma realnego logowania ani tras dostępu do oryginałów. Wynik testów backendu Docker: 16 PASS w artifacts/backend-docker-tests.log.

Opcjonalnie nieaktywne tożsamości dev w nowym środowisku:

```sh
docker compose exec -e RW_ENABLE_DEV_ACCOUNTS=true api python -m reporterswatch_api.dev_accounts
```

Oczekiwane pierwszy raz 3, potem 0; nie są to konta umożliwiające logowanie.

## 3. Jacob — media probe i spike dekodowania (3 min)

```sh
docker build -f media_core/Dockerfile -t reporterswatch-media .
docker run --rm reporterswatch-media
docker run --rm reporterswatch-media python -m media_core probe demo_data/synthetic.mov
docker run --rm reporterswatch-media python -m media_core probe demo_data/synthetic.mp3
```

Oczekiwane: MP4/MOV h264+aac, 2000ms,1280x720; MP3 mp3,1000ms (różnice długości paddingu zależne od builda należy raportować). Pokazać artifacts/synthetic-frame.png, synthetic-mov-frame.png oraz synthetic-audio.wav. To techniczne podglądy własnego wzorca, nie wynik anonimizacji. Otworzyć demo_data/README.md: reporter_voice_reference.wav to sztuczny ton, nie biometria. MediaProcessor jest wymienny, DemoMediaProcessor blokuje wynik SAFE_BLOCKED.

```sh
docker run --rm reporterswatch-media pytest media_core/tests -ra
```

W wykonanej sesji: 19 PASS na Linux. Żadnych deklaracji recall, WER ani live15s.

## 4. Maciej — testy, CI i integracja (2 min)

W frontend, po `npm ci` i `npx playwright install chromium`:

```powershell
$env:RW_E2E_BASE_URL='http://127.0.0.1:8081'
npm.cmd run test:e2e
```

Oczekiwane trzy PASS: realny web/API/DB, wejście demo i obsługa błędu/retry z kontrolowanym API. Otworzyć artifacts/dashboard-compose.png oraz .github/workflows/ci.yml. Rozróżnić wykonane lokalne testy od niewykonanego jeszcze runu GitHub Actions. Omówić Q-01..04 i plan S2.

## Fallback bez udawania działania

- Brak Docker/sieci: pokazać zapisane rzeczywiste logi compose-build.log, api-live.json, backend-docker-tests.log i dashboard-compose.png. Powiedzieć, że to artefakty wykonanej sesji, nie aktualnie działające usługi.
- Dostępny Node, brak Docker: `cd frontend`, `npm ci`, `npm run dev`. Dashboard pokaże błąd API i retry; to celowy bezpieczny stan, nie działający backend.
- Dostępny Python bez DB: backend według README, /health=degraded i /ready=503. Nie twierdzić, że DB działa.
- Brak FFmpeg/FFprobe: CLI zwróci błąd zależności. Pokazać probe-*.json i syntetyczne podglądy z artifacts, nie generować fikcyjnych metadanych.
- Zakończenie: `docker compose down` zachowuje wolumen; nie stosować `down -v` na zastanych danych.

Zamknięcie: kryteria techniczne S1 sprawdzone; auth/szyfrowanie/import/ML/RTSP i produkcyjne HTTPS są kolejnym zakresem. Formalne review zespołu i zdalny CI pozostają do zatwierdzenia.
