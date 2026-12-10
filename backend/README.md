# API — sprint 3

Python 3.12+. Instalacja z katalogu repo: `python -m pip install -e "backend[dev]" -e media_core`.
Start całego demo i generowanie lokalnych sekretów opisuje główny README.
Docker API korzysta z kontekstu repo oraz `backend/Dockerfile`.

## Kontrakt 0.3

- `POST /auth/login`: login, hasło i sześciocyfrowy kod TOTP. Dopiero oba składniki tworzą sesję.
- `GET /auth/me`: użytkownik i token CSRF. `POST /auth/logout`: wymaga sesji i `X-CSRF-Token`.
- Cookie `rw_session`: HttpOnly, SameSite=Strict, max-age domyślnie 3600 s. HTTP jest dopuszczone wyłącznie w lokalnym dev; produkcja pozostaje zablokowana do TLS i hardeningu.
- `GET /reporter-profiles`: jawny profil `demo-reporter`, bez biometrii.
- `GET /jobs` i `GET /jobs/{id}`: własne zadania; ADMIN widzi wszystkie. Niedostępny obiekt daje 404, aby nie ujawniać jego istnienia.
- `POST /jobs`: multipart jeden `file`, powtarzane `features=FACE|TEXT|VOICE`, opcjonalny `reporter_profile_id=demo-reporter`. Wymagane MFA i CSRF. EDITOR/ADMIN importują, ORIGINAL_RECOVERY otrzymuje 403.
- Import zapisuje metadane i zaszyfrowany oryginał, następnie zleca rzeczywiste zadanie RQ. Zwraca 201 i `QUEUED`; awaria Redis daje jawny `FAILED` bez draftu. Historia ma rzeczywiste czasy NEW/VALIDATING/QUEUED/PROCESSING/IN_REVIEW albo błędu. Wynik roboczy ma `demo=true`; nie ma eksportu, podglądu oryginału, odzyskiwania ani endpointu zatwierdzania.
- `/health`: diagnostyczne 200 z rzeczywistym zapytaniem DB; `/ready`: 503 bez DB.
- `/contract`, `/openapi.json`, `/docs`: wersjonowany kontrakt. Cookie, nagłówek CSRF i błędy są opisane w OpenAPI.

## Sekrety i konta

`RW_ENCRYPTION_KEY`: base64url z dokładnie 32 bajtów losowych. Hasła są hashowane scrypt (N=16384,r=8,p=1, losowa sól). TOTP jest szyfrowane AES-256-GCM. Baza przechowuje SHA-256 losowego tokenu sesji. CSRF jest HMAC związanym z sesją. Kody TOTP mają okno ±1 krok i atomową kontrolę ponownego użycia licznika. Pięć nieudanych prób w pięć minut blokuje dalsze próby według loginu oraz adresu klienta. Prawidłowe logowanie nie usuwa wspólnego limitu adresu. W prototypie API działa z jednym workerem; nie ufamy dowolnemu X-Forwarded-For.

Dev bootstrap jest jawny: `RW_ENV=dev`, `RW_ENABLE_DEV_ACCOUNTS=true`, `RW_DEV_ACCOUNTS_FILE` wskazujące prywatny lokalny JSON `{accounts:[{login,role,password,totp_secret}]}`. Minimalna długość hasła bootstrapu to 12 znaków. Seed jest idempotentny: tworzy/aktywuje nieaktywne konta, nie resetuje aktywnych po każdym restarcie i nie wypisuje sekretów. Stare nieaktywne konta sprintu 1 są aktywowane tylko przez ten plik. Zmiana klucza bez migracji zaszyfrowanych sekretów uniemożliwi logowanie — rotacja kluczy jest długiem technicznym.

W kontenerze root wykonuje wyłącznie migrację, bootstrap i ustawienie praw magazynu, następnie `gosu` przełącza API na UID/GID 1000. API nie czyta ponownie pliku kont. Redis obsługuje RQ. Jeden odrębny worker offline działa z tej samej wersji obrazu jako UID 1000 (`command: [worker]`).

## Bezpieczeństwo importu

`RW_MAX_UPLOAD_BYTES`: domyślnie i maksymalnie 256 MiB (ograniczenie prototypu; nie jest deklaracją obsługi dowolnego 30-minutowego 4K). Jeden import naraz. Dozwolony narzut multipart to 64 KiB, maksymalnie jeden plik i cztery pola. Uwierzytelnienie i CSRF następują przed parsowaniem multipart. Multipart pozostaje w ograniczonej pamięci i nigdy nie używa domyślnego dyskowego spool.

`RW_TEMP_DIR=/run/reporterswatch-tmp` **musi** być istniejącym Linux tmpfs zweryfikowanym na podstawie `/proc/self/mountinfo`. Bez tmpfs import zwraca 503; nie ma fallbacku do dysku hosta. Staging raw ma losową nazwę i tryb 0600. `media_core.validate_file` weryfikuje zawartość, wszystkie strumienie, limity i krótki decode. FFmpeg/FFprobe są lokalne; nie wysyłają mediów do zewnętrznych usług. Adapter jest wykonywany w threadpool, a brak binariów daje 503.

`RW_STORAGE_DIR=/var/lib/reporterswatch` zawiera wyłącznie szyfrogramy nazwane UUID. Format: `RW01` + nonce 12 bajtów + ciphertext + tag GCM 16 bajtów; UUID zadania jest AAD. Klucz nie jest zapisywany w magazynie. Raw jest usuwany przed zatwierdzeniem metadanych. Obsługiwane błędy importu usuwają staging i częściowy szyfrogram; błąd usuwania jest audytowany i daje 503. Nieoczekiwane błędy i walidacja żądania mają ogólne odpowiedzi bez surowych danych, ścieżek, kodów MFA i sekretów. Logowanie dostępu i telemetryka FastAPI są wyłączone. Nginx musi również mieć bezpieczny tmpfs dla bufora żądań — konfiguracja Compose realizuje ten warunek.

Pełna retencja, odtwarzanie po awarii procesu, usuwanie osieroconych szyfrogramów, rotacja kluczy, odzyskiwanie i twarde limity pamięci wymagają dalszych sprintów. Nie wolno używać prototypu do prawdziwych materiałów osobowych przed ukończeniem zabezpieczeń. Detekcja/ML nie odblokowuje publikacji w tym sprincie.

## Walidacja

`python -m pytest -c backend/pyproject.toml backend/tests -q --tb=short`

Wymagany `PYTHONPATH` zawiera `backend/src` i `media_core/src` lub oba pakiety są zainstalowane. Testy mediów wymagają lokalnych FFmpeg/FFprobe (`RW_FFMPEG`, `RW_FFPROBE`). Testy wykorzystują syntetyczne fixture i losowe jednorazowe poświadczenia. Bufor testowy może być jawnie wstrzyknięty wyłącznie przy `RW_ENV=test`; nie jest to dozwolone w dev.

Opcjonalny `RW_TEST_DATABASE_URL` wskazuje osobną jednorazową bazę PostgreSQL. Test migruje ją do head. Bez zmiennej jest SKIP; migracje up/down sprawdzane są na SQLite dopuszczonym wyłącznie w testach. Odrębny test sprawdza aktualizację schematu ze sprintu 1.

`python -m ruff check backend` i `python -m ruff format --check backend`.
Generowanie kontraktu: `PYTHONPATH=backend/src:media_core/src python -m reporterswatch_api.export_contract contracts` (PowerShell separator `;`). Test porównuje schemat ze stanem aplikacji.


## Kolejka, worker i draft sprintu 3

`python -m reporterswatch_api.worker` uruchamia pojedynczy worker RQ; kontener używa `backend/entrypoint.sh worker`. API musi ukończyć migrację przed startem workera. Sprawdzenie heartbeat: `python -m reporterswatch_api.worker --healthcheck`. Nazwa kolejki i workera to `reporterswatch-offline`, worker TTL 60 s, okno health 90 s, monitoring konia 10 s. Po twardym zabiciu procesu może być konieczne odczekanie na wygaśnięcie starego wpisu; automatyczny failover nie jest celem prototypu. `RW_WORKER_TIMEOUT_SECONDS` domyślnie 600 s (zakres 10–3600 s), nie jest deklaracją wydajności.

Do Redis trafia wyłącznie kanoniczny UUID jako argument, identyfikator i opis zadania oraz techniczne dane RQ. Serializacja JSON zamiast pickle. `RestrictedJob` dopuszcza tylko własny punkt wejścia i jeden UUID bez kwargs/instancji; odrzuca zewnętrzne funkcje, a callbacki/webhooki z kolejki zastępuje stałymi lokalnymi handlerami. Zawartość mediów, nazwy wejść, transkrypcje, raport i sekrety nie trafiają do Redis. `result_ttl=0`, `failure_ttl=0`; worker oddaje `None`. Diagnostyka awarii jest ogólna, bez tracebacków w Redis.

Import zapisuje `originals/{uuid}.rwenc`, zachowując możliwość odczytu istniejącego szyfrogramu sprintu 2 `{uuid}.rwenc`. Zapis DB i status QUEUED są zatwierdzane **przed** enqueue. Awaria kolejki jest widoczna w DB; żaden niedostępny wynik nie uzyskuje IN_REVIEW. Worker atomowo przejmuje wyłącznie QUEUED, więc powtórzenie UUID nie nadpisuje zakończonego wyniku.

Worker odszyfrowuje oryginał do osobnego `work-{uuid}` w zweryfikowanym tmpfs. GCM musi zostać zweryfikowane przed uruchomieniem `OfflineMediaProcessor`. Dekodowane klatki/audio i wynik roboczy pozostają w tmpfs. Adaptery fixture działają wyłącznie dla zgodnej treści SHA256 kanonicznego własnego materiału, nigdy na podstawie nazwy. Zwykłe pliki bez wymaganych adapterów otrzymują SAFE_BLOCKED/FAILED. Prawdziwy draft jest szyfrowany do `drafts/{uuid}-v{version}.rwenc`, z tym samym formatem RW01 i osobnym AAD `{uuid}:{version}`. Do DB trafia tylko bezpieczny, typowany raport zdarzeń i adapterów. Timeout/stop/awaria konia zapisują FAILED i sprzątają częściowe pliki; niepowodzenie czyszczenia blokuje podgląd i jest audytowane.

`GET /jobs/{id}/review` zwraca wersję, zdarzenia, adaptery i względny adres podglądu. `GET /jobs/{id}/preview` wymaga sesji i właściciela/ADMIN, statusu IN_REVIEW oraz niewygasłej retencji. Obsługuje pełny wynik i pojedynczy Range (206), błędny Range daje 416; brak wyniku 409, wygaśnięcie 410, cudzy zasób 404. Plik jest w całości uwierzytelniany GCM w tmpfs **przed pierwszym bajtem odpowiedzi**. Preview ma `Content-Disposition: inline`, `private, no-store` i nigdy nie odczytuje oryginału. Retencja i termin sesji są sprawdzane ponownie po odszyfrowaniu, a strumień jest zatrzymywany po osiągnięciu wcześniejszego terminu. Katalog plaintext jest usuwany w finally odpowiedzi, także przy przerwaniu połączenia. Nie da się zapobiec zapisaniu przez uprawnionego użytkownika oglądanego draftu; nie jest to endpoint zaakceptowanego eksportu.

Testy queue/worker/preview: `python -m pytest -c backend/pyproject.toml backend/tests/test_offline.py -q --tb=short`. Opcjonalny `RW_TEST_REDIS_URL` powinien wskazywać osobną testową bazę Redis, np. DB15. Test usuwa wyłącznie własny UUID; nie wykonuje FLUSHDB. Bez tej zmiennej integracja Redis jest jawnie SKIP. Test lokalny pipeline zezwala na dysk **tylko** dla własnego fixture ze zgodnym SHA; runtime worker nie ma takiego obejścia. Produkcja, deklaracje jakości/latencji, pełna retencja i odzyskiwanie pozostają poza gotowością systemu.
