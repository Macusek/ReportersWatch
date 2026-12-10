# media_core v0.3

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
Nie zmierzono recall, WER, re-identyfikacji, 4K ani latencji live.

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

Przepływ obrazu to rzeczywiste dekodowanie FFmpeg do BGR, adapter detekcji,
tracker IoU (próg 0,3), stała czarna maska z marginesem 16 px przyciętym do
klatki i nowe kodowanie H.264. Brak twarzy przy zwykłym baseline Haar lub
utrata ścieżki powodują konserwatywną pełną czarną klatkę, utrzymywaną do
końca draftu. To nie jest wiarygodne rozpoznawanie reportera. Dla obrazu
obsługujemy tylko CFR: niezgodne avg_frame_rate/r_frame_rate blokują wynik.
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

Dla zwykłych plików brak wymaganego OCR/ASR skutkuje `SAFE_BLOCKED`, bez
draftu. W zdarzeniach i JSON nie ma surowych transkrypcji ani tekstu OCR;
ręczne oznaczenia mają `is_placeholder=true`, `confidence=null` i jawne nazwy
adapterów. Transformacja maski/ciszy/pitch jest rzeczywista; to nie oznacza
automatycznej detekcji ani anonimizacji o potwierdzonej jakości.

Jawne budżety prototypu: maks. 240 klatek, 128 MiB surowego wideo na plik
(osobno decoded i masked), 64 MiB surowego audio na etap, 5000 zdarzeń,
maks. 60 FPS. Procesy FFmpeg pipeline mają timeout 60 s każdy, probe/walidacja
15 s każdy. Większy materiał może zostać bezpiecznie zablokowany mimo zgodnego
formatu wejścia; nie deklarujemy pełnego przetwarzania 30 min/4K. Błędy usuwają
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
