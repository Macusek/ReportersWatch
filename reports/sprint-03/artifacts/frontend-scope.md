# Frontend sprint 03 — zakres i ograniczenia

Zachowano formularz MFA, cookie HttpOnly/CSRF, import cech/profilu i kontrolę ról ze sprintu 2. Dashboard odświeża aktywne zadania co 2 s, bez nakładających się żądań, zatrzymuje polling po terminalnym statusie i przerywa zapytania przy odmontowaniu. Pokazuje rzeczywistą historię statusów i błąd workera, bez pozorowanego procentowego postępu.

`src/ReviewPanel.tsx` pobiera typowany raport /review i akceptuje wyłącznie dokładny względny adres /jobs/{id}/preview. Native video/audio używają cookie sesji; brak tokenów w URL i magazynach przeglądarki. Nie istnieje fallback do oryginału. Oś czasu pokazuje FACE/PLATE/TEXT/AUDIO_PII/VOICE, zakresy czasu, bbox i adapter, bez transkrypcji lub rozpoznanego tekstu. Placeholder nie pokazuje liczbowej pewności nawet przy błędnej ocenie liczbowej. Przewijanie jest aktywne po loadedmetadata.

Lokalne maski mają niezależny model UI: dodanie/usunięcie, x/y/szerokość/wysokość/czasy, przesuwanie strzałkami (Shift=10 px), ograniczenie do wymiarów i czasu filmu. Czarna nakładka zmienia tylko podgląd w przeglądarce. Nie wykonuje PATCH, nie zmienia zdarzeń serwera/wersji, nie zapisuje i nie przelicza pliku. Jest to stale oznaczone w UI. Brak akceptacji i eksportu.

Typy pochodzą z OpenAPI0.3; `api.ts` normalizuje jedynie opcjonalne domyślne pola raportu (listy i wymiary). Nie ma pozostawionych ręcznych tymczasowych kształtów odpowiedzi.

Weryfikacja statyczna/jednostkowa: format:check, api:check, lint,23Vitest, build,diff--check PASS. Cztery mocked E2E PASS28.2s: MFA/import/blocked/mobile, zły import/cechy, QUEUED→PROCESSING→IN_REVIEW/chroniony player/timeline/lokalna maska i failure bez odtwarzacza. Mock odpowiada prawdziwymi syntetycznymi bajtami MP4 i HTTP206, ale jest jawnie testem makiety API. Wyniki rzeczywistego Compose są dopisywane w frontend-validation.txt.

Naprawione próby: ENOENT po błędnym uruchomieniu npm z katalogu repo; niejednoznaczny selektor queued-notice; mock200 bez Range uniemożliwiał natywne seek (dodano poprawne206); jednostkowy odtwarzacz wymaga jawnego loadedmetadata; osobny test goto przerwany przy nakładających się cyklach życia serwera Vite (kolejne uruchomienie sekwencyjne z CI=true przeszło). Nie ukrywamy wcześniejszych FAIL w logu.

Desktop/mobile mock review screenshots obejrzane: czytelne, bez poziomego overflow. Poprawiono ukrycie skip-link przy przewiniętym full-page screenshot; fokus klawiatury pozostaje widoczny. Nie wykonano pełnego audytu WCAG2.1AA. Nie ma pomiarów recall/WER/re-identyfikacji/4K/live15s. Fixture/reportera nie przedstawiamy jako biometrii; pitch-shift ma jawne ograniczenie odporności na ponowną identyfikację.

Zmiany S3 względem zachowanej bazy S2: Dashboard.tsx, api.ts, App.tsx (oznaczenie sprintu), generated/api.ts, App.test.tsx, styles.css, e2e/integration.spec.ts, e2e/smoke.spec.ts; nowe ReviewPanel.tsx i ReviewPanel.test.tsx. Brak nowych usług lub zależności frontendowych w S3.
Ostatecznie: rzeczywiste3E2EPASS1.4min; finalny wspólny przebieg7E2EPASS1.6min bezSKIP na obrazie Compose web8081/api8001 z workerem RQ. Sprawdzono rzeczywiste kategorie FACE/TEXT/AUDIO_PII/VOICE, placeholderadaptery, historię NEW→VALIDATING→QUEUED→PROCESSING→IN_REVIEW, chronione206/no-store/decodedframe, lokalnąmaskęx26px bez zmianwersji/zdarzeńserwera i401podglądu po wylogowaniu. Screenshot review-compose.png obejrzany: maskiworkera twarzy/tekstu plus niezależna lokalnamaska; źródło to syntetyczny fixture. Pełne wyniki frontend-validation.txt; prywatność frontend-privacy.txt.
