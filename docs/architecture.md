# Architektura — fundament sprintu 01

```mermaid
flowchart LR
  browser[React / TypeScript] -->|/api nginx lub Vite proxy| api[FastAPI]
  api --> db[(PostgreSQL: metadane)]
  worker[Przyszły worker RQ] -.-> redis[(Redis)]
  worker -.-> media[media_core / wymienne adaptery]
  media --> ffmpeg[FFprobe / FFmpeg lokalnie]
```

Linie przerywane opisują integrację planowaną, jeszcze nieuruchomioną. Redis w Compose jest fundamentem kolejki, a nie dowodem przetwarzania. W S1 API nie importuje, nie zapisuje i nie publikuje mediów; `/jobs` jest jawną pustą odpowiedzią demo. `media_core` ma osobny CLI do diagnostyki wyłącznie syntetycznych przykładów. Techniczny preview nie przechodzi anonimizacji i nie może być użyty jako wynik publikacyjny.

Backend: Pydantic do konfiguracji i DTO, SQLAlchemy do modelu metadanych, Alembic do migracji. Pliki binarne pozostają poza DB. OpenAPI z aplikacji jest wersjonowany w `contracts/openapi.json`; CI musi wykrywać rozbieżność. Statusy i role mają jeden kontrakt. Typy UI powstają z OpenAPI. DB-check nie deklaruje gotowości, jeśli PostgreSQL nie odpowiada.

Media: modele klatek, detekcji, tracków i segmentów audio, protokoły MediaProcessor i ReporterMatcher, wymienny adapter FFprobe. Demo nie rozpoznaje tożsamości i nie zwraca oryginału jako bezpiecznego wyniku. Docelowe adaptery OCR/ASR/detekcji działają lokalnie i wymagają osobnych benchmarków.

Frontend: jawne wejście demonstracyjne, bez hasła/TOTP i bez sesji. Przejście do dashboardu pokazuje konstrukcję interfejsu, nie spełnia MFA. Widoczne stany ładowania, błędu i pustej listy. Brak aktywnych operacji multimedialnych.

## Środowisko i bezpieczeństwo

Compose uruchamia cztery usługi: web/api/db/redis. DB i Redis nie publikują portów hosta. UI/API są związane z 127.0.0.1. Dane PostgreSQL mają nazwany wolumen; nie usuwać wolumenu bez świadomej decyzji. Hasło Compose pochodzi z ignorowanego lokalnego `.env`, generowanego przez `scripts/configure_dev.py`; nie ma hasła domyślnego w repo. Dla istniejącego wolumenu zachowuje się dotychczasowe hasło. TLS i zabezpieczenia produkcyjne pozostają wymagane przed realnymi materiałami.

Docelowa ścieżka: walidacja -> szyfrowanie oryginału przed zapisem -> kolejka -> lokalne adaptery -> wynik IN_REVIEW -> korekta/nowa wersja -> APPROVED -> EXPORTED. Każda awaria blokuje publikację. Odzyskiwanie: RBAC + ponowne MFA + uzasadnienie + audyt. Te operacje są poza S1 i nie są symulowane otwartym dostępem do plików.

Domyślna retencja 86400 s, walidowany zakres 5..604800 s. Nie ma jeszcze schedulera kasowania. Model AuditEvent jest fundamentem, nie wdrożonym mechanizmem niezaprzeczalnego audytu. Brak pomiarów recall, WER, przepustowości i live 15 s.

## Integracja i review

Każdy sprint kończy wspólna integracja trzech obszarów oraz code review drugiej osoby. W S1 automatyczne testy i przegląd integracyjny agentów dokumentujemy jako wykonane technicznie; review Mikołaja/Jacoba/Macieja musi zostać potwierdzone przez zespół. S2: najpierw auth/szyfrowanie i kontrakt importu; pliki przed live.
