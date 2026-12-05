# media_core v0.1

Niezależny pakiet Python >=3.12. `pip install -e "./media_core[dev]"`.
Wymagane lokalne FFmpeg **i FFprobe** (np. pakiet systemowy `ffmpeg` w Debianie).
Binaria muszą być na PATH lub w `RW_FFMPEG` / `RW_FFPROBE`.

```
python demo_data/generate.py
python -m media_core probe demo_data/synthetic.mp4
python -m media_core probe demo_data/synthetic.mov
python -m media_core probe demo_data/synthetic.mp3
python -m media_core preview demo_data/synthetic.mp4 reports/sprint-01/artifacts/frame.png --synthetic-fixture
python -m media_core preview demo_data/synthetic.mp3 reports/sprint-01/artifacts/audio.wav --synthetic-fixture
pytest media_core/tests
```

FFprobe rozpoznaje rzeczywisty kontener/kodeki, nie rozszerzenie. Osobna walidacja
profilu sprawdza limit 30 minut, 720p-4K, H.264/H.265 i AAC lub samodzielny MP3.
Probe jest narzędziem lokalnym, nie endpointem uploadu. Timeout wynosi 15 s;
protokoły wejścia są ograniczone do lokalnego `file`, bez HTTP/RTSP/playlist sieciowych.
Nie wypisujemy stderr FFmpeg (może zawierać ścieżki lub treści).

`MediaProcessor`, `ReporterMatcher`, `Detector`, `AudioAnalyzer` są protokołami
wymiennych adapterów. Czasy w ms, bbox w pikselach. Payload klatki/PCM nie jest
serializowany do JSON. `DemoMediaProcessor` zawsze zwraca `SAFE_BLOCKED`, bez
ścieżki wyniku. Nie zaimplementowano ML, OCR, ASR, trackingu ani anonimizacji.
Nie zmierzono recall, WER, re-identyfikacji, 4K ani latencji live.

FFmpeg ma warianty licencji zależne od konfiguracji; build z libx264 jest GPL.
Przed dystrybucją trzeba sprawdzić konkretny build i obowiązki kodeków.
