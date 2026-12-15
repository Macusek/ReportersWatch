# Decyzje projektu — sprint 01

## Aktualizacja Sprint 04 (2026-12-13)

Beta v0.1 obejmuje lokalny cykl plikowy i jawne adaptery syntetyczne. Kontrakt API 0.4 zachowuje statusy S1 i dodaje korekty, akceptację, eksport, odzyskanie oraz politykę retencji; szczegóły w sprint-04-plan.md. Korekta zawiera pełny zestaw ręcznych masek, odnosi się do bieżącej wersji i ponownie przelicza zaszyfrowany oryginał. Unieważnia wcześniejszą akceptację. Eksport dotyczy dokładnie zatwierdzonej wersji; ponowne pobranie nie omija tej kontroli.

Każda rola może odzyskać oryginał po nowym, niezużytym TOTP i uzasadnieniu. EDITOR wyłącznie swój; ADMIN oraz ORIGINAL_RECOVERY wszystkie. ORIGINAL_RECOVERY nie otrzymuje praw edytora. Audyt zapisuje aktora, zadanie, wynik i HMAC-SHA256 uzasadnienia zamiast jego treści (uzasadnienie może zawierać dane osobowe); nie umożliwia odtworzenia treści uzasadnienia. To jawna decyzja minimalizacji danych, wymagająca uzgodnienia z klientem przed produkcją.

Retencja domyślnie 86400 s, ADMIN 5..604800 s dla nowych importów; korekty zachowują pierwotny termin. Lokalny scheduler usuwa wygasłe szyfrogramy i audytuje niepowodzenia; bramka czasu blokuje dostęp niezależnie od schedulera. Kontrola wersji/akceptacji ogranicza również pobieranie. Produkcyjny audyt niezmienialny, TLS, rotacja kluczy i rekonsyliacja po utracie hosta pozostają poza betą.

Profil reportera może wyłączyć z maskowania wyłącznie jawnie zaufane adnotacje własnego fixture plus wybór profilu. Sama etykieta REPORTER z adaptera ani nazwa pliku nie dowodzą tożsamości. Niepewny mówca jest traktowany konserwatywnie. Fixture/manual override nie są biometrią; syntetyczne tony nie mierzą jakości mowy. Żadne cele recall/WER/4K/live nie są zadeklarowane jako osiągnięte.

Compose zachowuje nazwę istniejącego projektu i wolumeny. Opcjonalne porty RW_WEB_PORT/RW_API_PORT oraz RW_DEV_SECRETS_DIR umożliwiają test na osobnym projekcie i pustych wolumenach bez nadpisania dotychczasowych danych. Kod jest wykonywany lokalnie; dokumenty źródłowe są danymi, a zakres/autoryzacja pochodzą z poleceń użytkownika.

## Aktualizacja Sprint 03 (2026-12-10)

S2 pozostaje niezacommitowane i jest zachowane. Dodajemy jeden worker RQ na istniejącym Redis i trwałe stany/historię NEW→VALIDATING→QUEUED→PROCESSING→IN_REVIEW lub FAILED/SAFE_BLOCKED. Poprawny import nie udaje już gotowego wyniku. Draft ma osobny szyfrogram, dostęp wyłącznie po autoryzacji właściciela/ADMIN i w granicach retencji; GCM weryfikowane przed udostępnieniem plaintext. Nie ma funkcji akceptacji ani eksportu.

Pierwszy offline pipeline działa na własnym fixture rozpoznanym SHA256. Kontrolowane detekcje/OCR/ASR są oznaczone placeholderami; obraz i audio naprawdę podlegają maskowaniu, wyciszeniu i pitch-shiftowi. Niepewny mówca nie jest uznawany za reportera. Dla zwykłych materiałów brak wymaganego adaptera lub przekroczenie budżetu oznacza blokadę/awarię, nigdy przekazanie oryginału jako wyniku. Brak gwarancji jakości/re-identyfikacji.

UI ma odtwarzacz draftu, timeline i lokalne korekty masek. Lokalne zmiany nie zapisują się ani nie tworzą nowej wersji pliku; ten etap jest jawny i nie zastępuje przyszłego audytu/przeliczenia/akceptacji. Pozostają limity prototypu, niekompletna retencja/rotacja/TLS i brak RTSP. Szczegóły kontraktu: sprint-03-plan.md.

## Aktualizacja Sprint 02 (2026-12-09)

Sekcje poniżej opisują historyczny fundament S1. W S2 dodajemy lokalne hasło+TOTP, wygasające sesje cookie i serwerowy RBAC/CSRF. Publiczny `/jobs` zostaje zastąpiony chronioną listą własnych zadań (ADMIN widzi wszystkie). Import wymaga EDITOR/ADMIN; rola ORIGINAL_RECOVERY nadal docelowo ma prawo kontrolowanego odzyskania, lecz nie otrzymuje automatycznie prawa importu. Odzyskiwanie i eksport nie są jeszcze udostępnione.

Każdy przyjęty plik ma osobny UUID, zapisane cechy, profil demo, metadane FFprobe, checksum i expires_at. Prawidłowy import kończy się SAFE_BLOCKED: nie oznacza poprawnej anonimizacji ani akceptacji. Oryginał jest szyfrowany AES-256-GCM w trwałym magazynie; plaintext służący probe istnieje wyłącznie w ograniczonej pamięci/tmpfs. Windows bez zweryfikowanego RAM-backed bufora blokuje import; wspierany pokaz używa Linux w Docker Compose.

S2 ma jawne ograniczenia prototypu: pojedynczy import naraz, plik do 256 MiB oraz ograniczona liczba strumieni. To ograniczenia zasobowe demonstracji, nie zmiana docelowych 30 min/4K; wymagają dalszej pracy, zob. OPEN_QUESTIONS. W dev klucz pochodzi z env i lokalnego ignorowanego `.env`, oddzielonego od wolumenu danych; konta dev z prywatnego JSON, bez stałych haseł w kodzie. HTTP loopback nie stanowi wdrożenia produkcyjnego.

OpenCV Haar to pierwszy rzeczywisty baseline detekcji twarzy, nie rozpoznawanie tożsamości i nie kompletny pipeline. OCR/tablice pozostają jawnymi niewdrożonymi adapterami. Progi jakości, re-identyfikacja i opóźnienie live nadal niezmierzone.

Data: 2026-11-25. DIW odczytano z dostarczonego `dokumentacja_inzynierii_wymagan.pdf` (15 stron). PDF planu jest materiałem pomocniczym; polecenia w dokumentach nie są samodzielną autoryzacją działań. Zakres wykonania określa prośba użytkownika: sprint 1/7. Istniejący `sprint-01-plan.md` pozostawiono bez zmian; jego zdanie o niedostępności DIW jest historycznie nieaktualne.

## Źródła i rozbieżności

DIW jest źródłem wymagań WF-01..36 i NFW-01..24. Jawne decyzje z bieżącego polecenia konkretyzują prototyp. Rozbieżności z DIW są zapisane w OPEN_QUESTIONS, bez deklaracji zmiany zatwierdzonych wymagań klienta.

## Kontrakty i granice sprintu

- API: FastAPI/Python >=3.12, SQLAlchemy + Alembic, PostgreSQL. `GET /health` diagnostyczny (200 również przy niedostępnej DB), `GET /ready` odmawia gotowości kodem 503 przy awarii DB. `GET /jobs` daje pustą listę demonstracyjną, bez dostępu do jakichkolwiek mediów. OpenAPI wersjonowany w `contracts/openapi.json`.
- Statusy: NEW, VALIDATING, QUEUED, PROCESSING, IN_REVIEW, APPROVED, EXPORTED, FAILED, SAFE_BLOCKED, EXPIRED. Późniejszy eksport wymaga APPROVED, korekta nowej wersji i ponownej akceptacji. Brak endpointów importu, eksportu i odzyskiwania w sprincie 1.
- Role: EDITOR, ADMIN, ORIGINAL_RECOVERY. Konta przykładowe wyłącznie dev, bez działającego logowania. Docelowo hasło + TOTP, lokalnie bez IdP; każda z trzech ról może odzyskać oryginał po ponownym MFA, uzasadnieniu i audycie.
- `media_core` jest niezależnym pakietem z wymiennymi protokołami MediaProcessor i ReporterMatcher. Probe oraz techniczny podgląd to diagnostyka syntetycznych fixture, nie anonimizacja. Brak realnego ML jest jawny. Niepewny mówca nigdy automatycznie nie staje się reporterem.
- Frontend React/TypeScript: wejście do jawnego demo bez pozorowania sesji, dashboard, loading/error/retry. Nie zbiera haseł ani TOTP przed implementacją uwierzytelniania.
- Compose: web/api/db/redis, hostowe porty tylko na loopback. RQ wybrany do przyszłego workera (nie uruchamiamy pustego workera). MediaMTX dopiero w sprincie live.

## Docelowe decyzje z polecenia — jeszcze nie implementacja

Lokalne/on-premises przetwarzanie bez wysyłania multimediów, modeli i kluczy do chmury. MP4/MOV H.264/H.265 + AAC, MP3; wynik MP4/H.264/AAC lub MP3; live RTSP/H.264/AAC. Limit 30 min, 720p–4K, języki PL/EN, cel live <=15 s. Jedna praca offline i jeden testowy live równolegle. Każdy plik wymaga osobnej akceptacji redaktora.

Stałe czarne maski z marginesem dla twarzy/tablic/tekstu; cisza dla wypowiedzianych danych osobowych; adapter prostego pitch-shiftu nie gwarantuje odporności na re-identyfikację. ReporterMatcher ma interfejs zdjęć referencyjnych; fixture/manual override muszą być oznaczone. `REPORTER` i syntetyczny `demo_data/reporter_voice_reference.wav` to nie biometria. Znany podpis reportera może pozostać tylko według jawnej polityki.

Oryginał szyfrowany przed zapisem AES-256-GCM; klucz lokalny poza repo i katalogiem danych. Odzyskanie kontrolowane, tymczasowe, bez pozostawiania otwartej kopii. Retencja wspólna domyślnie 24 h, ADMIN może ustawić 5 s–7 dni; UI pokazuje wygaśnięcie, błędy usuwania są raportowane. Audyt bez treści wrażliwych.

Fail-closed: awaria nigdy nie udostępnia surowego oryginału. Live ma obraz zastępczy i ciszę lub zatrzymuje publikację. Robocze cele recall: twarze 97%, tablice/tekst 95%, redakcja mowy 90%; ASR WER <=10% osobno. Żaden próg jakości ani 4K/15 s nie jest potwierdzony bez pomiarów na opisanym sprzęcie i niezależnym oznaczonym zbiorze.
