# Beta v0.1 — pokaz Sprintu 4 (10–15 minut)

Materiały wyłącznie syntetyczne. Nazwiska oznaczają właścicieli prezentacji; nie przypisujemy im automatycznie wykonania kodu agentów. Żadne tony/geometryczne twarze ani ręczne adnotacje nie są wiarygodną biometrią.

## Przygotowanie

```sh
python scripts/configure_dev.py
docker compose up --build
```

Poczekaj na healthy API/worker/DB/Redis. UI http://localhost:8081, API http://localhost:8001/docs. Konta prywatnie w secrets/demo-accounts.json, wszystkie trzy role w authenticatorze. Nie pokazuj pliku sekretów, hasła ani wpisanego TOTP na nagraniu. Nie zmieniaj klucza/hasła istniejących wolumenów. Film demo_data/beta-demo.mp4 oraz MOV/MP3 mają własne manifesty SHA256. Wariant izolowanej instalacji testowej używa portów 8082/8002; nie mieszaj kont ze starszego projektu.

## Mikołaj — API i bezpieczeństwo (3 min)

1. `/health` potwierdza API i DB; `/docs` pokazuje kontrakt korekt/approve/export/recover/retention. Zaloguj EDITOR z MFA.
2. Importuj beta-demo.mp4 z FACE/TEXT/VOICE i profilem demo. Pokaż trwały UUID i historię NEW→VALIDATING→QUEUED→PROCESSING→IN_REVIEW.
3. Przed akceptacją UI nie oferuje pobierania wyniku; bezpośredni POST `/jobs/{id}/export` z sesją/CSRF i aktualną wersją ma 409. Nie ujawniaj cookie/tokenów w zrzutach.
4. Magazyn zawiera `.rwenc` w originals/drafts; klucz nie jest częścią wolumenu. Pokazuj wyłącznie nazwy/rozmiary, nie env ani prywatnych kont.

## Jacob — wynik obrazu i audio (3 min)

1. Odtwórz syntetyczny oryginał i chroniony draft. Jedna twarz może pozostać tylko dzięki jawnej adnotacji fixture/manual override i wybranemu profilowi. Druga ma czarną maskę; tekst i przedziały PII są redagowane.
2. Pokaż timeline i adaptery/confidence: fixture/placeholder są jawne, confidence nie udaje skalibrowanego procentu. REPORTER jest ręczną etykietą, UNCERTAIN nie dostaje wyjątku reportera.
3. OTHER i UNCERTAIN mają zmieniony ton; PII jest wyciszane także we fragmencie reportera. To syntetyczne tony, nie dowód odporności głosu na identyfikację.
4. Wskaż realny probe/wyniki testów MP4, MOV→MP4/H.264/AAC i MP3→MP3. Zwykłe pliki bez lokalnych adapterów mogą być SAFE_BLOCKED. Nie deklaruj recall/WER/live/4K.

## Maciej — workflow GUI i integracja (4 min)

1. W review przesuń istniejącą lub dodaj maskę. Lokalne zmiany nie są jeszcze wynikiem serwera; kliknij zapis korekty.
2. Pokaż v2, QUEUED/PROCESSING i nowy IN_REVIEW; stary preview/akceptacja są niedostępne. Odtwórz nowy draft, sprawdź pozycję maski.
3. Zaznacz checkbox i zatwierdź dokładnie v2. Pobierz MP4; zobacz EXPORTED. Próba zatwierdzenia starej wersji lub eksport bez akceptacji daje 409.
4. Nowa korekta unieważnia akceptację i wymaga ponownego zatwierdzenia. Statystyki to liczba zdarzeń/czas procesu, nie liczba osób ani jakość detekcji.
5. Pokaż rzeczywisty wynik E2E i start Compose od zera z raportu, bez prywatnych formularzy w artefaktach.

## Wspólnie — odzyskanie i retencja (3–5 min)

1. EDITOR odzyskuje własny oryginał z uzasadnieniem i nowym TOTP; kod logowania jest zużyty. Poczekaj na następny 30-sekundowy kod.
2. Wyloguj, zaloguj ADMIN, powtórz odzyskanie tego zadania z następnym nieużytym TOTP. ADMIN może ustawić retencję 5s–7d dla nowych importów; przywróć 86400 s.
3. Wyloguj, zaloguj ORIGINAL_RECOVERY. Widoczne metadane/odzyskanie, brak operacji edytora. Odzyskaj ten sam oryginał z kolejnym TOTP i reason. Pobrane oryginały mają ten sam checksum co syntetyczny input.
4. Audyt zawiera aktora, zadanie i wynik oraz HMAC-SHA256 uzasadnienia, bez treści/sekretów. Błędy MFA, własności i retencji blokują download. Uzasadnienie nie jest odtwarzalne z audytu (Q-21).

## Fallback

Jeśli Docker/worker nie ruszył: pokaż zapisane rzeczywiste logi/testy/obrazy z artifacts/, wyraźnie powiedz, że to poprzednie wykonanie. Nie otwieraj oryginału pod etykietą wyniku. Brak adaptera/awaria/wygaśnięcie daje SAFE_BLOCKED/FAILED/EXPIRED; nie edytuj DB, nie obchodź akceptacji. Pełne modele, live i produkcyjne zabezpieczenia pozostają poza betą.
