# RW-PERF-01 · Poprawki UAT, gotowość adapterów i wydajność

## Diagnoza

- Działający projekt `reporterswatch-uat-test` miał 12 logicznych CPU dostępnych dla kontenera, bez limitu cgroup CPU/RAM, aktywną flagę modeli, cztery pliki Whispera, 2 wątki ASR i działającą inicjalizację oraz bezpośrednią inferencję na PCM. W bazie nieudanego zadania widniał `ASR_ADAPTER_UNAVAILABLE`. Stary adapter używał tego samego kodu dla braku modelu, wyjątku w trakcie analizy i wykrycia języka spoza PL/EN. Na starym obrazie syntetyczna mowa hiszpańska odtworzyła identyczny kod mimo rzeczywistego załadowania modelu. Jest to potwierdzone odtworzenie mechanizmu. Dokładna przyczyna pierwotnej inferencji na pliku użytkownika wymaga ponownego testu tego pliku. Badanie inicjalizacji nie odczytywało prywatnej ścieżki audio.
- Najdroższa operacja to OCR. Zmieniona klatka uruchamiała proces Tesseract, ponownie ładowała modele językowe i przechodziła przez PNG. Nowy worker trzyma jeden uchwyt biblioteki Tesseract na zadanie i podaje bezpośrednio pełne klatki w skali szarości. Pomija ponowne rozpoznanie wyłącznie przy identycznym wejściu OCR. Klatki, ich PTS, rozdzielczość i konserwatywne maskowanie pozostają w procesie. OCR może nadal dominować na dłuższych dynamicznych nagraniach.
- Zwykłe logowanie konta `test` dopuszczało brak MFA, lecz podgląd, strumień klipu i rozstrzygnięcie sprawdzały MFA oddzielnie. Raport rzeczywistego zadania zawierał 9 chronionych klatek w 3.264–3.552 s oraz 418 klatek w jednym ciągłym przedziale 3.792–17.553 s. Widok weryfikacji korzysta teraz z projekcji zakresów PTS, osobno od zdarzeń klatkowych.

## Zachowanie po zmianie

- Uruchomienie workera sprawdza YuNet, języki Tesseract i inicjalizację oraz inferencję Whispera na nieszkodliwym sygnale PCM. Autoryzowany endpoint `GET /adapters` zwraca jedynie gotowość trzech funkcji i workera. Import waliduje strumienie i gotowość przed szyfrowaniem i kolejką. Worker sprawdza wybrane adaptery ponownie. ASR działa przed pętlą obrazu. Awaria inferencji daje `ASR_INFERENCE_FAILED`, brak gotowego modelu `ASR_ADAPTER_UNAVAILABLE`. Nierozpoznawalny język jest objęty wyciszeniem okna z oznaczeniem `uncertain-language-silence`. Profil PL/EN nie zmienił się.
- Edytor otwiera chroniony fragment przy odtwarzaczu. Przedziały dzieli zgodnie z PTS i limitem 30 s. Prostokąty można rysować, przerysowywać i edytować z klawiatury, z osobnymi przedziałami dla kolejnych położeń. Serwer odrzuca luki w pokryciu, jeśli są używane wyłącznie maski czasowe. Zmiana dotyczy tylko klatek leżących w całości w potwierdzonym przedziale. Zapis zwiększa wersję i unieważnia akceptację. Podgląd bez MFA jest dostępny wyłącznie na koncie EDITOR `test` w jawnym profilu UAT z bazą `reporterswatch_uat_test`, osobnymi wolumenami i konfiguracją oraz portami loopback. Pełne odzyskanie nadal wymaga MFA. Audyt rozróżnia UAT i MFA.
- Ekran pokazuje aktualny etap zgłoszony przez worker oraz czas etapu i zadania. CPU może wykonywać detekcję, tracking, OCR i lokalne kodowanie naprzemiennie w jednej pętli. UI pokazuje je razem. Dziennik JSON zawiera UUID, etap, adapter, czas i bezpieczny kod, bez surowych danych. Model pozostaje lokalny w obu profilach. Domyślna paczka wyklucza plik profilu UAT.

## Pomiar porównawczy

Sekwencyjne chłodne uruchomienia Linux/Docker Desktop, ograniczenie do 4 CPU na pomiar, tmpfs 512 MiB, 720p/12 FPS z syntetycznym ruchem i tym samym dźwiękiem. Przygotowanie próbki poza pomiarem. Czas obejmuje szyfrowanie wejścia i wyniku, odszyfrowanie, walidację, pracę modeli, FFmpeg/PyAV. RSS to maksimum głównego procesu, bez sumowania procesów jednoczesnych. Próby nie są pomiarem jakości AI ani profilu 30 minut/4K.

| Wejście | Cechy | Przed, s | Po, s | RSS przed → po, MiB |
|---|---|---:|---:|---:|
| 5 s | Twarz | 1,70 | 1,51 | 211 → 210 |
| 5 s | Tekst | 16,14 | 7,03 | 168 → 210 |
| 5 s | Głos | 2,86 | 3,71 | 470 → 461 |
| 5 s | Wszystkie | 19,21 | 11,35 | 508 → 504 |
| 20 s | Wszystkie | 70,67 | 32,28 | 510 → 508 |
| 60 s | Wszystkie | 207,86 | 106,10 | 680 → 620 |

Dla 60 s czas samego OCR spadł z 185,95 do 78,52 s. Detekcja twarzy zajęła 10,48 i 10,82 s, dekodowanie 0,91 i 0,90 s, okna ASR 6,42 i 10,56 s, inicjalizacja Whispera do 0,73 s, FFmpeg audio/mux do 0,54 s, operacje szyfrowania/odszyfrowania łącznie około 0,05 s. Różnica pomiędzy całym etapem obrazu a sumą dekodowania, detekcji i OCR obejmuje tracking, konwersje, maskowanie i enkoder. Krótkie zadanie tylko VOICE było wolniejsze. Próby obejmują zmianę domyślnej konfiguracji wątków z 2 do 4 dla ASR i ograniczenie OpenMP w workerze. Host ma RTX 3050, a worker działał bez przydziału GPU. [Skrypt](evidence/rw-perf-01/benchmark.py), [pomiar przed](evidence/rw-perf-01/benchmark-before.jsonl), [pomiar po](evidence/rw-perf-01/benchmark-after.jsonl).

## Weryfikacja

| Obszar | Wynik |
|---|---|
| Standard i UAT | **PASS.** W obu profilach MP4/AAC z VOICE, MP3 z VOICE i MP4 z FACE+TEXT+VOICE osiągnęły `IN_REVIEW` z prawdziwymi adapterami. W UAT oznaczony przedział PII miał RMS <10 PCM16, ton zmienił się z 440 na 518–528 Hz, zmiana przesunięcia A/V wyniosła 33,38 ms dla obu MP4. [Standard](evidence/rw-perf-01/accept-standard.json), [UAT](evidence/rw-perf-01/accept-uat.json), [sygnały i piksele](evidence/rw-perf-01/signals.json). |
| Diagnoza niedostępności | **PASS dla kontrolowanej próby.** Brak wag zgłoszony przed kolejką jako HTTP 503 `ASR_ADAPTER_UNAVAILABLE`. Stary kod odtworzony także przy sprawnym modelu i obcym języku. Ta sama próbka w aktualnym Compose UAT osiągnęła `IN_REVIEW` z jawnym wyciszeniem całego okna. Pomiar szczytu PCM po dekodowaniu dał 0. **BLOCKED dla oryginalnego nagrania użytkownika.** [Wczesna odmowa](evidence/rw-perf-01/accept-unavailable.json), [obcy język](evidence/rw-perf-01/unsupported-voice.json). |
| Uprawnienia i korekta | **PASS w rzeczywistym API.** Konto `test` odtworzyło 72 klatki klipu, zmieniło położenie maski w czasie i usunęło pełną maskę w osobnym podprzedziale. Analiza 432 klatek potwierdziła zachowanie ochrony poza tymi zakresami. Serwer odrzucił brak CSRF, brak potwierdzenia, lukę czasową i eksport bez akceptacji. Pełne odzyskanie bez TOTP i login z obcym Hostem zostały odrzucone. Standardowe MFA potwierdził Playwright. |
| Przebiegi przeglądarkowe, etapy i logi | **PASS.** Edge/Playwright wykonał dwie próby na osobnych projektach Compose. Standardowe konto z MFA odtworzyło klip i usunęło maskę. Konto UAT narysowało dwa prostokąty w różnych odcinkach i wyeksportowało ponownie zaakceptowaną wersję. Pierwsze oczekiwanie Playwright na etap w zajętej kolejce trwało za krótko. Powtórzenie z limitem oczekiwania testu 60 s przeszło, bez zmiany limitu aplikacji. Przetwarzanie (lokalnie: `evidence/rw-perf-01/przetwarzanie.png`), edytor (lokalnie: `evidence/rw-perf-01/edytor-maskowania.png`), logi (lokalnie: `evidence/rw-perf-01/worker.jsonl`), [audyt](evidence/rw-perf-01/audit-counts.txt). |
| Regresja celowana | **113 PASS** w Pythonie, w tym 1 próba RQ ponowiona z izolowanym Redisem po początkowym SKIP. **13 PASS** w próbach rzeczywistych modeli po poprawieniu ścieżek do YuNet i dokładnego legalnego klipu NASA wg SHA-256 z RW-04. **44 PASS** w Vitest, w tym 418 zdarzeń w jednym zakresie, VFR, podział powyżej 30 s i nienaruszona przerwa. **9 PASS** konfiguracji i pakowania. Dwie początkowe próby modeli wskazywały odpowiednio ścieżkę bez YuNet i inny klip NASA. Asercje zachowano. |

## Aktualizacja istniejącego UAT w PowerShell

```powershell
Set-Location '%USERPROFILE%\Documents\ChatGPT\ReportersWatch'
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml up -d --build --no-deps --force-recreate --wait api worker web
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml logs --tail 30 worker
```

Komendy zakładają działające DB/Redis i dotychczasowe sekrety w `tmp/uat-local/.env`. Uruchom je między zadaniami. Użyj tego samego pliku, jeżeli był zapisany w innym miejscu. Istniejące bazy, magazyn i kolejka pozostają w bieżącym projekcie. Otwórz `http://127.0.0.1:18081` i zaloguj się jako `test` / `test`. Nowy projekt testowy można utworzyć poleceniem `python scripts/configure_dev.py --directory tmp/uat-local`. Opcja tworzy katalogi, a ponowne uruchomienie zachowuje poprawne istniejące sekrety. W ustawieniach beta i odzyskiwaniu obowiązują zwykłe zasady MFA.
