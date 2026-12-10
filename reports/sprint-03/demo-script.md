# Sprint 03 — pokaz offline end-to-end

Około 12–15 min, trzy osoby. Tylko własny syntetyczny film, bez prywatnych danych/haseł/kluczy/TOTP na ekranach raportu.

## Przygotowanie wspólne

```sh
python scripts/configure_dev.py
docker compose up --build
```

Wymagany Docker Desktop Linux, porty8081/8001, działające web/api/db/redis/worker. Nie kasuj bazy/klucza/wolumenów. Lokalne dane kont w ignorowanym secrets/demo-accounts.json; TOTP w authenticatorze6cyfr/30s. Użyty kod czeka na następny krok przed ponownym logowaniem.

## Mikołaj — kolejka, statusy i szyfrogram (3 min)

1. `docker compose ps`: pięć usług, worker healthy. Wyjaśnij: to jeden worker RQ na istniejącym Redis, nie zewnętrzna chmura.
2. Zaloguj demo-editor w http://localhost:8081. Wybierz `demo_data/offline-demo.mp4`, FACE/TEXT/VOICE. Każdy upload ma nowe UUID.
3. Pokaż historię NEW→VALIDATING→QUEUED→PROCESSING→IN_REVIEW (szybkie stany mogą pojawić się już tylko w historii). To faktyczne etapy, bez udawanych opóźnień.
4. Pokaż tylko nazwy/sygnatury plików w zaszyfrowanym magazynie originals/ i drafts/, bez klucza i bez odszyfrowanego oryginału. Nie wyświetlaj środowiska procesu ani prywatnego JSON.
5. Pokaż wynik testu `artifacts/api-offline-flow.json`: review200, Range206/1024b, private no-store i401 po logout. Endpoint oryginału/eksportu nie istnieje. Swagger: http://localhost:8001/docs.

## Jacob — rzeczywiste maski i audio (4 min)

Otwórz `artifacts/offline-input-frame.png` i `offline-draft-frame.png`, następnie `draft-from-api.mp4` albo player w UI. Twarz/napis to geometryczny syntetyczny fixture; położenia face/OCR/ASR są kontrolowane i rozpoznawane tylko po SHA256 całego pliku. To nie automatyczne rozpoznawanie dowolnej twarzy/mowy.

Wyjaśnij przebieg: detektor→IoU→czarna maska z marginesem; osobno ASR adapter→regex PII→cisza i pitch-shift. Posłuchaj około0,92–1,78s: cisza obejmuje interwał fixture PII. To tony, nie prawdziwy głos. Pokaż synthetic-transform-checks.json — pomiary wyłącznie pikseli i syntetycznych tonów, nie recall/WER/re-ID.

Powtarzalny CLI przy lokalnych FFmpeg/FFprobe i media_core:

```sh
python -m media_core process demo_data/offline-demo.mp4 reports/sprint-03/artifacts --synthetic-fixture
```

Wyjątek zapisu diagnostyki dotyczy tylko SHA-zweryfikowanego własnego fixture. Runtime przetwarza raw wyłącznie w tmpfs. Nie regeneruj filmu/manifestu podczas pokazu; zmieniony plik nie uruchamia kontrolowanych adapterów. Zwykły plik bez OCR/ASR lub ponad budżetem powinien skończyć SAFE_BLOCKED/FAILED, nigdy oryginałem jako draftem.

## Maciej — player, timeline i lokalna korekta (4 min)

1. Wybierz zadanie IN_REVIEW. Player pobiera chroniony draft z cookie sesji; nigdy oryginał. Odtwórz i kliknij zdarzenie timeline po loadedmetadata.
2. Pokaż FACE/TEXT/AUDIO_PII/VOICE, zakresy czasu, track/bbox, nazwy adapterów i etykiety placeholder/niekalibrowana pewność. Nie ma transkrypcji/danych OCR w raporcie API.
3. Dodaj lokalną maskę, zmień x/y/czas, przesuń strzałkami (Shift=10px). Pokaż wyraźne „niezapisana/niewygenerowana”. Serwerowa wersja1 i plik pozostają bez zmian. Nie udawaj PATCH/akceptacji.
4. Pokaż brak eksportu i komunikat wymagania przeglądu. Po wylogowaniu preview wymaga ponownego MFA. Lokalna nakładka znika po zamknięciu panelu, bo nie jest jeszcze zapisana.
5. Pokaż `artifacts/review-compose.png` i wynik testów: Python136PASS, komponenty23PASS, Playwright7PASS.

## Automatyczny pokaz/test

W frontend po npm ci i instalacji Chromium:

```powershell
$env:RW_E2E_BASE_URL='http://127.0.0.1:8081'
$env:RW_E2E_CREDENTIALS_FILE='../secrets/demo-accounts.json'
npm.cmd run test:e2e
```

Końcowy wykonany przebieg:7PASS, zeroSKIP,1,6min. Prywatne sekrety nie są logowane ani zrzucane. Nie przebudowuj kontenerów podczas testu i nie używaj równocześnie kont/kodów TOTP testów. Cztery przypadki są kontrolowane; trzy korzystają z prawdziwego MFA/importu/RQ/preview i roli.

## Fallback bez fikcyjnego sukcesu

- Brak DB/Redis/workera/klucza: pokaż status błędu i brak preview; zapisane compose-status/api-offline-flow/review-compose to artefakty poprzedniej rzeczywistej sesji, nie dowód aktualnie działających usług.
- Brak OCR/ASR dla zwykłego pliku lub przekroczenie raw/CFR: SAFE_BLOCKED jest oczekiwanym ograniczeniem, nie działającą anonimizacją. Użyj kanonicznego fixture do pokazu.
- Błąd GCM/retencja: preview ma odmówić, nie podstawiać oryginału. Nie modyfikuj produkcyjnych szyfrogramów w celu pokazu; użyj testów negatywnych/backend-validation.txt.
- Problem z TOTP: sprawdź czas i zaczekaj na następny kod, nie wyłączaj MFA/replay i nie resetuj klucza.
- Koniec: `docker compose down`, bez -v. S4 ma dodać zapis/przeliczenie korekt, nową akceptację i eksport; nie są ukończone w S3.
