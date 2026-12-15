# RW-CRITICAL-01. Blokery demonstracji Sprintu 4

## Zgłoszenie i stan UAT

15 grudnia 2026 r. sprawdzono działające `reporterswatch-uat-test`, port 18081, konto `test`. API i worker raportowały wersję pakietów 0.4.0, ale działały z różnych obrazów. API i frontend uruchomiono około 13:59 CET, a worker po RW-AI-01 około 20:59 CET. Frontend serwował `index-CNCCd6bI.js`. Zaobserwowane różnice odzwierciedlały wcześniejszą aktualizację samego workera. Problem podglądu odtworzono w jego generatorze po stronie API.

Spośród dwóch najnowszych importów dokładny zakres 3,392–28,385 s należał do filmu H.264/AAC o długości kontenera 28,432 s, w wersji 1 i stanie `IN_REVIEW`. Najnowszy krótszy klip miał zakres 2,960–17,553 s. Oryginał zgłoszonego filmu i draft były dostępne. Autentyczność obu sprawdzono przy odszyfrowaniu, w granicach retencji. Prywatne dane wideo i audio przetwarzano wyłącznie w zweryfikowanym tmpfs lub pamięci przeglądarki na tym komputerze. Do raportu trafiają tylko statystyki. Korekty i eksporty weryfikowano na osobnych syntetycznych zadaniach.

## Pełna maska i poprawka przy krawędzi

Na 3,392 s YuNet stracił drugi track po wyjściu twarzy ku górnej krawędzi. W pełnym wejściu jej wynik spadł z 0,68 do 0,54. Na części kolejnych klatek wciąż widać było lokalne, słabsze propozycje tego obszaru. Pierwsza twarz była nadal wykrywana. Brak drugiej wiarygodnej detekcji uruchomił maskę, a o 5,184 s wygasło okno 1,8 s, przez co zabezpieczenie obejmowało resztę nagrania. OCR zwrócił 0 regionów PII i nie aktywował pełnej maski. Przebieg FACE odtworzył dokładnie te same przedziały co FACE+TEXT.

Istniejący YuNet dostarcza słabsze propozycje wyłącznie jako dowód dla już śledzonej twarzy przy krawędzi. Próg 0,60 dla zwykłej detekcji i 0,80 dla zwykłego odzyskania tracku pozostają wymagane. Wyjście musi potwierdzić co najmniej trzy pomiary spójnego przepływu optycznego w kierunku tej samej krawędzi, zmniejszenie widocznego fragmentu i 500 ms bez dalszej zgodnej obserwacji. Konkurencyjna obserwacja wstrzymuje potwierdzenie do czasu uzyskania kolejnego zgodnego ruchu. Powstała nieedytowalna maska całego zaobserwowanego korytarza wyjścia z marginesem. Wymagana jest też inna widoczna twarz. Niepotwierdzona utrata od 17,808 s nadal utrzymuje pełną ochronę.

| Próba na oryginale | Przed | Po |
|---|---:|---:|
| FACE, pełne maski w raporcie | 747/850 (87,9%) | 343/850 (40,4%) |
| TEXT, pełne maski | 0/850 | 0/850 |
| FACE+TEXT, pełne maski w raporcie | 747/850 (87,9%) | 343/850 (40,4%) |
| Przedziały FACE / FACE+TEXT | 3,392–28,385 s | 3,392–4,128 s i 17,808–28,385 s |
| FACE, piksele w wewnętrznych obszarach detekcji | 1245/1245 regionów zakrytych, w tym 207 poza pełną maską | 1245/1245 regionów zakrytych, w tym 644 poza pełną maską |

Trzy osobne fizyczne przebiegi FACE, TEXT i FACE+TEXT osiągnęły `IN_REVIEW`. Dekodowanie FACE oraz FACE+TEXT wykazało zmianę 746→342 klatek z maksimum luminancji ≤3 i powrót widoczności w 404 klatkach. Licznik masek pochodzi z osi PTS i obejmuje także jedną klatkę przekraczającą próg luminancji. YuNet nadal nie zgłaszał twarzy w 25 klatkach. Nagranie nie ma niezależnych oznaczeń wszystkich osób ani tekstu, więc ocena pikseli dotyczy wykrytych obszarów.

## Chroniony podgląd

Zalogowanie `test` i bezpośredni POST chronionego podglądu na zakresie 3,392–28,385 s zwróciły HTTP 503 z komunikatem „Materiał jest chwilowo niedostępny”. Ta sama odpowiedź wystąpiła na dwóch innych próbach z tego konta. Odczyt i uwierzytelnienie zaszyfrowanego oryginału, autoryzacja oraz bufor tmpfs przeszły. Po bezpośrednim uruchomieniu polecenia z wdrożonego API FFmpeg zakończył kodem 234 i błędem przekazania klatki do enkodera. Materiał jest VFR. Domyślna podstawa czasu kodera zbyt zgrubnie reprezentowała odstępy. Jawne `-enc_time_base 1:90000` usunęło błąd na tym samym wejściu przy pozostałych parametrach bez zmian. Chroniony endpoint z poprawką zwrócił HTTP 200 na oryginalnym przedziale. W odpowiedzi było 747 klatek z rosnącymi PTS, nagłówek potwierdzenia, `private, no-store` i sam obraz. Sprawdzono rzeczywistą trasę na tymczasowym serwerze nasłuchującym wyłącznie wewnątrz kontenera API, z rzeczywistą bazą, kluczem i magazynem.

## Audio i testy

Zgłoszony draft zawiera AAC. Dekodowanie zwróciło 455 680 próbek PCM. RMS w sześciu kolejnych częściach wyniósł około 658, 2,5, 83, 489, 362 i 189 jednostek PCM16. Oryginał miał równie cichy drugi przedział. W Edge draft odtwarzał dźwięk, dekoder audio zwracał dane, a suwak zmieniał głośność od 0 do 1. RMS dekodowania w przeglądarce wyniósł 0,01147 w skali znormalizowanej. Brak dźwięku dotyczy chronionego klipu z oryginału, który udostępnia wyłącznie obraz. Edytor oznacza ten tryb przy odtwarzaczu i wyłącza wtedy suwak.

- Celowana regresja obejmowała `test_rw_ai01`, `test_rw04_tracking`, `test_rw02_timeline`, `test_real_face_tracking`, `test_real_local_models`, `test_rw01`, `test_uat` i `test_editor_batch` w kontenerze bez sieci. Pierwsze uruchomienie dało 50 PASS i 1 niepowodzenie nowej asercji. Przedział testowy kończył się po kolejnej klatce, mimo oczekiwania pięciu klatek. Po ustawieniu końca przed jej PTS nowy test przeszedł z pięcioma klatkami, w tym parą PTS oddaloną o 2,5 ms. Testy rzeczywistych modeli potwierdziły zmianę tonu z 438–443 Hz na 518–528 Hz, zaciszenie oznaczonego PII do RMS <10 PCM16 i synchronizację w MP4.
- Trzy końcowe testy E2E w izolowanym Compose przeszły. Edge odtwarzał MP4/AAC i MP3 po VOICE, ze zmianą głośności od 0 do 1. Na syntetycznym VFR/AAC wykonano kilka zwykłych korekt, zastąpienie jednej maski pełnokadrowej i usunięcie drugiej. Jedno żądanie utworzyło wersję 2, a pobranie starszej lub niezaakceptowanej wersji było zablokowane. Weryfikacja pikseli potwierdziła 7 klatek z zastąpieniem, 8 z usunięciem i 21 nadal w pełni chronionych. Wszystkie 66 PTS się zgadzały. Zdekodowany sygnał AAC był identyczny przed korektą, po regeneracji i po eksporcie, z tonem 440 Hz i RMS 2878,64 PCM16.
- Po aktualizacji API i frontendu istniejącego UAT rzeczywisty Edge otworzył ten sam zakres przez nginx i załadował pełny klip w edytorze. Przycisk usunięcia utworzył lokalny plan korekty. Wersja zadania użytkownika pozostała 1. Przeglądarka pobiera odpowiedź przed odtworzeniem. Cały test z logowaniem, odtwarzaniem draftu i podglądem trwał 23,6 s.
- Po korekcie obrazu w osobnym syntetycznym MP4 z włączonym VOICE nowa wersja zachowała identyczne 176 128 próbek PCM i przekształcony ton 524 Hz. Eksport przed akceptacją zwrócił 409, a po akceptacji był bajtowo zgodny z draftem wersji 2.
- `ruff check`, ESLint i kontrola Prettier zmienionych plików przeszły. Szczegóły lokalne znajdują się w ignorowanym `tmp/rw-critical`: `regression.log`, `vfr-regression.log`, `e2e-final.log`, `actual-preview-verified.log`, `actual-original-render.log`, `compose-pixels.json` i `compose-audio.json`.

## Aktualizacja UAT

Zaktualizowano działające API, worker i frontend. Zgłoszone zadanie pozostało w wersji 1 i stanie `IN_REVIEW`. PostgreSQL, Redis i magazyn zachowały istniejące wolumeny.

W PowerShell, z katalogu repozytorium i przy dotychczasowym pliku konfiguracji:

```powershell
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml up -d --build --no-deps --force-recreate --wait api worker web
```

Otwórz ponownie istniejące zadanie, aby skorzystać z naprawionego podglądu. Zaimportuj oryginał ponownie, żeby obliczyć automatyczne maski nowym workerem. Jeżeli materiał wygasł, zaimportuj ponownie plik źródłowy dostępny lokalnie i otwórz nowy draft. Do dalszej diagnostyki wystarczą identyfikator zadania, wybrane cechy, zakres PTS i status żądania podglądu.

## Kontynuacja. Utrata o 17,808 s i blokady edytora

Ponownie sprawdzono istniejący oryginał 850-klatkowego filmu w tmpfs kontenera UAT. O 17,808 s wynik YuNet dla lewej twarzy spadł z 0,86 do 0,43. Wynik poniżej 0,60 nie utworzył detekcji głównej. O 18,176 s nastąpiło podobne zniknięcie prawej twarzy. Przy powrocie detekcji prostokąty wciąż wskazywały te same miejsca, ale porównanie z jednym ostatnim widokiem odrzucało zmianę wyglądu. Powstawały konkurencyjne tracki. Dodatkowa detekcja o 20,800 s przesuwała się wewnątrz obrazu. Jej przejścia przez krawędź nie dało się potwierdzić.

Tracker używa ograniczonej historii widoków z potwierdzonych klatek. Odzyskanie nadal wymaga zgodności położenia i wyglądu oraz dwóch kolejnych dopasowań. Zapasowa próba YuNet używa dopełnionego, lokalnego wycinka przy krawędzi. W istniejącym chronionym korytarzu sąsiadujące obserwacje nie tworzą kolejnego tracku, dopóki oczekuje on na rozstrzygnięcie i pozostaje pod maską. Przy niepewności po potwierdzonym wyjściu dodatkowy wariant zachowuje tylko zgodne bloki skopiowane z poprzedniej automatycznie zamaskowanej klatki. Zmienione obszary pozostają czarne. Zachowane tło jest oznaczone w osi czasu jako zastępcze, a zakres nadal wymaga autoryzacji przed ręczną zmianą ochrony.

Na tym samym filmie liczba pełnych masek systemowych spadła z 343/850 (40,4%) do 316/850 (37,2%). Fizyczny test luminancji dał 342→315 całkowicie czarnych klatek. W 27 klatkach użyto oznaczonego tła zastępczego. Wszystkie 1245 sprawdzonych obszarów detekcji nadal miały zakryte piksele, a liczba regionów zakrytych poza całkowicie czarną klatką wzrosła z 644 do 655. Profil nadal chroni cały kadr po 18,800 s, bo powrót lokalnych dopasowań nie rozstrzyga wszystkich późniejszych luk, a dodatkowy obiekt z 20,800 s nie ma potwierdzonego wyjścia.

Pełna nakładka jest rysowana pod zwykłymi maskami. Wybór maski nie zatrzymuje odtwarzania. Zatrzymuje je rozpoczęcie przeciągania lub skalowania, żeby ustalić klatkę korekty. Zaznaczanie i przewijanie osi czasu pozostają dostępne przy ładowaniu podglądu. Edytor ponownie otwiera ważny klip w ramach tej samej sesji i pozwala użyć tej samej autoryzacji dla kolejnej rozłącznej decyzji objętej klipem. Przed zapisem wskazuje nieobejrzany lub wygasły zakres. Zachowano MFA przy uzyskiwaniu dostępu w standardowym profilu, limit zakresu i czasu dostępu, potwierdzenie wszystkich zmian ochrony z uzasadnieniem oraz blokadę eksportu przed akceptacją nowej wersji.

W regresji przeszło 29 testów backendu i przetwarzania oraz 21 testów komponentów. Osobny scenariusz E2E Compose w Edge powrócił do ważnego klipu bez żądania API i zaplanował kolejną rozłączną decyzję w już autoryzowanym zakresie. Następnie jeden zbiorczy zapis z potwierdzeniem i uzasadnieniem utworzył wersję 2, po jednym przeliczeniu. Bez akceptacji eksport odrzucał oba żądane numery wersji. Kontrola eksportu potwierdziła 66 zgodnych PTS i 21 wciąż w pełni chronionych klatek poza ręcznymi decyzjami. Logi i pomiary zapisano lokalnie w `tmp/rw-critical-followup`.

Zaktualizowano worker i frontend istniejącego UAT. Endpoint gotowości zwrócił `ok`, a oryginalne zadanie pozostało w wersji 1 i w stanie `IN_REVIEW`. Ponowny import oblicza nowe maski. Aktualizację tych dwóch usług można powtórzyć poleceniem:

```powershell
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml up -d --build --no-deps --force-recreate --wait worker web
```
