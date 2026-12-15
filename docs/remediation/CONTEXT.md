# ReportersWatch — kontekst naprawy bety

Stan audytu: 2026-12-13, lokalny `main` przy `752724e`, istniejący tag `v0.1.0-beta`. Przebieg pokazowy na syntetycznym materiale i gotowość do zwykłych nagrań to dwie osobne bramki. Decyzja dla użytecznej bety Sprintu 4: **FAIL**. Źródła, dowody i rozbieżności znajdują się w [AUDIT.md](AUDIT.md), kolejność prac w [BACKLOG.md](BACKLOG.md).

## Architektura i decyzje

React/TypeScript korzysta z FastAPI za lokalnym nginx. OpenAPI w `contracts/openapi.json` generuje typy klienta. PostgreSQL z Alembic przechowuje metadane, wersje i audyt. Redis/RQ kolejkuje identyfikatory, pojedynczy worker wywołuje niezależny `media_core` z FFmpeg/FFprobe i OpenCV. Docker Compose uruchamia web, API, worker, PostgreSQL i Redis. Oryginał i draft są szyfrowane AES-256-GCM poza DB, klucz poza wolumenem, plaintext wyłącznie w kontrolowanej pamięci/tmpfs. Środowisko demonstracyjne jest lokalne i ograniczone do HTTP na loopback.

Hasło + TOTP, sesja cookie, CSRF, autoryzacja właściciela i role działają po stronie serwera. EDITOR odzyskuje własne oryginały, ADMIN i ORIGINAL_RECOVERY wszystkie, po świeżym TOTP i uzasadnieniu. Rola odzyskiwania ma metadane bez praw do edycji. Audyt zapisuje HMAC powodu. Jedna polityka demonstracyjna 24 h, ADMIN 5 s–7 dni dla przyszłych importów. Korekta regeneruje wynik z oryginału, zwiększa wersję i cofa akceptację. Eksport wymaga aktualnej zatwierdzonej wersji. Rozbieżności z DIW są otwarte.

## Granica Sprintu 4

Celem jest działający cykl plikowy: MFA → import MP4/MOV/MP3 i wybór cech → bezpieczny draft → review i korekta → nowa wersja → indywidualna akceptacja → eksport MP4/H.264/AAC albo MP3, wraz z odzyskaniem, retencją i podstawowymi statystykami. Pokaz używa syntetycznego fixture. Reporter face manual override oraz etykieta REPORTER są dopuszczonymi jawnymi uproszczeniami. Fixture OCR/ASR z wcześniejszych sprintów dostarczają przewidywalne scenariusze demo. Użyteczna beta potrzebuje działającego baseline dla typowego legalnego materiału w uzgodnionym profilu. Brak adaptera albo niepewność muszą pozostawać widoczne i fail-closed.

RW-02 dekoduje CFR/VFR strumieniowo według PTS i wyrównuje audio do wspólnej osi. Obowiązują osobne budżety kopii BGR, audio, plików skompresowanych i czasu. [RW-03](RW-03.md) dodaje lokalne OCR/ASR PL/EN poza fixture. Podstawowe PII jest wykrywane heurystycznie, a nierozpoznani mówcy pozostają `UNCERTAIN`. [RW-04](RW-04.md) włącza YuNet z bezpiecznym odzyskiwaniem utraconych tracków. Niepotwierdzone straty zachowują pełną maskę. [RW-05](RW-05.md) grupuje zdarzenia w osi czasu według PTS i ID tracku, zachowując źródłową geometrię do korekt. Dowody przetwarzania PTS są w [RW-02.md](RW-02.md). [RW-06](RW-06.md) rozdziela import, listę, szczegóły z automatycznym przejściem do edytora, statystyki i ustawienia. Nazwa pliku jest autoryzowanym polem objętym retencją.

## Zasady kolejnej pracy

- [RW-01](RW-01.md) chroni maski systemowe przez API i renderer. [RW-UAT-01](RW-UAT-01.md) dopuszcza osobne, audytowane rozstrzygnięcie niepewności po podglądzie fragmentu z MFA. Błąd techniczny bez draftu nadal blokuje wynik. Raport opisuje także spinner, rozbieżność obrazów VOICE i wydzielone konto testowe. Utrzymuj istniejący stack, statusy i zgodność wersjonowanego kontraktu.
- [RW-PERF-01](RW-PERF-01.md) rozszerza ten proces o maski czasowe, grupowanie według PTS i wyjątek podglądu klipu wyłącznie w izolowanym UAT. Rozdziela gotowość od awarii inferencji. Worker publikuje rzeczywiste etapy i używa jednego uchwytu OCR na zadanie. Pełne odzyskanie wciąż wymaga MFA. W raporcie są pomiary i polecenie aktualizacji zachowujące sekrety.
- [RW-EDITOR-01](RW-EDITOR-01.md) opisuje przestrzeń edytora, korektę tracków, maski kluczowane wg PTS i zachowanie ścieżki chronionego podglądu.
- [RW-EDITOR-02](RW-EDITOR-02.md) łączy zwykłe korekty i decyzje chronione w jednej sesji, z autoryzowanym podglądem w tym samym odtwarzaczu i transakcyjnym zapisem jednej wersji.
- [RW-AI-01](RW-AI-01.md) rozdziela odzyskiwanie tracków FACE i OCR. Zwiększa wejście YuNet i maskuje czytelne numery polskich tablic przez lokalny OCR w opcji Tekst. Niezależny benchmark pozostaje do wykonania.
- [RW-CRITICAL-01](RW-CRITICAL-01.md) odtwarza zgłoszenie na oryginale. Chroniony klip VFR zachowuje precyzję PTS. Potwierdzone optycznie wyjście twarzy może pozostawić lokalną maskę korytarza przy krawędzi. Dalsza nierozstrzygnięta utrata pozostaje chroniona.
- Weryfikuj każdą zmianę na ukierunkowanym teście i legalnych syntetycznych lub licencjonowanych materiałach. Rozróżniaj dowód zachowania fail-safe, test transformacji sygnału i pomiar skuteczności.
- W E2E używaj nowego projektu Compose i uruchamiaj kod testów z kopii roboczej. Testy mają sztywne ścieżki screenshotów do historycznego raportu. Sekrety i dane użytkownika pozostają poza odczytem i artefaktami.
- Zachowaj istniejące wolumeny, pliki użytkownika i raporty. Wymagania DIW i planu uzgadniaj jawnie. Weryfikuj pełne suite przy domknięciu bramki, a w trakcie używaj testów dotkniętych modułów.
- RTSP, pełne benchmarki jakości i sprzętu oraz odbiór produkcyjny należą do Sprintów 5–7. Stan kolejnych prac jest w [backlogu](BACKLOG.md).
