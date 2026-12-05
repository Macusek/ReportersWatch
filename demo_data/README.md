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

Podglądy CLI są surowym **diagnostycznym dekodowaniem fixture**, nie anonimizacją
i nie są podłączone do API, UI, eksportu ani katalogu publikacji.
