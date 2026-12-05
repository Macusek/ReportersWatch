# Przygotowanie publikacji GitHub — 2026-12-05

Cel użytkownika: wysłać całą aplikację do `https://github.com/Macusek/ReportersWatch`, bez nadpisywania istniejących zmian i bez sekretów.

- Przed integracją `git ls-remote` nie zwrócił żadnych referencji; publiczne metadane API wykazały puste repozytorium i domyślną gałąź main. Lokalnie nie było HEAD ani origin. Zastane pliki zachowano.
- Skonfigurowano wyłącznie lokalne user.name=Macusek i publiczny adres GitHub noreply oraz origin HTTPS. Nie zmieniano globalnego Git ani poświadczeń. Publikacja używa zwykłego push; brak force push i przepisywania historii.
- README zawiera zakres prototypu, wymagania, konfigurację i start. `.gitignore` wyklucza `.env` (również w podkatalogach), środowiska, zależności, dane lokalne, sekrety i typowe pliki kluczy. `.env.example` ma pustą wartość. `.gitattributes` stabilizuje końce linii i oznacza syntetyczne multimedia jako binarne.
- Usunięto domyślne hasło dev z Compose i domyślnego DSN API. `python scripts/configure_dev.py` generuje lokalny losowy sekret w ignorowanym `.env`, nie wyświetla go i nie nadpisuje istniejącego pliku. Dla zastanego lokalnego wolumenu zachowano dotychczasowe poświadczenie poza Git; nie zmieniano hasła ani zawartości bazy.
- Usunięto historyczne hasło demonstracyjne z raportów, zastępując je jawnym `<dev-password-redacted>`; znormalizowano końcowe białe znaki w logach. Wyników sprintu nie zmieniano. Historyczne ścieżki z lokalnym loginem systemowym i syntetyczne obrazy nie zawierają kluczy ani prawdziwych materiałów reporterskich.
- CI nie przechowuje hasła: jednostkowa integracja PostgreSQL używa jednorazowej bazy trust dostępnej na loopback wyłącznie izolowanego runnera. To nie jest konfiguracja wdrożeniowa. Job Compose generuje własny losowy `.env`.
- Sprawdzono indeks Git pod kątem tokenów GitHub/OpenAI, kluczy AWS, prywatnych kluczy i JWT oraz zabronionych ścieżek. Wartości testowe w testach to fikcyjne wejścia/fixture, nie poświadczenia użytkownika. Nie wysyła się `.env`, kluczy, venv, node_modules ani lokalnych binariów FFmpeg.

## Ponowiona walidacja przed publikacją

- Ruff check backend/media_core/demo_data/scripts: PASS.
- Ruff format --check: PASS, 23 pliki (początkowy brak formatowania nowego skryptu poprawiono).
- Backend pytest: 15 PASS, 1 SKIP (brak osobnej bazy PostgreSQL w tej sesji), 1 znane ostrzeżenie deprecacji httpx/TestClient. Historyczne 16 PASS z PostgreSQL pozostaje udokumentowane w raporcie sprintu.
- Frontend api:check, lint, test (6 PASS), build: PASS.
- Compose config --quiet: PASS z lokalnym ignorowanym `.env`.
- Generator sekretu: sprawdzono generowanie losowego hasła i zachowanie istniejącego `.env` w odizolowanym katalogu tymczasowym; bez wyświetlania wartości.

Nie ponawiano pomiarów ML/RTSP ani deklaracji jakości. Dotychczasowy raport i scenariusz demonstracji są w reports/sprint-01/. Stan zdalnego CI należy oceniać na GitHub Actions po publikacji, niezależnie od lokalnych wyników.
