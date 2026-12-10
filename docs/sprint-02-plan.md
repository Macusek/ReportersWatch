# Sprint 02 — plan i kontrakty przed implementacją

Data: 2026-12-09. Stan wejściowy Git czysty, HEAD 7ef07ae; Sprint 1 zakończył CI 47554736346 z sukcesem. Zachowujemy istniejące moduły, statusy i historię raportów.

## Zadania równoległe

- Mikołaj: backend, migracja kont/sesji/metadanych, hasło+TOTP, RBAC/CSRF, zaszyfrowany import i OpenAPI. Testy pozytywne i negatywne zabezpieczeń.
- Jacob: niezależny media_core — pełne sprawdzanie strumieni i sygnatur, decode smoke, baseline OpenCV, wymienne OCR/tablice i syntetyczne fixture/raport ograniczeń.
- Maciej: prawdziwy formularz hasło+TOTP, sesja, formularz uploadu/cech/profilu, walidacja/status/błędy, typy OpenAPI i testy komponentów/E2E.
- Integracja: root — konfiguracja sekretów dev, Compose/CI, aktualizacja README/architektury/WF-NFW, weryfikacja bezpieczeństwa i raport/pokaz. Nie przypisujemy agentowego review jako ludzkiej akceptacji zespołu.

## Kontrakt API 0.2

- `POST /auth/login` JSON `{login,password,totp}` -> `{user:{id,login,role},csrf_token}`; cookie `rw_session` HttpOnly, SameSite=Strict, termin ważności. Sesja dopiero po obu składnikach, żadnych sekretów w odpowiedzi/logu.
- `GET /auth/me` -> ten sam obiekt; bez sesji 401. `POST /auth/logout` wymaga `X-CSRF-Token`, unieważnia sesję.
- `GET /reporter-profiles` (uwierzytelniony) -> `{items:[{id:"demo-reporter",display_name:"Reporter demo — placeholder",is_placeholder:true}],total:1}`; brak automatycznej biometrii.
- `GET /jobs` -> `{items:[JobResponse],total}`; tylko własne zadania (ADMIN może przeglądać wszystkie). `GET /jobs/{id}` podlega tej samej kontroli.
- `POST /jobs` multipart: jeden `file`, powtarzane pole `features` z wartościami FACE/TEXT/VOICE (co najmniej jedna), opcjonalne `reporter_profile_id=demo-reporter`; wymagane sesja i `X-CSRF-Token`. Role importu EDITOR/ADMIN, ORIGINAL_RECOVERY otrzymuje 403. Bez sesji 401.
- `JobResponse`: `id,status,selected_features,reporter_profile_id,created_at,expires_at,version,metadata,demo,warning`. Metadata: `container,duration_ms,video_codec,audio_codec,width,height`. Żadnych ścieżek oryginału, sekretów ani otwartego downloadu.
- Po poprawnym imporcie 201 i status SAFE_BLOCKED z jawnym komunikatem, że pipeline nie wyprodukował wyniku anonimowego. Błędne media/cechy 422, rozmiar 413, brak adaptera lub klucza 503, błędna rola/CSRF 403, ograniczenie prób logowania 429. Błędy mają bezpieczny opis w `detail`.
- OpenAPI generowane z backendu jest źródłem typów UI. Dotychczasowe health/ready pozostają; anonimowy /jobs świadomie staje się 401 po wdrożeniu auth.

## Granice mediów i bezpieczeństwa

- Istniejące `probe(Path)->MediaMetadata`, `validate_input(metadata)` pozostają. Nowe `validate_file(Path, original_filename)->MediaMetadata` sprawdza rozszerzenie, rzeczywistą sygnaturę/kontener, wszystkie strumienie i profil. Błędny adapter nie może oznaczyć pliku jako poprawnego. Tylko lokalne protokoły.
- Oryginał szyfrowany AES-256-GCM przed trwałym zapisem; klucz z lokalnego sekretu/env, poza katalogiem danych i Git. Surowe multipart/dekodowanie wyłącznie w pamięci/tmpfs, z limitem i sprzątaniem; brak plaintext na trwałym dysku. Jeden import naraz, jawny limit rozmiaru prototypu. W razie braku bezpiecznego bufora import jest blokowany.
- Hasła z Argon2/scrypt, sekrety TOTP zaszyfrowane, tokeny sesji zahashowane. Ochrona przed ponownym użyciem TOTP, wygaśnięcie/revokacja sesji, ograniczenie prób i serwerowy RBAC. W dev HTTP loopback; production nadal zablokowane do pełnego hardeningu/TLS.
- Dev bootstrap: ignorowany lokalny JSON `{accounts:[{login,role,password,totp_secret}]}` dla trzech ról. Brak stałych poświadczeń w kodzie i CI; seed idempotentny, wyłącznie dev, bez wypisywania sekretów. E2E odczytuje lokalny plik prywatnie, nie zapisuje sekretów w artefaktach.
- OpenCV baseline wykrywa twarz, lecz nie gwarantuje anonimizacji; demo pipeline pozostaje fail-closed. OCR/tablice są jawnymi niewdrożonymi adapterami. Brak twierdzeń o recall, WER, 4K/15 s czy odporności na re-identyfikację.
