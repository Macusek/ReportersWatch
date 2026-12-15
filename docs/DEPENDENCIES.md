# Zależności i licencje — inwentarz startowy

Sprint 03 dodaje RQ (BSD-2-Clause) i redis-py (MIT), przypięte w backend/pyproject.toml. JSONSerializer służy wyłącznie kolejce UUID. Worker używa istniejącego lokalnego Redis; nie dodano zewnętrznej chmury ani modeli pobieranych w runtime. Własny fixture offline-demo z manifestem ma CC0-1.0; jego detekcje/OCR/ASR są jawnie kontrolowanymi placeholderami.

Sprint 02 dodaje PyOTP (MIT) i cryptography (Apache-2.0/BSD-3-Clause) oraz OpenCV headless/NumPy. Scrypt pochodzi z Python hashlib/OpenSSL. Modele Haar dostarczane są lokalnie z OpenCV, bez pobierania wag w runtime; szczegółowe źródła i licencje w media_core/THIRD_PARTY.md. Bootstrap używa wyłącznie standardowej biblioteki Pythona. Pozostaje wymagany pełny audyt zależności przechodnich przed dystrybucją.

S1 nie zawiera modeli ML ani pobranych wag. Fixture są własnymi syntetycznymi wzorcami bez nagrań osób trzecich; ich opis/licencja znajduje się w demo_data/README.md.

| Warstwa | Zależności bezpośrednie | Deklarowane rodziny licencji upstream |
|---|---|---|
| API | FastAPI, SQLAlchemy, Alembic, Pydantic Settings | MIT |
| API runtime | Uvicorn | BSD-3-Clause |
| PostgreSQL driver | Psycopg 3 | LGPL-3.0; binary wheel obejmuje biblioteki o osobnych licencjach |
| Web | React, React DOM, Vite, TypeScript | MIT (React/Vite), Apache-2.0 (TypeScript) |
| Testy/lint | pytest, Ruff, Vitest, ESLint, Testing Library, Playwright | MIT, Apache-2.0 (Playwright) |
| Usługi | PostgreSQL, Redis 7, nginx | PostgreSQL License, BSD-3-Clause (Redis 7.2), BSD-2-Clause |
| Media | FFmpeg/FFprobe | LGPL/GPL zależnie od kompilacji i kodeków; sprawdzić `ffmpeg -buildconf` oraz dystrybucję przed redystrybucją |
| Media | [PyAV 19.0.2](https://pypi.org/project/av/19.0.2/) | BSD-3-Clause dla wiązań. Koła zawierają FFmpeg i biblioteki kodeków z osobnymi licencjami. |
| Detekcja twarzy | OpenCV YuNet `face_detection_yunet_2023mar.onnx` | MIT. Przypięta rewizja, checksum i pochodzenie w [RW-04](remediation/RW-04.md). |
| OCR | Tesseract 5.5.0 i [Tessdata Fast PL/EN](https://github.com/tesseract-ocr/tessdata_fast) | Apache-2.0, pakiety Debian opisane w [RW-03](remediation/RW-03.md). |
| ASR | [Faster-Whisper 1.2.1](https://pypi.org/project/faster-whisper/1.2.1/), [CTranslate2 4.7.1](https://pypi.org/project/ctranslate2/4.7.1/) i [Systran Whisper Base](https://huggingface.co/Systran/faster-whisper-base) | MIT, z osobnymi licencjami bibliotek przechodnich. |

To inwentarz informacyjny, nie pełny audyt NFW-24. Konkretne wersje Python są w pyproject, web w package-lock. Przed wydaniem wymagana pełna lista transitive dependencies, notices i analiza konkretnego obrazu/binariów. Obrazy bazowe mają tagi, nie przypięte digesty; pełna odtwarzalność supply chain pozostaje długiem technicznym. Pobieranie bibliotek podczas budowy nie oznacza przesyłania danych multimedialnych do chmury.
