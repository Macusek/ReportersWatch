# media_core v0.4

Niezależny pakiet Python >=3.12. `pip install -e "./media_core[dev]"`.
Wymagane lokalne FFmpeg **i FFprobe** (np. pakiet systemowy `ffmpeg` w Debianie).
Binaria muszą być na PATH lub w `RW_FFMPEG` / `RW_FFPROBE`.

```
python demo_data/generate.py
python demo_data/generate_face.py
python -m media_core probe demo_data/synthetic.mp4
python -m media_core probe demo_data/synthetic.mov
python -m media_core probe demo_data/synthetic.mp3
python -m media_core validate demo_data/synthetic.mp4
python -m media_core validate demo_data/synthetic.mov
python -m media_core validate demo_data/synthetic.mp3
python -m media_core detect demo_data/synthetic-face.png --overlay reports/sprint-02/artifacts/haar-baseline.png --synthetic-fixture
python -m media_core preview demo_data/synthetic.mp4 reports/sprint-01/artifacts/frame.png --synthetic-fixture
python -m media_core preview demo_data/synthetic.mp3 reports/sprint-01/artifacts/audio.wav --synthetic-fixture
pytest media_core/tests
```

`probe` pozostaje diagnostycznym podsumowaniem pierwszej ścieżki audio/wideo.
Import serwerowy musi używać **`validate_file(Path, original_filename)`**:
sprawdza dozwolone rozszerzenie, sygnaturę i rzeczywisty kontener, wszystkie
ścieżki (H.264/HEVC 720p-4K i AAC albo samodzielny MP3), długość kontenera
oraz każdą dostępną długość ścieżki (maks. 30 min). Następnie FFmpeg dekoduje
początkowe **0,5 s wszystkich ścieżek audio/wideo**, do wyjścia null; brak
wyjścia lub błąd dekodowania odrzuca plik. Nie jest to pełne skanowanie
integralności 30-minutowego nagrania; późniejsze awarie muszą blokować pipeline.

Jawne ograniczenia prototypu: maks. 8 ścieżek; napisy, data/timecode i okładki
MP3 są odrzucane. Sygnatura MP4 wymaga początkowego `ftyp` z listy marek
isom/iso2/iso4/iso5/iso6/mp41/mp42/avc1/hvc1/hev1; MOV akceptuje `qt  `
albo klasyczne początkowe atomy moov/mdat/wide/free. Nie wszystkie warianty
ISO BMFF są obsługiwane. Gdy FFprobe nie podaje długości konkretnej ścieżki,
sprawdzana pozostaje długość kontenera; to nie zastępuje walidacji całego filmu.
Wysyłana nazwa nie trafia do subprocess ani JSON, źródło może mieć anonimową
nazwę staging. Moduł nie kopiuje oryginału na dysk i nie zapisuje klatek w
walidacji. API odpowiada za pamięć/tmpfs, szyfrowanie i sprzątanie.

Timeout każdego wywołania wynosi 15 s;
protokoły wejścia są ograniczone do lokalnego `file`, bez HTTP/RTSP/playlist sieciowych.
Nie wypisujemy stderr FFmpeg (może zawierać ścieżki lub treści).

`MediaProcessor`, `ReporterMatcher`, `Detector`, `AudioAnalyzer` są protokołami
wymiennych adapterów. Czasy w ms, bbox w pikselach. Payload klatki/PCM nie jest
serializowany do JSON. `DemoMediaProcessor` zawsze zwraca `SAFE_BLOCKED`, bez
ścieżki wyniku. `HaarFaceDetector` implementuje `Detector` przy użyciu lokalnej
kaskady frontalface dołączonej do OpenCV. Nie pobiera wag. To rzeczywista
inferencja starszego baseline, bez rozpoznawania tożsamości i bez zapewnienia
wykrycia twarzy profilowych, małych, zasłoniętych czy w ruchu. `confidence=0`
jest konserwatywnym **niekalibrowanym sentinelem**, nie prawdopodobieństwem.
Nie wolno na tej podstawie wyłączać reportera z masek ani zatwierdzać wyniku.
`UnavailablePlateDetector` i `UnavailableOCRAdapter` jawnie zgłaszają brak
modelu, zamiast zwracać pustą listę i sugerować poprawne przetworzenie.

Na oryginalnym geometrycznym fixture twarzy rzeczywisty Haar zwrócił **0
detekcji** (artefakt sprintu 2). To pokazuje ograniczenie; nie ukrywamy tego
mockiem. Nakładka CLI to oznaczony podgląd diagnostyczny, bez anonimizacji.
Nie zaimplementowano pełnej detekcji tablic/OCR ani ASR. Sprint 3 dodaje
baseline IoU i rzeczywisty draft offline opisany poniżej.
Nie zmierzono recall, WER, re-identyfikacji ani latencji live.

FFmpeg ma warianty licencji zależne od konfiguracji; build z libx264 jest GPL.
Przed dystrybucją trzeba sprawdzić konkretny build i obowiązki kodeków.
OpenCV headless 4.12.0.88 i NumPy 2.2.6 są przypięte dla odtwarzalności.
Lista źródeł/licencji znajduje się w `THIRD_PARTY.md`.

## Sprint 3: rzeczywisty draft offline, nadal bez publikacji

`media_core.pipeline.OfflineMediaProcessor().process(ProcessingRequest(...))`
tworzy MP4/H.264/AAC albo MP3 i zwraca `IN_REVIEW`, `output_path` oraz
`review:ReviewReport`. Worker podaje `output_dir` na zweryfikowanym tmpfs,
szyfruje odebrany wynik przed zapisem trwałym i sprząta cały katalog zadania.
Zwykły plik wejściowy również musi znajdować się na tmpfs. Sam pakiet nie
zarządza kluczami, sesją, kolejką, zatwierdzeniem ani eksportem.

Przepływ obrazu to strumieniowe dekodowanie PyAV/FFmpeg do BGR, adapter detekcji,
tracking, czarne maski i nowe kodowanie H.264. Worker Compose uruchamia
`YuNetFaceDetector` z ONNX pobranym i sprawdzonym podczas budowy. Tryb
biblioteczny przyjmuje go jawnie wraz ze ścieżką do modelu. Pełna maska chroni
każdą klatkę nierozstrzygniętego tracku. Lokalna maska wraca po dwóch
potwierdzeniach dla każdego utraconego tracku. Zasady dopasowania, dowody i
ograniczenia są w [RW-04](../docs/remediation/RW-04.md). CFR i VFR używają
rzeczywistych PTS i podstawy czasu. Po obrocie telefonu o wielokrotność 90°
przetwarzanie i współrzędne masek są odniesione do wyświetlanych pikseli.
Audio jest wyrównywane do wspólnego początku osi, z ciszą przed opóźnioną ścieżką.
Normalizujemy wyłącznie pierwszą ścieżkę wideo i pierwszą audio; pozostałe
są usuwane, nie są kopiowane bez przetworzenia do wyniku.

ASR, regex PII i transformacja PCM są oddzielnymi adapterami. Dla ustalonych
przedziałów regex email/numerów wyciszamy całe wypowiedzi z marginesem 80 ms.
Regex nie rozpoznaje wszystkich nazwisk/adresów ani literowanej mowy.
Pitch-shift około +3 półtonów używa asetrate/resample/atempo, kompensuje czas,
a następnie nakładana jest cisza. Nie gwarantuje odporności na ponowną
identyfikację. Niepewny mówca nie otrzymuje wyjątku reportera.

Kanoniczny `demo_data/offline-demo.mp4` to własny 3-sekundowy film syntetyczny
1280×720/6 FPS: geometryczna ruchoma twarz, testowy email i tony, **nie mowa**.
`offline-demo.json` przechowuje SHA256 zawartości oraz ręczne oznaczenia.
Fixture detekcji/OCR/ASR działa wyłącznie po dopasowaniu SHA256; nazwa pliku,
rozszerzenie ani wybór w UI nie uruchamiają tego trybu. `RW_OFFLINE_FIXTURE_DIR`
wskazuje zaufany katalog manifestu, w kontenerze `/app/demo_data`. Kanoniczny
film i manifest są kopiowane do obrazu; nie wolno generować ich ponownie w
Dockerfile. Samo odtworzenie generatora może zmienić bajty kodeka i SHA.

Compose konfiguruje Tesseract `pol+eng` i Faster-Whisper `base` CPU INT8
dla zwykłych plików. Tryb biblioteczny pozwala jawnie przekazać adaptery
`TesseractOCR()` i `FasterWhisperASR(model_directory)`. Funkcja ASR używa
lokalnego katalogu z plikami instalowanymi przez `scripts/install_whisper_base.py`.
Ograniczenia i odtwarzalne próby są w [RW-03](../docs/remediation/RW-03.md).
Brak wymaganego OCR/ASR skutkuje `SAFE_BLOCKED`, bez
draftu. W zdarzeniach i JSON nie ma surowych transkrypcji ani tekstu OCR.
Ręczne oznaczenia z fixture mają `is_placeholder=true`, `confidence=null` i jawne nazwy
adapterów. Transformacja maski/ciszy/pitch jest rzeczywista; to nie oznacza
automatycznej detekcji ani anonimizacji o potwierdzonej jakości.

Jawne budżety prototypu: 128 MiB szacowanego jednoczesnego zestawu BGR,
128 MiB skompresowanego wideo pośredniego, 64 MiB PCM na etap i ograniczony
raport zdarzeń. Limit raportu nie przerywa nakładania masek na kolejne klatki.
Procesy FFmpeg pipeline mają timeout 60 s każdy, probe/walidacja 15 s każdy.
Zgodny format nie gwarantuje zmieszczenia w limitach czasu i tmpfs.
Zweryfikowane profile opisuje [RW-02](../docs/remediation/RW-02.md).
Błędy usuwają
częściowy wynik i pliki pośrednie. Niezależny timeout zadania i tmpfs/cgroup
powinien zapewniać worker. Retencją i usuwaniem zaszyfrowanych draftów zajmuje
się backend, nie adapter.

Powtarzalny pokaz wyłącznie syntetyczny:

```
python -m media_core process demo_data/offline-demo.mp4 reports/sprint-03/artifacts --synthetic-fixture
```

Polecenie włącza jawny wyjątek zapisu na dysk **tylko dla SHA-zweryfikowanego
syntetycznego fixture**, dla artefaktów demonstracyjnych. Worker używa zwykłego
konstruktora bez tego wyjątku. Wynik to nowy `draft-UUID.mp4` oraz bezpieczny
JSON na stdout, bez ścieżek, tekstu OCR ani transkrypcji. Odtworzenie własnego
fixture (operacja deweloperska, nie build): `python demo_data/generate_offline.py`.

## Sprint 4: wersje, korekty i jawny reporter fixture

`ProcessingRequest` dodaje `version=1`, `reporter_profile_id=None` oraz
`mask_corrections: tuple[MaskCorrection,...]`. `MaskCorrection` ma `id`,
`event_id|null`, `kind=FACE|PLATE|TEXT`, `start_ms`, `end_ms` i `bbox`.
Prostokąt ręczny jest końcowym obszarem maski, bez kolejnego automatycznego
powiększenia. Automatyczne wykrycia nadal mają margines 16 px. Korekty są
stosowane do zdarzeń **przed** rysowaniem masek na klatkach oryginału, nie
na poprzednim drafcie. `event_id` zastępuje konkretne zdarzenie; `null` dodaje
nową maskę. Granice/czas, duplikaty i nieznany cel blokują przetwarzanie.
Maska przesunięta przez redaktora może jawnie odsłonić stary obszar; dlatego
backend musi unieważnić starą akceptację i wymagać nowej akceptacji wersji.
Nowy draft od wersji 2 ma nazwę `draft-UUID-v2.mp4`/`.mp3`. Zdarzenia korekt
mają `editor-manual-mask-correction` i stabilny identyfikator/track korekty.
Backend odpowiada za uprawnienia, zapis modelu korekt i bramkę eksportu.

Nowe kanoniczne `beta-demo.mp4`, `.mov`, `.mp3` mają osobne manifesty SHA256.
S3 `offline-demo` i jego hash pozostały bez zmian. Film beta ma dwie własne
geometryczne twarze oraz tony o etykietach REPORTER/OTHER/UNCERTAIN, **nie
prawdziwych mówców**. Jawny profil `demo-reporter` wraz z dopasowaniem SHA
umożliwia wyłącznie ręczny fixture override `FixtureReporterMatcher` i
przywrócenie próbek tonu reportera. Bez profilu, przy złym profilu lub dla
innej zawartości nie ma wyjątku reportera. Zwykła etykieta ASR `REPORTER`
również nie wystarcza: bez zaufanego fixture traktujemy ją jak UNCERTAIN.
Interfejs `ReporterMatcher` i zdjęć referencyjnych jest zachowany; wiarygodna
biometria nie jest zaimplementowana.

OTHER i UNCERTAIN przechodzą rzeczywisty pitch-shift. Nakładający się różni
mówcy są traktowani jako UNCERTAIN. Cisza PII jest nakładana po transformacji
oraz ewentualnym ręcznym wyjątku reportera, więc obejmuje również PII reportera.
Przedziały VOICE zależne od ręcznych etykiet fixture mają `is_placeholder=true`;
sam adapter DSP pitch-shift jest rzeczywisty. Review nie zawiera transkrypcji.

Weryfikacja beta rzeczywiście przetwarza MP4 i MOV do MP4/H.264/AAC oraz MP3
do MP3. Testy dopuszczają 150 ms różnicy kontenera wynikającej z ramkowania
kodeka audio, nie zmieniają limitu wejścia 30 minut. Pomiar tonów FFT, RMS
ciszy i pikseli maski znajduje się w `reports/sprint-04/artifacts/`; nie jest
miarą rozpoznawania tożsamości, recall ani WER. Wszystkie wcześniejsze budżety
i ograniczenia adaptera tablic pozostają.

Powtarzalny pokaz i artefakty beta w środowisku z `media_core[dev]`:

```
python reports/sprint-04/artifacts/measure-beta.py
```

Skrypt używa wyłącznie kanonicznych syntetycznych plików, jawnego profilu
placeholder i diagnostycznego wyjątku dyskowego. Tworzy rzeczywiste pliki
wynikowe, JSON kodeków/audio i PNG porównania maski v1/v2. Generator
`python demo_data/generate_beta.py` jest tylko narzędziem deweloperskim;
nie uruchamiać go w Dockerfile, kopiować film i manifesty razem.
