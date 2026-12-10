# Wyłącznie syntetyczne fixture

`generate.py` tworzy 2 s planszy testowej 1280×720/10 FPS w MP4 i MOV
(H.264/AAC), MP3 oraz `reporter_voice_reference.wav`: 1 s sinusoidy 440 Hz,
mono PCM16/16 kHz. Wszystkie pliki są wygenerowane lokalnie; autorzy projektu
udostępniają generator i wygenerowane fixture na CC0-1.0.
Źródło: matematyczna sinusoida i generator `testsrc2` FFmpeg; brak cudzych nagrań.

WAV jest **niebiometrycznym placeholderem technicznym**. Nie zawiera głosu ani
tożsamości reportera. `REPORTER` to etykieta kontraktu, nie wynik wiarygodnego
rozpoznawania. Niepewny matcher zawsze zwraca `UNCERTAIN`.

Generowanie: `python demo_data/generate.py` (wymaga FFmpeg z libx264, AAC,
libmp3lame). `RW_FFMPEG` i `RW_FFPROBE` mogą wskazywać lokalne binaria.
Nie pobiera modeli i nie wysyła mediów do sieci.

Sprint 2: `python demo_data/generate_face.py` tworzy `synthetic-face.png`,
oryginalny geometryczny rysunek twarzy 640×480, również CC0-1.0. Źródłem jest
wyłącznie kod generatora (elipsy, linie i okręgi), bez zdjęć osób. Ta ilustracja
nie jest referencją biometryczną ani zbiorem do pomiaru recall. Rzeczywista
lokalna kaskada Haar zwróciła na niej 0 detekcji; to jawny wynik baseline.
Testy tworzą też chwilowe syntetyczne filmy 320×240, 40-minutową oś czasu z
rzadkimi klatkami oraz MOV z dodatkową niedozwoloną ścieżką PCM. Są to
negatywne fixture walidacji, nie materiały anonimizowane.

Podglądy CLI są surowym **diagnostycznym dekodowaniem fixture**, nie anonimizacją
i nie są podłączone do API, UI, eksportu ani katalogu publikacji.

Sprint 3: `offline-demo.mp4` i `offline-demo.json` tworzy osobny generator
`generate_offline.py`. Film 3 s, 1280×720, 6 FPS ma ruchomą geometryczną twarz,
napis `demo@example.invalid` oraz syntetyczne sinusoidy 440/660 Hz. Nie ma
prawdziwych osób, danych ani mowy. Generator i wynik są CC0-1.0, własne źródło.
Manifest zawiera SHA256 filmu, ręczne prostokąty i ręczny pseudotranskrypt z
czasami. To **placeholder ASR/OCR/detekcji, nie automatyczne rozpoznanie**.
Rzeczywista maska, tracker IoU, wyciszenie i pitch-shift działają na tych
oznaczeniach i dają wynik roboczy. Manifest jest zaufanym plikiem pakietowym;
nie przyjmujemy jego treści od użytkownika/API. Nowa nazwa nie zmienia trybu,
a zmiana bajtów filmu blokuje adaptery fixture. Nie regenerować kanonicznego
filmu/manifestu podczas budowy obrazu; kopiować oba razem z Git.
