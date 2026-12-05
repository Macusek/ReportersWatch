# Zależności i licencje — inwentarz startowy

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

To inwentarz informacyjny, nie pełny audyt NFW-24. Konkretne wersje Python są w pyproject, web w package-lock. Przed wydaniem wymagana pełna lista transitive dependencies, notices i analiza konkretnego obrazu/binariów. Obrazy bazowe mają tagi, nie przypięte digesty; pełna odtwarzalność supply chain pozostaje długiem technicznym. Pobieranie bibliotek podczas budowy nie oznacza przesyłania danych multimedialnych do chmury.
