# RW-EDITOR-02 · Wspólna sesja edycji masek

## Przebieg w edytorze

- Zwykłe korekty i chronione decyzje korzystają ze wspólnej historii zmian. Cofnij i ponów przywracają stan całej sesji. Odrzucenie czyści korekty, historię i otwarty klip. Podgląd odróżnia robocze nakładki od zapisanej wersji.
- Kliknięcie pełnej maski zaznacza ją. Próba przeciągnięcia, skalowania lub usunięcia uruchamia istniejący autoryzowany podgląd. Po autoryzacji klip otwiera się w tym samym monitorze i korzysta z tej samej warstwy SVG, narzędzi, uchwytów i klatek kluczowych. Można narysować kilka masek zastępczych albo oznaczyć usunięcie pełnej maski w wybranym zakresie. Tryb **Wybierz zakres** pozwala przeciągnąć podziałkę czasu. **Zastosuj zakres do korekty** zmienia decyzję w granicach udzielonego dostępu.
- Odtwarzacz ma sterowanie odtwarzaniem, głośnością, pozycją i pełnym ekranem. Czasy w panelu są w sekundach, klatki kluczowe mają znaczniki na osi, a geometrię liczbową zwinięto w sekcji zaawansowanej.
- **Zapisz wszystkie korekty** zapisuje zwykłe korekty bezpośrednio. Jeżeli sesja osłabia pełną maskę, wyświetla wspólną listę operacji i zakresów, uzasadnienie oraz jedno jawne potwierdzenie. Edytor wymaga zakończenia odtwarzania każdego klipu przed wysłaniem partii.

## Granice dostępu i zapisu

Podgląd źródła korzysta z dotychczasowej ścieżki z RBAC, CSRF, retencją, szyfrowaniem i kontrolą zakresu. Standardowe konto podaje świeży TOTP przy dostępie do klipu. Jedyny wyjątek przy dostępie bez TOTP to aktywny profil izolowanego UAT dla konta `test`. Klip jest niemy, obejmuje do 30 sekund, a podpisana zgoda jest związana z zadaniem, sesją, wersją i zakresem. Po pięciu minutach wygasa. Użycie zgody w innej sesji, wersji lub poza zakresem jest odrzucane.

Rozszerzony endpoint korekt zachowuje zgodność dla dotychczasowych klientów. Sprawdza każdą decyzję, wzajemne nakładanie przedziałów oraz komplet zwykłych masek przed zatwierdzeniem transakcji. DB zapisuje jedną wersję wraz z kompletem korekt i osobnym zdarzeniem audytu dla każdej chronionej decyzji. Następuje jedno kolejkowanie. Poprzednia akceptacja przestaje obowiązywać, a awaria renderera nadal zamyka ścieżkę podglądu i eksportu.

Zmiany niezapisane istnieją w pamięci zakładki. Po wygaśnięciu można ponownie autoryzować zakres bez porzucania korekt. W przeglądarce utrzymywany jest jeden otwarty klip źródłowy. Interpolacja nadal wymaga weryfikacji obiektu w ruchu.

## Sprawdzenie

- **Compose UAT · PASS.** Edge/Playwright wykonał na koncie `test` w jednej sesji przesunięcie maski, zmianę rozmiaru drugiej, dodanie trzeciej, edycję zakresu i klatek kluczowych, undo/redo, zastąpienie pełnej maski i usunięcie drugiego zakresu. Zawężenie pierwszej decyzji użyło istniejącego podglądu. Jedno żądanie zapisało wersję 2 i uruchomiło jedno przeliczenie. Eksport wersji 1 i niezatwierdzonej wersji 2 zwrócił 409. Przeszły też scenariusze MP3 i dwóch czasowych masek zastępczych.
- **Compose standardowy i próby negatywne · PASS.** Przeglądarka przeszła bramkę świeżego TOTP i zapis decyzji. API odrzuciło brak CSRF, sfałszowaną i rzeczywiście wygasłą zgodę, przekroczenie zakresu zgody, nakładanie decyzji oraz niepoprawną zwykłą maskę. Po każdym odrzuceniu pozostała zaakceptowana wersja 1 bez dopisanych korekt i bez kolejnego przeliczenia. [Wyniki odmów](evidence/rw-editor-02/rejections.jsonl).
- **Piksele i znaczniki czasu · PASS.** 66 PTS zachowało się między źródłem i wersjami VFR. Trzy zwykłe korekty działały po 30 klatek. Maska zastępcza objęła 7 klatek, usunięcie pełnej maski 8 klatek, a 21 klatek poza zweryfikowanymi zakresami pozostało czarnych. Pobrany eksport odpowiadał zaakceptowanemu draftowi bajt w bajt. [Pomiary](evidence/rw-editor-02/pixels.json).
- **Regresja celowana.** 62 testy backendu i renderera z FFmpeg/PyAV, 47 testów Vitest i 2 scenariusze Playwright z mockowanym API zakończyły się powodzeniem. W pierwszej próbie mockowanej selektor odwoływał się do starego panelu zamiast komunikatu na osi. Po aktualizacji selektora asercja ochrony przeszła. Ruff, ESLint, Prettier, kontrola kontraktu OpenAPI i build Vite przeszły.

Edytor (lokalnie: `evidence/rw-editor-02/edytor.png`) · Zbiorczy zapis (lokalnie: `evidence/rw-editor-02/zbiorczy-zapis.png`) · [Zagregowane wpisy audytu UAT](evidence/rw-editor-02/audit-counts.txt).

## Aktualizacja UAT

Z katalogu repozytorium i między zadaniami, korzystając z dotychczasowego pliku `.env`:

```powershell
docker compose --env-file .\tmp\uat-local\.env -p reporterswatch-uat-test -f compose.yaml -f compose.uat-test.yaml up -d --build --no-deps --force-recreate --wait api worker web
```

Polecenie zakłada działające DB/Redis. Otwórz `http://127.0.0.1:18081` i zaloguj się jako `test` / `test`.
