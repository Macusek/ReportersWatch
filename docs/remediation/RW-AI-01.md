# RW-AI-01. Detekcja i tracking przed pokazem Sprintu 4

## Diagnoza i zmiana

Przed zmianą `OfflineMediaProcessor._video` zapamiętywał pierwszą utratę tracku OCR przez `text_uncertain |= lost_text` w konfiguracji z YuNet. TEXT sam korzystał z równie trwałego stanu starszego trackera. Odsłonięcie tekstu po krótkim zasłonięciu nie przywracało obrazu, nawet przy ciągłej, poprawnej detekcji twarzy. Próba `latch` odtwarza to na rzeczywistym OCR. Test wykrył też różnice geometrii OCR po zmianie sąsiedniej treści: PSM 11 i PSM 7 obejmowały tę samą tablicę prostokątami o różnej wysokości. Zmiana prostokąta mogła utworzyć drugi track, blokujący późniejsze odzyskanie.

- `tracking.py` i `pipeline.py` oddzielają tracki twarzy, tekstu i tablic. Pełny kadr pozostaje chroniony, dopóki któregokolwiek wymagającego odzyskania tracku nie potwierdzą dwa kolejne jednoznaczne dopasowania kategorii, położenia i wyglądu w czasie PTS. Dla niższego wyniku OCR wymagane są mocny dowód zgodności pikseli w uprzednio zaufanym obszarze oraz zgodna geometria. Tekst nie zwalnia ochrony utraconej twarzy, a tablica nie może podmienić tracku tekstowego.
- `detectors.YuNetFaceDetector` zwiększa maksymalny bok wejścia z 960 do 1280 px przy progu detektora 0,60. Tracker wymaga wyniku ≥0,80 do odzyskiwania twarzy. Każda maska śledzonej twarzy pokrywa bieżący i poprzedni prostokąt wraz z marginesem. Po dwóch wiarygodnych obserwacjach ruchu na zewnątrz przy tej samej krawędzi i braku kolidującej detekcji przez ≥180 ms tracker może zakończyć track, zachowując nieedytowalną maskę przy tej krawędzi do końca filmu. Gdy nie ma niezależnej widocznej twarzy, nadal obowiązuje pełna ochrona. Wyjście nierozstrzygnięte, niejednoznaczne dopasowanie i wygaśnięcie okna 1,8 s pozostają chronione. Test odtworzył także utratę dwóch obiektów bez potwierdzenia wyjścia.
- `local_ocr.py` zachowuje pełną analizę Tesseract PL/EN na każdej unikatowej szarej klatce i sprawdza dodatkowo do pięciu wyprostowanych, powiększonych wierszy. Prostokąty są mapowane z powrotem do źródła. Dodano drukowane adresy w prostym polskim formacie, typową pomyłkę OCR w adresie e-mail oraz regułę czytelnych polskich tablic. W review tablice mają kategorię `PLATE`. Wybór Tekst aktywuje oba rodzaje maskowania. Odczytane ciągi nie trafiają do metadanych ani logów.
- Ścieżki PTS, chronionej ręcznej weryfikacji, wersjonowania, szyfrowania i obowiązkowej akceptacji korzystają z wcześniejszych mechanizmów. Błąd modelu lub dekodowania nadal blokuje utworzenie draftu. Brak adaptera badano osobno od niepewności powodującej zamaskowany draft.

## Modele

| Model | Wersja, licencja i suma SHA-256 | Wybór |
|---|---|---|
| YuNet | OpenCV 4.12.0.88, wagi `face_detection_yunet_2023mar.onnx`, MIT, `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`. | Pozostaje jedynym modelem twarzy w obrazie workera. Ok. 227 KiB wag. [OpenCV Zoo, przypięta rewizja](https://github.com/opencv/opencv_zoo/blob/47534e27c9851bb1128ccc0102f1145e27f23f98/models/face_detection_yunet/README.md), [licencja](https://github.com/opencv/opencv_zoo/blob/47534e27c9851bb1128ccc0102f1145e27f23f98/models/face_detection_yunet/LICENSE). |
| SCRFD 500M | `scrfd_500m.onnx`, rewizja mirrora `a5d1269`, `5e4447f50245bbd7966bd6c0fa52938c61474a04ec7def48753668a9d8b4ea3a`. Wagi InsightFace do badań niekomercyjnych. | Wyłącznie lokalny benchmark CPU, ONNX Runtime 1.32.0, pojedyncze wejście 640², próg 0,55. Na małych twarzach gorsze wyniki w tej konfiguracji. [Wagi z kontrolą sumy](https://huggingface.co/yakhyo/uniface-weights/blob/a5d1269/scrfd_500m.onnx), [zasady InsightFace](https://github.com/deepinsight/insightface/blob/master/README.md?plain=1). |
| Tesseract/Tessdata Fast | Debian `5.5.0-1+b1`, PL/EN `1:4.1.0-2`, Apache 2.0. `eng.traineddata`: `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`, `pol.traineddata`: `c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2`. | Zachowano jeden silnik lokalny. PP-OCRv5 mobilny ma lokalne modele łacińskie, ale do oceny wymaga osobnego runtime, wag i zbioru, zwłaszcza dla małego tekstu, odbić i perspektywy. [Pakiet Tesseract](https://packages.debian.org/trixie/tesseract-ocr), [modele PP-OCRv5](https://www.paddleocr.ai/main/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html). |

## Próby przed i po

Windows/Docker Desktop, Intel i5-12450HX, Linux CPU, `--cpus 3`, OpenCV 2 wątki, `OMP_THREAD_LIMIT=1`, bez sieci w procesie benchmarku, ten sam obraz bazowy dla obu wariantów. Przed zmianami użyto paczki z obrazu `rw-editor02-uat-worker:latest`; po zmianach podpięto aktualny `media_core/src`. Materiał 720p/10 fps, 1,6–6 s. Czas obejmuje inicjalizację adapterów i przetworzenie pliku. MiB to szczyt RSS procesu Python z bibliotekami natywnymi, bez sumowania procesów potomnych, bez DB i API. Po jednym wykonaniu każdej pary, zatem wyniki są orientacyjne.

Klipy syntetyczne oznaczono pozycją niezależną od wyjścia detektora. Film NASA oceniono na sześciu sekundach łagodnego skrętu głowy według prostokąta z RW-04. Dopasowanie detektora oznacza środek oznaczenia w bbox właściwej kategorii. Zakrycie sprawdzono na wyjściu H.264. ROI uznano za odsłonięte, gdy ponad 2% jego pikseli miało luma >16. Czarna klatka ma maksymalną luma ≤3. Pełny obraz również chroni ROI, ale nie jest liczony jako maska lokalna. Liczniki dotyczą obserwacji w klatkach. [Portret NASA](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut), [wywiad NASA w domenie publicznej](https://commons.wikimedia.org/wiki/File:Shuttle_Commander_Takes_Video_Questions_In_Space_-_POST_VIDEO_RESPONSE!.webm).

| Klip i liczba klatek | Pełne klatki przed → po | Dopasowane oznaczenia przed → po | Lokalne pokrycie przed → po | Czas [s] przed → po | Szczyt RSS [MiB] przed → po |
|---|---:|---|---|---:|---:|
| Prosta twarz (16) | 0→0 (0%→0%) | FACE 16→16/16 | FACE 16→16 | 0.95→1.36 | 165.5→199.5 |
| Twarz, tekst i tablica (22) | 0→2 (0%→9,1%) | FACE 22→22/22, TEXT 0→43/43, PLATE 0→22/22 | FACE 22→20, TEXT 0→40, PLATE 0→20 | 2.47→3.33 | 207.4→242.2 |
| Przerwa OCR (22) | 19→2 (86,4%→9,1%) | FACE 22→22/22, TEXT 21→21/21 | FACE 3→20, TEXT 3→20 | 2.47→2.62 | 208.1→245 |
| Tekst i tablica pod kątem (16) | 0→0 (0%→0%) | TEXT 0→16/16, PLATE 0→16/16 | TEXT 0→16, PLATE 0→16 | 1.3→0.91 | 155.2→161.4 |
| Tekst i tablica w ruchu (16) | 4→0 (25%→0%) | TEXT 4→32/32, PLATE 0→16/16 | TEXT 4→32, PLATE 0→16 | 1.36→2.07 | 160.4→166.3 |
| Małe i częściowo zasłonięte twarze (16) | 8→4 (50%→25%) | FACE 27→29/32 | FACE 16→24 | 1.05→1.22 | 165→196.7 |
| Dwie osoby, ruch i wyjście (24) | 6→7 (25%→29,2%) | FACE 37→37/37 | FACE 34→32 | 1.39→1.6 | 164.5→200.1 |
| Wywiad NASA (60) | 0→0 (0%→0%) | FACE 60→60/60 | FACE 60→60 | 2.83→4.56 | 168→202.9 |

Na wszystkich próbach YuNet łącznie odnotowano 5→3 przeoczonych oznaczeń twarzy, 0→0 nadmiarowych prostokątów twarzy i 0→0 odsłoniętych twarzy. Przy dwóch osobach, zasłonięciu i wyjściu z kadru pełnych klatek przybyło o jedną pomimo dopasowania wszystkich oznaczonych twarzy. W tekście odsłonięte oznaczenia spadły z 79 do 0, a w tablicach z 50 do 0. Nadmiarowe prostokąty OCR w tych próbach wyniosły 0→0. Zwiększenie wejścia YuNet podniosło RSS i czas w większości prób. FFmpeg zgłosił przedwczesny koniec lokalnego WebM NASA, ale w każdym wariancie zakodowano i oceniono pełne 60 klatek wybranego wycinka.

SCRFD 500M wykrył 12/32 małych/zasłoniętych twarzy i 36/37 w ruchu, wobec 27/32 i 37/37 dla starego YuNet. Miał 7 rzeczywiście odsłoniętych oznaczeń w klipie `small`, przy 0 dla obu konfiguracji YuNet. W prostym klipie i wywiadzie oba wykryły 16/16 i 60/60. SCRFD nie zgłosił nadmiarowych prostokątów w tych czterech próbach. Dla `small` potrzebował 0,83 s i 189,8 MiB. Porównanie dotyczy jednej lekkiej wersji i warunków powyżej.

## Weryfikacja

**Compose PASS.** Osobny projekt `rw-ai-01`, porty 18017/18097, nowe wolumeny. Zbudowano lokalne obrazy i uruchomiono pięć usług, następnie odtworzono workera z końcowym kodem. Autoryzowany import po zalogowaniu kontem UAT przeszedł przez DB, Redis i RQ. Cztery MP4 dały `IN_REVIEW` z oczekiwanymi kategoriami. Eksport zwrócił 409 przed akceptacją oraz 200 po niej, a pobrany plik był identyczny z autoryzowanym podglądem.

| Klip w Compose | Czas import → podgląd/eksport | Pokryte oznaczenia | Indeksy pełnych masek |
|---|---:|---:|---|
| Prosta twarz | 2,33 s | 16/16 | brak |
| Przerwa OCR | 3,97 s | 43/43 | 3, 4 |
| FACE+TEXT, w tym tablica | 4,52 s | 87/87 | 3, 4 |
| Tablica i tekst pod kątem | 1,80 s | 32/32 | brak |

- Skrypty [benchmark.py](evidence/rw-ai-01/benchmark.py) i [compose_smoke.py](evidence/rw-ai-01/compose_smoke.py) działają na publicznych i syntetycznych próbkach. Tabelę śledzi [zapis pomiarów](evidence/rw-ai-01/results.json). Pliki modelu eksperymentalnego, nagrania i prywatna konfiguracja UAT pozostają w ignorowanym `tmp/rw-ai`.
- Regresja celowana: `pytest -q -p no:cacheprovider --basetemp=/dev/shm/rwtests` na `media_core/tests/{test_rw_ai01,test_rw04_tracking,test_rw02_timeline,test_local_model_contracts,test_real_face_tracking,test_real_local_models}.py` i `backend/tests/{test_rw01,test_uat,test_editor_batch}.py`. Kontener testowy z `RW_TEST_REAL_MODELS=1`, lokalnymi wagami YuNet/Whisper, obrazem NASA i nagraniem. **54 PASS, 0 SKIP**, 143,32 s, jedno ostrzeżenie o deprecacji w OpenTelemetry. `ruff check` i `ruff format --check` zmienionych plików: PASS.
- Funkcjonalne testy API i pikseli oddzielono od mocków: kontrolowane detektory służą wyłącznie do testów granic recover, odrzuconych korekt i określonych luk. Asercji dotychczasowych testów nie zmieniano.

## Odbiór i UAT

Badane przypadki nie rozstrzygają jakości typowych nagrań terenowych. Drobne i zasłonięte twarze nadal mogą zostać pominięte przez model. Ciężka perspektywa, odblaski, noc, tablice wielowierszowe i napisy niepasujące do heurystyk nie mają potwierdzonego pokrycia. OCR rozpoznaje czytelny numer, więc reguła może objąć podobnie wyglądający kod i nie zabezpieczy samej nieczytelnej tablicy. Wiele danych osobowych w otwartym tekście, zwłaszcza nazwisk i adresów bez etykiet, nadal wymaga weryfikacji. Brakuje dowodu 97%/95% oraz testu oryginalnego filmu użytkownika. Przy niepewności pozostaje audytowana weryfikacja fragmentu przez redaktora.

Aktualizacja istniejącego UAT z katalogu repozytorium pozostawia API, magazyn, DB i sekrety w użyciu. Ponowny import testowanego nagrania uruchamia nową analizę.

```powershell
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml up -d --build --no-deps --force-recreate --wait worker
```
