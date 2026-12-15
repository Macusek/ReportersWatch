# Zależności i źródła baseline

- `opencv-python-headless==4.12.0.88`: binaria OpenCV bez GUI; kod OpenCV
  udostępniony na Apache-2.0, opakowanie opencv-python na MIT. Zachować pliki
  LICENSE/third-party notices zawarte w użytej paczce.
- `face_detection_yunet_2023mar.onnx`: model Shiqi Yu, MIT. Instalator
  `scripts/install_yunet.py` sprawdza model względem SHA-256 z przypiętego
  wskaźnika Git LFS i dostarcza licencję z tej samej rewizji do obrazu workera.
  [Informacje o modelu](https://github.com/opencv/opencv_zoo/blob/47534e27c9851bb1128ccc0102f1145e27f23f98/models/face_detection_yunet/README.md).
- `cv2.data.haarcascades/haarcascade_frontalface_default.xml`: lokalny model
  dołączony do paczki OpenCV. Autor: Rainer Lienhart. Jego nagłówek zawiera
  Intel License Agreement, Copyright (C) 2000 Intel Corporation, BSD-podobne
  warunki redystrybucji i zakaz wykorzystywania nazwy Intel do rekomendacji.
  Oryginalny nagłówek licencyjny jest zachowany w pliku dystrybuowanym przez
  OpenCV; nie kopiujemy zmodyfikowanych wag do repozytorium.
- `numpy==2.2.6`: BSD-3-Clause; zachować dołączone informacje o zależnościach
  binarnych (m.in. biblioteki numeryczne zależnie od platformy).
- Pydantic: MIT; pytest: MIT; Ruff: MIT. Szczegóły i pełne teksty licencji
  zawierają zainstalowane dystrybucje. Te biblioteki nie dostarczają jakości
  anonimizacji ani testów odporności na ponowną identyfikację.
- FFmpeg/FFprobe: zewnętrzne binaria systemowe; licencja zależy od konfiguracji.
  Lokalnie użyto FFmpeg 8.0.1 essentials build gyan.dev, pobranego w sprincie 1
  przez https://github.com/zackees/ffmpeg_bins/raw/main/v8.0/win32.zip.
  Build ma GPL/version3 i libx264. Binaria pozostają poza Git. Kontener używa
  pakietu dystrybucji Debian; wersję i warunki trzeba sprawdzić przed dystrybucją.
- `demo_data/generate.py`, `generate_face.py`, `generate_offline.py`, `generate_beta.py` oraz ich syntetyczne wyniki:
  oryginalne fixture zespołu, CC0-1.0. Nie zawierają prawdziwych danych osobowych.

To wykaz użytych elementów i obowiązków zachowania licencji, nie zatwierdzenie
prawne komercyjnego wdrożenia całego systemu lub patentów kodeków.
