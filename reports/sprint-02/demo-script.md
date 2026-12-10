# Sprint 02 — scenariusz pokazu dla trzech osób

Czas: około 12 minut. Materiały wyłącznie syntetyczne. Nie pokazuj `.env`, haseł, sekretów TOTP, klucza ani wypełnionego formularza logowania na zrzutach.

## Przygotowanie wspólne

```sh
python scripts/configure_dev.py
docker compose up --build
```

Docker Desktop Linux, porty 8081/8001, prywatny plik secrets/demo-accounts.json. Konfigurator nie resetuje istniejących sekretów. Dodaj totp_secret wybranego konta do lokalnego authenticatora (6 cyfr, SHA-1, 30 s). Po wykorzystaniu kodu logowanie tym samym kodem zostanie odrzucone; zaczekaj na następny. Zapisane wcześniejsze zadania są dopuszczalne — lista nie musi być pusta.

## Mikołaj — rzeczywiste MFA i 403 (4 min)

1. Otwórz http://localhost:8081. Zaloguj demo-editor hasłem i aktualnym TOTP. Samo hasło bez TOTP nie tworzy sesji.
2. Odśwież stronę: sesja pozostaje, `/api/auth/me` weryfikuje ją po stronie serwera. Pokaż http://localhost:8001/docs oraz role/statusy kontraktu.
3. Wyloguj, zaloguj demo-original_recovery jego hasłem/TOTP. UI nie daje formularza importu.
4. Pokaż 403 również na serwerze. W konsoli tej samej przeglądarki można wykonać poniżej; token pozostaje tylko w pamięci i nie jest wypisywany:

```js
const auth = await (await fetch('/api/auth/me')).json();
const denied = await fetch('/api/jobs', {
  method: 'POST', headers: { 'X-CSRF-Token': auth.csrf_token }, body: new FormData()
});
console.log(denied.status); // 403: rola bez prawa importu, zanim analizowany jest plik
```

Rola ma docelowo prawo kontrolowanego odzyskania, ale nie importu; odzyskiwanie nie jest funkcją S2. Wyloguj konto przed pokazem Macieja.

## Jacob — walidacja i baseline (3 min)

```sh
docker build -f media_core/Dockerfile -t reporterswatch-media .
docker run --rm reporterswatch-media python -m media_core validate demo_data/synthetic.mp4
docker run --rm reporterswatch-media python -m media_core validate demo_data/synthetic.mov
docker run --rm reporterswatch-media python -m media_core validate demo_data/synthetic.mp3
docker run --rm reporterswatch-media python -m media_core detect demo_data/synthetic-face.png --synthetic-fixture
```

Oczekiwane: H.264/AAC, 1280x720, 2000 ms dla wideo; MP3 około sekundy (padding FFprobe zależy od kompilacji, w Linux zmierzono 1080 ms). Detect wykonuje prawdziwy Haar i na geometrycznej twarzy daje 0 — wyjaśnij ograniczenie, bez udawania detekcji. Otwórz artifacts/haar-baseline.png i JSON.

Plik poza zakresem: `artifacts/validation-fixtures/over-30min.mp4` ma syntetyczną oś 40 minut. Przy lokalnym Python+FFmpeg `python -m media_core validate reports/sprint-02/artifacts/validation-fixtures/over-30min.mp4` ma zwrócić błąd i exit1. Z obrazem Docker zamontuj jego katalog read-only do /fixtures i wykonaj validate /fixtures/over-30min.mp4. Brak mounta nie jest dowodem walidacji — pokaż zapisany rzeczywisty `over-30min-rejection.txt` lub `server-over-30min.json` z 422 i zerem nowych zadań.

## Maciej — upload, cechy i status (3 min)

1. Zaloguj demo-editor świeżym TOTP. Wybierz demo_data/synthetic.mp4, cechy i profil demo. Powiedz, że profil nie jest biometrią.
2. Kliknij Importuj bezpiecznie: pasek indeterminate sygnalizuje realne oczekiwanie, bez wymyślonego procentu.
3. Pokaż UUID, wybrane cechy/profil, metadane, termin retencji i SAFE_BLOCKED. Odśwież — dane pozostają. Brak anonimowego wyniku i eksportu jest jawny.
4. Wybierz np. niesensytywny plik tekstowy zapisany pod .mp4 albo syntetyczny MP3 przemianowany na .mp4; serwer odrzuca. Browserowe accept/checkboxy nie zastępują walidacji API.
5. Pokaż rzeczywisty zrzut artifacts/dashboard-compose.png oraz logi testów: Python 89 PASS, komponenty 12 PASS, E2E 4 PASS.

## Test pokazu automatycznego

W frontend, po npm ci i instalacji Chromium:

```powershell
$env:RW_E2E_BASE_URL='http://127.0.0.1:8081'
$env:RW_E2E_CREDENTIALS_FILE='../secrets/demo-accounts.json'
npm.cmd run test:e2e
```

Test sam odczytuje prywatną konfigurację, generuje TOTP i czeka na świeży krok, bez wypisywania sekretów. Dwa testy są kontrolowanymi przypadkami UI, dwa rzeczywistymi MFA/import/RBAC. Podczas testu nie przebudowuj kontenerów; nie używaj równocześnie tych samych kont/kodów TOTP. Wykonany końcowy przebieg: 4 PASS, 43,5 s, zero SKIP.

## Fallback bez fikcyjnego działania

- Brak Docker/DB/bezpiecznego tmpfs: import ma odmówić, nie przełączać się na trwały plaintext. Pokaż rzeczywiste api-readiness.json, compose-status.txt, dashboard-compose.png i logi, mówiąc, że to artefakty wykonanej sesji.
- Brak FFmpeg: pokaż kontrolowany błąd adaptera i zapisane validate-*.json. Nie podstawiaj zmyślonych metadanych.
- Kłopot z MFA: sprawdź czas authenticatora i zaczekaj na następny kod; nie wyłączaj TOTP ani blokady replay. Nie usuwaj istniejącego klucza/bazy w celu resetu.
- Syntetyczny detektor nie wykrywa twarzy: pokaż rzeczywiste 0, kontrakt i ograniczenia; nie nazywaj tego poprawną anonimizacją.
- Zatrzymanie: `docker compose down`, bez -v. Automatyczna retencja/rotacja/produkcja i pełny pipeline pozostają do ukończenia.
