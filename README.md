# ReportersWatch — beta v0.1

Lokalny prototyp akademicki. **Sprint 4/7: plik → przetwarzanie → review → korekta/nowa wersja → akceptacja → eksport.** Compose uruchamia lokalne YuNet, Tesseract i Faster-Whisper dla zwykłych materiałów PL/EN. Pokaz na kanonicznym pliku nadal korzysta z jawnych adapterów demo. Identyfikacja reportera pozostaje placeholderem. Beta nie ma live RTSP ani wykazanych progów AI. Produkcja jest blokowana.

## Start i pokaz (10–15 minut)

Wymagania: Python >=3.12, Docker Desktop Linux / Compose v2, wolne porty 8081 i 8001. Multimedia, modele i klucze pozostają lokalnie.

```sh
python scripts/configure_dev.py
docker compose up --build
```

Budowa workera wymaga dostępu do publicznych pakietów i wag. Pliki Whisper Base i YuNet pochodzą z przypiętych rewizji i przechodzą weryfikację SHA-256 podczas budowy. Przetwarzanie używa lokalnych plików modeli. Źródła, ograniczenia i wyniki prób są w [RW-03](docs/remediation/RW-03.md) i [RW-04](docs/remediation/RW-04.md).

Konfigurator zachowuje istniejące sekrety i konta; generuje tylko brakujące. `.env` i `secrets/demo-accounts.json` są prywatne i ignorowane przez Git. Nie usuwaj klucza ani nie zmieniaj hasła istniejącego wolumenu PostgreSQL. Konfigurator nie wypisuje sekretów. Po pierwszej konfiguracji samo `docker compose up --build` uruchamia aplikację, migracje, konta dev i worker bez ręcznego edytowania DB.

1. Otwórz [UI](http://localhost:8081). Prywatnie odczytaj dane `demo-editor` z lokalnego `secrets/demo-accounts.json`; dodaj `totp_secret` do lokalnego authenticatora (SHA-1, 6 cyfr, 30 s). Zaloguj się hasłem i bieżącym kodem. Użytego kodu nie można powtórzyć.
2. Prześlij **demo_data/beta-demo.mp4**, wybierz FACE+TEXT+VOICE i profil demo reportera. To własny syntetyczny film, nie materiał osoby trzeciej. Zobacz UUID, retencję i rzeczywistą historię kolejki.
3. W IN_REVIEW odtwórz draft, zobacz maski i zdarzenia. AUDIO_PII oznacza faktyczne wyciszenie; REPORTER/OTHER/UNCERTAIN pochodzą z ręcznych adnotacji fixture. Profil reportera nie jest biometrią.
4. Przesuń istniejącą lub dodaj maskę, zapisz korektę. Poczekaj na nową wersję z workerem; starszy draft i akceptacja tracą ważność. Korekta przelicza oryginał, bez kolejnych stratnych konwersji draftu.
5. Zaznacz zatwierdzenie bieżącej wersji. Pobierz MP4; przed akceptacją serwer odmawia eksportu, także przy bezpośrednim wywołaniu API. Kolejna korekta wymaga ponownej akceptacji. Każdy plik osobno.
6. Odzyskaj oryginał: podaj uzasadnienie (10–500 znaków) i **nowy, jeszcze nieużyty TOTP** — po logowaniu zaczekaj na kolejny kod. EDITOR odzyskuje własne zadanie; ADMIN i ORIGINAL_RECOVERY wszystkie. Powtórz pokaz na trzech kontach. ORIGINAL_RECOVERY nie może importować, poprawiać, akceptować ani eksportować draftu.
7. ADMIN może ustawić retencję 5 s–7 dni, domyślnie 24 h. Zmiana dotyczy nowych importów; korekty nie wydłużają terminu. Wygasłe zadanie jest blokowane niezależnie od schedulera kasowania. Na koniec pokazu przywróć 86400 s.

Alternatywne fixture: `beta-demo.mov` normalizuje się do MP4/H.264/AAC, `beta-demo.mp3` do MP3. Historyczny `offline-demo.mp4` pozostaje zgodny z S3. Nie regeneruj fixture podczas budowania obrazu: manifesty są związane z kanonicznymi bajtami SHA256, nie z nazwą pliku. Zwykły plik bez wymaganego OCR/ASR może zostać SAFE_BLOCKED; nie dostaje oryginału jako wyniku.

API: [health](http://localhost:8001/health), [ready](http://localhost:8001/ready), [OpenAPI](http://localhost:8001/docs). `/health` faktycznie sprawdza DB. Zatrzymanie: `docker compose down` (zachowuje dane). Osobny test od zera: wygeneruj konfigurację w innym lokalnym katalogu, ustaw RW_DEV_SECRETS_DIR oraz RW_WEB_PORT/RW_API_PORT i użyj `docker compose --env-file <plik> -p <nowy-projekt> up --build`; nie usuwaj starych wolumenów. Porty pozostają na loopback.

## Bezpieczeństwo i ograniczenia

Sesja HttpOnly/SameSite Strict, serwerowy RBAC/właściciel/CSRF, scrypt, TOTP z ochroną przed powtórzeniem. Oryginały i drafty AES-256-GCM poza DB, klucz poza wolumenem/repo. Redis przenosi tylko identyfikatory, bez mediów, transkrypcji i sekretów. Raw/probe/przetwarzanie/download używa zweryfikowanego tmpfs Linux; bez niego upload jest blokowany. API i worker działają jako UID1000 po migracjach. Pełne uwierzytelnienie GCM poprzedza wydanie plaintext; bufory odpowiedzi są sprzątane również po przerwaniu.

Eksport wymaga dokładnej akceptowanej wersji i nieprzekroczonej retencji. Odzyskanie ma osobne MFA/uzasadnienie/audyt; audyt zapisuje digest uzasadnienia zamiast tekstu (decyzja minimalizacji danych, Q-21). Lokalny scheduler usuwa wygasłe szyfrogramy i audytuje błędy. Audyt nie jest produkcyjnie niezmienialny. Autoryzowany preview nie gwarantuje DLP.

Walidacja serwerowa: sygnatura, kontener, rozszerzenie i wszystkie strumienie. Wejście MP4/MOV H.264/H.265 z AAC albo MP3, do 30 min, wideo 720p–4K w orientacji poziomej lub pionowej. Limit demonstracji to **256 MiB na plik i jedna praca offline naraz**. Pipeline przetwarza CFR i VFR według znaczników czasu, z ograniczonym jednoczesnym buforem obrazu. Obowiązują osobne budżety czasu, PCM i danych skompresowanych w tmpfs. Krótki decode importu nie wykrywa wszystkich późnych uszkodzeń.

Lokalne OCR/ASR rozpoznają proste wzorce e-mail i numerów oraz wybrane jawnie opisane pola. Swobodne nazwiska i adresy mogą zostać pominięte. Nadal brakuje modelu tablic i wiarygodnego matchera reportera. Detekcja twarzy, OCR i ASR mają zakres baseline bez potwierdzonego recall. Niepewny mówca nie staje się reporterem. Pitch-shift nie gwarantuje odporności na re-identyfikację. Próby 60 s i krótkiego 4K mają zakres syntetyczny opisany w [RW-02](docs/remediation/RW-02.md). Nie zmierzono materiału 30 min, WER, opóźnienia RTSP ani jakości mowy. Syntetyczny `reporter_voice_reference.wav` jest tonem.

HTTP tylko loopback dev, bez produkcyjnego TLS, rotacji/backupów kluczy, enrollmentu/resetu MFA, gwarancji zabezpieczenia swapu i pełnej rekonsyliacji po awarii. Używaj materiałów syntetycznych.

## Testy i kontrakty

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

FFmpeg/FFprobe na PATH lub RW_FFMPEG/RW_FFPROBE. Test PostgreSQL wymaga osobnej jednorazowej bazy RW_TEST_DATABASE_URL, Redis opcjonalnie osobnego DB15 RW_TEST_REDIS_URL. Brak zależności oznacza jawny SKIP; pełny dowód pochodzi z Linux Compose. Nie wskazuj testom bazy zawierającej materiały.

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

Rzeczywiste E2E po starcie Compose: ustaw RW_E2E_BASE_URL=http://127.0.0.1:8081 oraz RW_E2E_CREDENTIALS_FILE=../secrets/demo-accounts.json i wykonaj `npm run test:e2e` w frontend. Testy liczą TOTP lokalnie i czasem czekają na nowy krok; nie zapisują sekretów do artefaktów. OpenAPI jest źródłem generowanych typów UI. CI obejmuje Python/PostgreSQL/Redis/media, frontend i Compose z realnym E2E. Historyczny CI S2/S3: [48676121605 — success](https://github.com/Macusek/ReportersWatch/actions/runs/48676121605); bieżące wyniki S4 są w raporcie i nie są utożsamiane z tym przebiegiem.

## Pakiet źródłowy i dokumentacja

```sh
python scripts/package_beta.py
```

Tworzy ignorowany `dist/reporterswatch-v0.1.0-beta.zip` z plików widocznych dla Git, bez sekretów/node_modules/wolumenów. Po rozpakowaniu wykonaj dwie komendy startowe powyżej; pakiet nie zawiera gotowych haseł ani klucza. Oznaczenie źródeł: VERSION oraz lokalny tag/commit opisany w raporcie.

Mikołaj prezentuje API, wersje, akceptację/odzyskanie/retencję; Jacob — maski/audio/kodeki i ograniczenia; Maciej — GUI, E2E i Compose. Implementacja agentów nie zastępuje potwierdzonego ludzkiego review zespołu.

[Raport S4](reports/sprint-04/report.md), [pokaz beta](reports/sprint-04/demo-script.md), [kontrakty](docs/sprint-04-plan.md), [architektura](docs/architecture.md), [decyzje](docs/PROJECT_DECISIONS.md), [pytania](docs/OPEN_QUESTIONS.md), [WF/NFW](docs/requirements.md), [backend](backend/README.md), [media](media_core/README.md), [fixture/licencje](demo_data/README.md), [zależności](docs/DEPENDENCIES.md). Starsze raporty zachowano historycznie.
