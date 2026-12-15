# RW-EDITOR-01 · Interaktywny edytor multimedialny

## Zakres

- Edytor zawiera chroniony odtwarzacz, pasek narzędzi, inspektor masek, oś ścieżek i pasek operacji na wersji. Tryb rozszerzony ukrywa nawigację. Audio-only korzysta z tej samej osi i operacji na wersjach.
- Geometria SVG korzysta z pikseli źródła i wspólnego dopasowania `contain` z obrazem. Kliknięcie obiektu synchronizuje wybór, przeciąganie i osiem uchwytów zmieniają geometrię. Pola liczbowe obsługują klawiaturę. Oś grupuje zdarzenia RW-05, pokazuje źródło, twarze, tekst, głos i niepewność, pozwala zmieniać zakres uchwytami oraz przewijać materiał przy powiększeniu. Jedna ukończona operacja przeciągania tworzy jeden krok cofania.
- Zwykła korekta nadal korzysta z istniejącego endpointu. Kontrakt opcjonalnie przyjmuje identyfikator tracku, usunięcie maski i uporządkowane klatki kluczowe. Dawny statyczny zapis zachowuje dotychczasowe pola i działanie. Interpolacja liczy cztery krawędzie prostokąta według PTS. Przed pierwszą i po ostatniej klatce kluczowej w obrębie zakresu obowiązuje geometria skrajnej klatki. Skrócenie zakresu zachowuje interpolację w jego wnętrzu. Poza zakresem zwykłej korekty automatyczny track pozostaje zamaskowany.
- Zaznaczenie pełnej maski na osi otwiera istniejącą, autoryzowaną weryfikację w oknie edytora. Obowiązuje limit klipu 30 s, potwierdzenie, uzasadnienie, audyt i ten sam podpis zgody związany z sesją, wersją i zakresem. Kluczowanie masek zastępczych wykorzystuje dotychczasowe maski czasowe. Standardowy dostęp wymaga świeżego MFA. Konto `test` może pominąć TOTP tylko przy podglądzie klipu w izolowanym UAT. Zwykłe korekty i techniczna blokada pozostają ograniczone po stronie API i renderera.
- Skróty obejmują Spację, Delete, Ctrl+Z, Ctrl+Y, Ctrl+S i Esc w przestrzeni edycji. Zapis przelicza materiał z oryginału, cofa akceptację i blokuje eksport do ponownego zatwierdzenia. Planowane nakładki są opisane osobno od wypalonych masek poprzedniej wersji.

## Sprawdzenia automatyczne

- **61 PASS** w celowanej regresji backendu i renderera z FFmpeg i PyAV. Próby objęły odczyt starego formatu masek, autoryzację, MFA, audyt, ochronę pełnych masek, retencję, niezależne korekty, VFR, piksele i blokadę eksportu.
- **46 PASS** w Vitest. Sprawdzono m.in. skalowanie i letterboxing, geometrię na brzegach obrazu, interpolację w milisekundach, życie podglądu z autoryzowanego URL i stare korekty pojedynczych zdarzeń. Ruff, ESLint, Prettier, zgodność kontraktu OpenAPI i build Vite przeszły.

## Rzeczywisty Compose

- **UAT · PASS.** Playwright w Edge zalogował się na `test`, zaimportował kompozycję 720p z publicznym portretem użytym w RW-05, zsynchronizował znacznik czasu, przesunął i przeskalował maskę twarzy, narysował drugą maskę, usunął ją i wykonał undo/redo. Test zmienił zakres i położenie maski, sprawdził jej współrzędne po zmianie okna i zapisał skrótem Ctrl+S. W kolejnych wersjach zweryfikował klip, zastąpił pełną maskę kluczowaną maską, a potem usunął pełną maskę w kolejnym podprzedziale. Eksport zwracał HTTP 409 dla wersji bez akceptacji. Po akceptacji został pobrany z UI. Osobny scenariusz na tym samym Compose otworzył i przewijał MP3 z rzeczywistym ASR.
- **Standardowe MFA · PASS.** Osobny projekt Compose z lokalnym kontem EDITOR potwierdził chroniony podgląd ze świeżym TOTP, zapis usunięcia pełnej maski i blokadę eksportu nowej wersji.
- **Piksele i znaczniki czasu · PASS.** PyAV odczytał 66 identycznych PTS wejścia i czterech wersji filmu VFR. Potwierdzono lokalną maskę kluczowaną na 30 klatkach, zastąpienie pełnej maski na 11, zweryfikowane zdjęcie na 11 i zachowanie 14 pełnych masek poza zakresem. Pobrany eksport odpowiadał bajt w bajt bieżącemu zatwierdzonemu draftowi.

Pierwsze przebiegi ujawniły oczekiwanie starego kształtu JSON, brak widocznego potwierdzenia po rozstrzygnięciu i użycie niepełnej asercji listy klatek kluczowych po przycięciu. Zachowano dawne pola odpowiedzi, przywrócono potwierdzenie i sprawdzono dokładne czasy dwóch klatek redaktora oraz dopisanej klatki granicznej.

Edytor (lokalnie: `evidence/rw-editor-01/edytor.png`) · Chroniona weryfikacja (lokalnie: `evidence/rw-editor-01/weryfikacja.png`) · [Pomiary pikseli i PTS](evidence/rw-editor-01/pixels.json).

## Granice

Obejrzyj wygenerowaną wersję i sprawdź obiekt pomiędzy klatkami kluczowymi. Interpolacja jest liniowa i nie śledzi samodzielnie obiektu. Edytor pokazuje plan na już zanonimizowanym drafcie. Źródło pełnej maski można obejrzeć w kontrolowanym klipie. Maksimum wynosi 60 klatek kluczowych na maskę. Granicę odczytu chronionych klatek wyznacza rzeczywisty przedział ich prezentacji. Klatka przecinająca granicę pozostaje chroniona.

## Aktualizacja UAT

W PowerShell, z katalogu repozytorium i między zadaniami:

```powershell
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml up -d --build --no-deps --force-recreate --wait api worker web
```

Użyj dotychczasowego pliku `.env` projektu i działających DB/Redis. Otwórz `http://127.0.0.1:18081` i zaloguj się jako `test` / `test`.
