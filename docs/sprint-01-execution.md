# Plan wykonawczy sprintu 01

Zapis przed implementacją modułów, 2026-11-25. Nie zastępuje istniejącego planu użytkownika.

1. Mikołaj: FastAPI, rzeczywisty check DB, walidowana konfiguracja, modele i migracja, konta wyłącznie dev, wersjonowany OpenAPI i test zgodności.
2. Jacob: niezależny media_core, modele klatek/detekcji/tracków/audio, MediaProcessor i ReporterMatcher, probe/preview przez FFmpeg, fixture syntetyczne i testy.
3. Maciej: dostępny shell React/TS, jawne demo logowania, pusty dashboard z loading/error, testy komponentów i smoke E2E, Dockerfile.
4. Integracja wspólna: root Compose web/api/db/redis, CI, README, przegląd interfejsów i bezpieczeństwa, raport oraz scenariusze wszystkich trzech osób. Przegląd agentów jest techniczną pomocą; nie przypisujemy go jako odbytego ludzkiego code review.

Kontrakt początkowy: `GET /health` i `/ready` -> status/api/db; `GET /jobs` -> items/total. API pod portem 8000, UI przez nginx `/api` lub proxy Vite. Lista zawsze demonstracyjnie pusta, brak sesji i dostępu do multimediów. OpenAPI jest źródłem typów API; pełny enum statusów musi być w jego components. MediaProcessor pozostaje niezależny od FastAPI i DB, demo zwraca SAFE_BLOCKED bez wyniku publikacyjnego.
