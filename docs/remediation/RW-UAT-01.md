# RW-UAT-01 · Poprawki po sprawdzeniu bety

## Status i zakres

1. **Spinner i czas etapu.** Po wysłaniu formularza licznik mierzy oczekiwanie klienta na odpowiedź. Po utworzeniu zadania bieżący etap i czas korzystają z `status_history` API. Aplikacja pokazuje rzeczywiste statusy walidacji, kolejki, przetwarzania i regeneracji. Spinner znika po zakończeniu i respektuje systemowe ograniczenie animacji. Etykieta stanu jest dostępna dla czytnika.
2. **Ręczne rozstrzygnięcie niepewności.** Wybór pełnej maski na osi otwiera narzędzie weryfikacji. Przedział do 30 sekund wymaga uprawnień edytora lub ADMIN, CSRF, świeżego TOTP i uzasadnienia. Bieżący draft musi zawierać chronione zdarzenia w całym wybranym zakresie. API odszyfrowuje oryginał w tmpfs po weryfikacji GCM i zwraca tylko obraz z wybranego fragmentu. Podgląd jest prywatny, bez cache. Potwierdzenie podglądu jest ważne pięć minut i związane z sesją, zadaniem, wersją oraz zakresem. Interfejs odblokowuje pole potwierdzenia po odtworzeniu klipu.
3. **VOICE.** W starszym obrazie zabrakło flagi lokalnego ASR, Faster-Whisper i wag. W osobnym Compose odtworzono HTTP 201 przy imporcie, po czym wszystkie trzy kombinacje kończyły w `SAFE_BLOCKED` z kodem `OFFLINE_PROCESSING_FAILED` starszego workera. W działających projektach wykryto aktualny worker za portem 8081 oraz starszy za 8082. Na aktualnym obrazie trzy próbki osiągały `IN_REVIEW` także przed zmianami. Odtworzenie kontenerów z aktualnych obrazów usunęło potwierdzony problem starego wdrożenia. Port i plik z pierwotnego zgłoszenia pozostają niepotwierdzone. [Starszy worker](evidence/rw-uat-01/voice-legacy.json), [aktualny worker](evidence/rw-uat-01/compose-checks.json).
4. **Konto testowe.** `test` / `test` z rolą EDITOR działa bez TOTP w jawnie włączonym, wydzielonym Compose. API wymaga `RW_ENV=test`, osobnej bazy i lokalnego adresu. Porty profilu są wiązane z loopback. Konta z MFA zachowują normalne wymagania. Weryfikacja oryginalnego fragmentu i odzyskanie nadal wymagają MFA. Domyślna paczka wyklucza plik włączający konto. [Próba uprawnień](evidence/rw-uat-01/account-check.json).

Zamknięcie podglądu zachowuje pełną maskę. Usunięcie lub zastąpienie wymaga potwierdzenia i uzasadnienia. Audyt zapisuje rodzaj decyzji, wersję, przedział oraz HMAC uzasadnienia. Zapis zwiększa wersję i unieważnia akceptację. Worker ponownie renderuje z oryginału i zwalnia wyłącznie pełne maski na klatkach leżących w całości w zakresie. Maski zastępcze są przechowywane oddzielnie od zwykłych korekt. Techniczne niepowodzenie bez bezpiecznego draftu zamyka ścieżkę ręcznej weryfikacji.

## Uruchomienie i diagnostyka

W istniejącej instalacji uruchom `docker compose up -d --build --force-recreate api worker web` z dotychczasową konfiguracją, nazwą projektu i wolumenami. Otwórz aktualny port web z `docker compose ps`, domyślnie 8081. Przy błędzie sprawdź, czy POST `/api/jobs` zwrócił 422, czy 201. W drugim przypadku odczytaj `processing_error_code` z `/api/jobs/{id}` i sprawdź, czy aktualny worker ma ASR i wagi:

```sh
docker compose exec worker python -c "import faster_whisper; from pathlib import Path; print(Path('/opt/reporterswatch/models/whisper-base/model.bin').is_file())"
```

Włączenie konta z checkoutu projektu:

```sh
python -c "from pathlib import Path; from scripts.configure_dev import configure; configure(Path('tmp/uat-local').resolve())"
docker compose --env-file tmp/uat-local/.env -f compose.yaml -f compose.uat-test.yaml up -d --build --wait
```

Otwórz `http://127.0.0.1:18081` i użyj danych powyżej. Wyłączenie to `docker compose --env-file tmp/uat-local/.env -f compose.yaml -f compose.uat-test.yaml stop`. Tryb jest przeznaczony dla syntetycznych plików.

## Weryfikacja

- **74 PASS** w celowanej regresji backendu RW-01, RW-02 i RW-06, z testami ręcznej weryfikacji, pikseli, MFA, audytu, wersjonowania, RBAC i retencji. **13 PASS** w osobnych próbach prawdziwych modeli RW-03 i RW-04 bez sieci. **41 PASS** w Vitest obejmuje spinner, weryfikację, oś RW-05 i przepływ RW-06.
- Ponowne uruchomienie `backend/tests/test_uat.py` po dodaniu scenariusza z wcześniej zaakceptowaną wersją dało **4 PASS**. Eksport starej i nowej wersji pozostaje zablokowany do ponownej akceptacji. Ruff, lint frontendu, Prettier, kontrola typów OpenAPI i build Vite przeszły.
- Aktualny Compose przetworzył MP4/AAC VOICE, MP3 VOICE i MP4/AAC FACE+TEXT+VOICE. FFmpeg odczytał wynik. Oznaczone fragmenty mowy po redakcji miały RMS poniżej 10 jednostek PCM16. FFT potwierdziła zmianę tonu 440 Hz na zakres 518–528 Hz. Zmiana względnego przesunięcia A/V wyniosła 33,38 ms w obu próbach MP4. [Wyniki pomiarów](evidence/rw-uat-01/signals.json).
- Rzeczywisty Compose wygenerował 18 pełnych czarnych klatek przed zmianą i zwrócił sześć klatek oryginalnego fragmentu. W wersji 2 sześć klatek miało maskę zastępczą i jasne otoczenie, a pozostałe 12 zostało pełnokadrowo zamaskowanych. Eksport zwrócił 409 przed akceptacją i 200 po niej.
- Na prawdziwym profilu testowym logowanie bez TOTP i podgląd draftu 206 przeszły. Inny Host otrzymał odmowę logowania, a odzyskanie i podgląd oryginału zwróciły 401.
- Playwright potwierdził chroniony odtwarzacz RW-06, ręczne usunięcie maski z odtworzeniem klipu i blokadą eksportu oraz logowanie testowe w trzech rzeczywistych scenariuszach. Pierwszą próbę manualną zatrzymał selektor pola decyzji. Po jego poprawieniu próba przeszła. Przeszło także 5 scenariuszy z mockowanym API oraz 6 testów skryptu pakowania bety.

## Granice

Długi okres pełnego maskowania wymaga krótszych decyzji. Granice należy dobierać zgodnie z PTS zdarzeń, ponieważ klatki przecinające granicę pozostają chronione. Potwierdzenie obejrzenia jest czynnością redaktora. Dostarczenie klipu do przeglądarki uprawnionego odbiorcy nie gwarantuje ochrony przed jego skopiowaniem. Nazwiska, adresy i trudna mowa nadal podlegają ograniczeniom RW-03. Sprawdzenie OCR w kombinacji ścieżek nie zmienia faktu, że użytkownik nie zgłosił osobnej usterki tekstu.

Dalszy krok to RW-07 dotyczący awarii kolejki, workera i wygaszania.
