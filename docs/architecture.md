# Architektura — Sprint 04 / beta v0.1

## Cykl bety

```mermaid
flowchart LR
  upload[Import / walidacja / AES-GCM] --> queue[RQ: UUID]
  queue --> process[Obraz i audio z oryginału w tmpfs]
  process --> review[IN_REVIEW: chroniony draft i zdarzenia]
  review --> correction[Korekta: nowa wersja / cofnięcie akceptacji]
  correction --> queue
  review --> approve[Akceptacja konkretnej wersji]
  approve --> export[APPROVED / EXPORTED: autoryzowany download]
  source[Zaszyfrowany oryginał] --> stepup[Każda rola: świeży TOTP + reason + audyt]
  stepup --> recovery[Kontrolowany download po GCM]
```

API 0.4 i współdzielony MaskCorrection ustalono przed równoległą pracą (sprint-04-plan.md). Wersja i zatwierdzenie są sprawdzane na serwerze. Korekta zastępuje wskazane zdarzenie lub dodaje maskę, tworzy nową wersję z oryginału i wymaga ponownego review/akceptacji. Nie nakłada się kolejnych korekt na stratnie zakodowany draft. Brak wyniku/błąd/integralność/wygaśnięcie blokują publikację. Statystyki liczą zdarzenia, nie osoby i nie recall.

Odzyskanie to odrębna autoryzacja: EDITOR własne, ADMIN i ORIGINAL_RECOVERY wszystkie zadania. Ponowne MFA ma wspólną ochronę przed powtórzeniem z logowaniem. Podanie uzasadnienia jest obowiązkowe, audyt ma jego digest zamiast tekstu. ORIGINAL_RECOVERY ma metadane i odzyskanie, bez review/korekt/akceptacji/eksportu. Zarówno wynik, jak i oryginał przechodzą pełną weryfikację GCM przed odpowiedzią; plaintext wyłącznie tmpfs, z usuwaniem po zakończeniu/przerwaniu.

Polityka retencji jest trwała w PostgreSQL, domyślnie 24 h, zmiana ADMIN dotyczy nowych importów. Scheduler lokalnego API sprząta wygasłe szyfrogramy, zapisuje błędy do audytu; bramka dostępu opiera się na expires_at niezależnie od postępu kasowania. Kolejka/worker nadal pojedyncze offline; pełna rekonsyliacja po utracie hosta nie jest ukończona.

Pipeline łączy H.264/AAC MP4 (również z MOV) lub MP3. Bazowe maskowanie/tracking/regex/wyciszenie/pitch-shift działają naprawdę. Reporter może pozostać bez zmiany jedynie w jawnie ręcznie opisanym zaufanym fixture z wybranym profilem. Nie ma produkcyjnego rozpoznawania tożsamości. Beta nie udostępnia live, docelowych modeli ani pomiarów jakości/wydajności.

Compose ma API, worker, web, PostgreSQL, Redis i osobne tmpfs. Parametry portów i katalogu prywatnych kont pozwalają uruchomić oddzielny projekt z nowymi wolumenami. Pakiet źródłowy tworzony przez scripts/package_beta.py odrzuca Git-visible ścieżki sekretów; samodzielny start po rozpakowaniu wymaga wyłącznie README, konfiguratora i Docker Compose.

Opis S3 i starszy poniżej jest historyczny; jego brak akceptacji/korekt/odzyskania zastępuje cykl S4 powyżej.

## Zmiany S3

```mermaid
flowchart LR
  ui[React: import / polling / review] --> api[FastAPI + MFA/RBAC]
  api --> db[(PostgreSQL: lifecycle / review)]
  api --> queue[(Redis / JSON RQ)]
  queue --> worker[1 worker offline]
  worker --> image[Detektor / IoU / czarne maski / OCR adapter]
  worker --> audio[ASR adapter / regex PII / cisza / pitch-shift]
  worker --> storage[Oryginały i drafty AES-256-GCM]
  storage --> preview[Tmpfs: pełne sprawdzenie GCM]
  preview --> ui
```

Import po walidacji zapisuje oryginał w originals/, metadane/historię NEW→VALIDATING→QUEUED w DB i do kolejki tylko kanoniczny UUID. JSONSerializer i ograniczony typ zadania nie pozwalają wybierać funkcji/callbacków z danych klienta. Redis ma lokalny wolumen AOF; nie przechowuje multimediów, transkrypcji ani ścieżek oryginału.

Worker atomowo zajmuje zadanie QUEUED→PROCESSING, odszyfrowuje oryginał do własnego tmpfs, uruchamia rozdzielone adaptery obrazu/audio i zapisuje osobny szyfrogram draftu w drafts/. Wynik jest IN_REVIEW, FAILED albo SAFE_BLOCKED. Brak adaptera/budżetu/integralności nigdy nie zwraca oryginału jako wyniku. Nie ma eksportu ani akceptacji. Historie/czasy stanów są rzeczywiste, nie opóźniane do animacji UI.

Demonstracja używa własnego offline-demo.mp4, którego SHA256 musi zgadzać się z kanonicznym manifestem. Fixture face/OCR/ASR są jawnymi kontrolowanymi placeholderami; tracking, maskowanie klatek, wyciszenie i pitch-shift są wykonywane rzeczywiście. Zmieniony/zwykły plik nie uruchamia tych adapterów. Haar/IoU/regex to baseline bez wykazanej jakości; reporter pozostaje UNCERTAIN. Limity raw/klatek/CFR chronią pamięć i są ograniczeniem prototypu, nie zmianą wymagań klienta.

Preview ma sesję, kontrolę właściciela/ADMIN, statusu i retencji. Cały tag GCM sprawdzany jest przed pierwszym bajtem plaintext; pojedynczy Range wspiera player. Tymczasowe pliki żyją tylko w tmpfs i są usuwane po odpowiedzi/rozłączeniu. Sesja i retencja ograniczają czas streamu. Wygasły wynik nie jest dostępny; scheduler fizycznego kasowania nadal nie jest kompletny.

UI odpytuje lifecycle, pokazuje wideo/audio, oś czasu, kategorie/adaptery i jawne etykiety placeholder/niekalibrowana pewność. Korekty masek są lokalnym modelem: nie zmieniają pliku ani serwerowej wersji, nie udają zapisu/audytu/akceptacji. S4 ma dodać zapis i ponowne przeliczenie.

Compose dodaje wyłącznie worker do istniejących web/api/db/redis. API i worker mają oddzielne tmpfs i wspólny szyfrowany wolumen. Przegląd/bufory nginx nadal tmpfs. Startup root wykonuje migracje/prawa, procesy API/worker działają jako UID1000. Konfiguracja pozostaje lokalnym dev HTTP; TLS, rotacja, backup i pełna retencja nie są ukończone.

Poniższy opis S2/S1 zachowano historycznie.

## Zmiany S2

React korzysta z lokalnej sesji cookie HttpOnly po hasło+TOTP; nie przechowuje tokenu sesji w localStorage. Backend weryfikuje aktywność konta, oba składniki, ważność sesji, rolę, właściciela zadania i CSRF przy mutacjach. Sekrety TOTP są zaszyfrowane, tokeny sesji zahashowane. Dev bootstrap pobiera losowe konta z prywatnego JSON, bez ujawniania ich w odpowiedziach API/logach.

Upload: uwierzytelnienie/CSRF/RBAC -> ograniczony multipart w pamięci -> tymczasowy plaintext wyłącznie w zweryfikowanym tmpfs -> sygnatura/rozszerzenie/strumienie/limity/decode smoke -> AES-256-GCM -> plik szyfrogramu w wolumenie -> transakcja MediaJob/AuditEvent -> SAFE_BLOCKED. Każdy błąd usuwa dane tymczasowe i blokuje wynik; eksport/odszyfrowanie nie są endpointami S2. Polityka cech, UUID, metadane i expires_at są trwałe w DB. Nie ma procesu anonimizacji ani publikacji.

Klucz pochodzi z lokalnego env; wolumen mediów nie zawiera klucza. Compose zapewnia oddzielny tmpfs 512 MiB z uprawnieniami dla użytkownika API, trwały wolumen szyfrogramów i read-only bootstrap kont. Nazwa projektu reporterswatch-sprint01 pozostaje celowo, aby migracja S2 zachowała istniejącą bazę; nazwa nie oznacza zakresu funkcji. Binariów nie zapisujemy w PostgreSQL. Produkcja pozostaje blokowana.

media_core udostępnia validate_file i niezależne adaptery. OpenCV Haar jest uruchamialnym baseline detekcji na klatce; nie wyłącza reportera z masek. OCR/tablice mają jawny stan niewdrożony. RQ/worker i RTSP pozostają przyszłą integracją. Jedna praca importu, limit 256 MiB; tmpfs nie jest gwarancją zaszyfrowanego swapu hosta.

Poniższy diagram i opis fundamentu S1 zachowano jako kontekst; stwierdzenia o braku logowania/importu dotyczą stanu S1, zastąpionego wyżej.

## Fundament S1 (historycznie)

```mermaid
flowchart LR
  browser[React / TypeScript] -->|/api nginx lub Vite proxy| api[FastAPI]
  api --> db[(PostgreSQL: metadane)]
  worker[Przyszły worker RQ] -.-> redis[(Redis)]
  worker -.-> media[media_core / wymienne adaptery]
  media --> ffmpeg[FFprobe / FFmpeg lokalnie]
```

Linie przerywane opisują integrację planowaną, jeszcze nieuruchomioną. Redis w Compose jest fundamentem kolejki, a nie dowodem przetwarzania. W S1 API nie importuje, nie zapisuje i nie publikuje mediów; `/jobs` jest jawną pustą odpowiedzią demo. `media_core` ma osobny CLI do diagnostyki wyłącznie syntetycznych przykładów. Techniczny preview nie przechodzi anonimizacji i nie może być użyty jako wynik publikacyjny.

Backend: Pydantic do konfiguracji i DTO, SQLAlchemy do modelu metadanych, Alembic do migracji. Pliki binarne pozostają poza DB. OpenAPI z aplikacji jest wersjonowany w `contracts/openapi.json`; CI musi wykrywać rozbieżność. Statusy i role mają jeden kontrakt. Typy UI powstają z OpenAPI. DB-check nie deklaruje gotowości, jeśli PostgreSQL nie odpowiada.

Media: modele klatek, detekcji, tracków i segmentów audio, protokoły MediaProcessor i ReporterMatcher, wymienny adapter FFprobe. Demo nie rozpoznaje tożsamości i nie zwraca oryginału jako bezpiecznego wyniku. Docelowe adaptery OCR/ASR/detekcji działają lokalnie i wymagają osobnych benchmarków.

Frontend: jawne wejście demonstracyjne, bez hasła/TOTP i bez sesji. Przejście do dashboardu pokazuje konstrukcję interfejsu, nie spełnia MFA. Widoczne stany ładowania, błędu i pustej listy. Brak aktywnych operacji multimedialnych.

## Środowisko i bezpieczeństwo

Compose uruchamia cztery usługi: web/api/db/redis. DB i Redis nie publikują portów hosta. UI/API są związane z 127.0.0.1. Dane PostgreSQL mają nazwany wolumen; nie usuwać wolumenu bez świadomej decyzji. Hasło Compose pochodzi z ignorowanego lokalnego `.env`, generowanego przez `scripts/configure_dev.py`; nie ma hasła domyślnego w repo. Dla istniejącego wolumenu zachowuje się dotychczasowe hasło. TLS i zabezpieczenia produkcyjne pozostają wymagane przed realnymi materiałami.

Docelowa ścieżka: walidacja -> szyfrowanie oryginału przed zapisem -> kolejka -> lokalne adaptery -> wynik IN_REVIEW -> korekta/nowa wersja -> APPROVED -> EXPORTED. Każda awaria blokuje publikację. Odzyskiwanie: RBAC + ponowne MFA + uzasadnienie + audyt. Te operacje są poza S1 i nie są symulowane otwartym dostępem do plików.

Domyślna retencja 86400 s, walidowany zakres 5..604800 s. Nie ma jeszcze schedulera kasowania. Model AuditEvent jest fundamentem, nie wdrożonym mechanizmem niezaprzeczalnego audytu. Brak pomiarów recall, WER, przepustowości i live 15 s.

## Integracja i review

Każdy sprint kończy wspólna integracja trzech obszarów oraz code review drugiej osoby. W S1 automatyczne testy i przegląd integracyjny agentów dokumentujemy jako wykonane technicznie; review Mikołaja/Jacoba/Macieja musi zostać potwierdzone przez zespół. S2: najpierw auth/szyfrowanie i kontrakt importu; pliki przed live.
