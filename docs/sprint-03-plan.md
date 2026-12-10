# Sprint 03 — kontrakty przed implementacją

Data: 2026-12-10. HEAD pozostaje 7ef07ae, ale Sprint 2 jest lokalnie niezacommitowany. Zachowano wszystkie zastane zmiany i raporty. Snapshot plików wejściowych w ignorowanym tmp/sprint03-baseline służy wyłącznie do odróżnienia zmian S3 od S2, bez kopiowania sekretów.

## Zadania równoległe

- Mikołaj: RQ, trwały lifecycle, worker, bezpieczne odszyfrowanie oryginału tylko w tmpfs, zaszyfrowany wynik roboczy, chronione status/review/preview i OpenAPI/testy.
- Jacob: niezależny OfflineMediaProcessor, obraz→detekcja→IoU→czarne maski; oddzielne OCR/ASR/PII/audio i rzeczywista cisza/pitch-shift; własny fixture ze ściśle kontrolowanymi placeholderami i testy wyników.
- Maciej: polling statusów, odtwarzacz chronionego draftu, timeline/zdarzenia/adaptery, lokalny model korekt masek, E2E upload→processing→review z jawnymi ograniczeniami.
- Root: Compose/worker/tmpfs/CI, integracja i review techniczne, dokumentacja, testy i raport. Nie udajemy ludzkiego review zespołu ani zdalnego CI.

## API 0.3 — zachowane MFA/RBAC/CSRF

- POST /jobs pozostaje multipart i zwraca JobResponse (201). Poprawny przyjęty plik przechodzi NEW→VALIDATING→QUEUED; worker PROCESSING→IN_REVIEW albo FAILED/SAFE_BLOCKED. Niepowodzenie kolejki jest jawne i nie daje draftu. Historia NEW/VALIDATING ma rzeczywiste czasy etapów importu; nie są to zmyślone opóźnienia.
- GET /jobs oraz /jobs/{id}: dotychczasowe pola plus `status_history:[{status,at}]`, `preview_available:boolean`, `processing_error:string|null`. Historia/statusy trafiają do DB; uuid/cechy/profil/retencja i właściciel są zachowane.
- GET /jobs/{id}/review (sesja, właściciel lub ADMIN): `{job_id,version,duration_ms,width,height,media_type,preview_url,events,adapters,demo:true,warning}`. media_type video/mp4 lub audio/mpeg; preview_url to względny `/jobs/{id}/preview`, UI dodaje /api.
- GET /jobs/{id}/preview: autoryzowany wynik roboczy dostępny tylko IN_REVIEW, bez eksportu/publikacji. Obsługa pojedynczego Range dla odtwarzacza, prywatne no-store, Content-Disposition inline. Nie pokazujemy oryginału, nie zwracamy ścieżek/kluczy. Brak wyniku/status błędu→409, cudzy zasób→404, wygasły→410. GCM jest uwierzytelniane przed zwróceniem jakiegokolwiek plaintext.
- ReviewEvent: `{id,kind:FACE|PLATE|TEXT|AUDIO_PII|VOICE,start_ms,end_ms,bbox:{x,y,width,height}|null,track_id:string|null,confidence:number|null,is_placeholder:boolean,adapter:string}`; brak surowej transkrypcji/OCR i danych osobowych w raporcie/API.
- AdapterInfo: `{name,modality:image|audio,is_placeholder:boolean}`. Confidence placeholdera nie udaje prawdopodobieństwa. OpenAPI źródłem generowanych typów frontendowych.
- Korekty masek są na razie **lokalnym modelem UI**, jawnie niezapisanym i nieprzeliczonym w pliku. Nie ma fikcyjnego PATCH/akceptacji/eksportu. Prawdziwe zapisane korekty wymagają przyszłej nowej wersji i ponownej akceptacji.

## Kontrakt backend ↔ media_core

- Zachowane ProcessingRequest/ProcessingResult/MediaProcessor. Request rozszerzony o `output_dir:Path|None`; worker podaje tmpfs, flagi FACE/TEXT/VOICE i audio_pii_enabled zgodne z VOICE.
- `OfflineMediaProcessor().process(request)` zwraca ProcessingResult IN_REVIEW + output_path + `review:ReviewReport` albo SAFE_BLOCKED/FAILED bez pliku. ReviewReport pola duration_ms,width,height,media_type,events,adapters,demo,warning odpowiadają API (backend dodaje job_id/version/preview_url).
- Nowy własny fixture `demo_data/offline-demo.mp4` i manifest `offline-demo.json`; adaptery fixture wolno uruchomić tylko po sprawdzeniu SHA256 rzeczywistej zawartości względem pakietowego manifestu, nigdy na podstawie nazwy pliku/wyboru w UI. Manifest/fixture muszą trafiać do obrazu backendu/mediów bez regenerowania kanonicznego filmu podczas budowy.
- Fixture detekcji/OCR/ASR jest jawnie syntetyczny. Zwykłe pliki korzystają z baseline Haar; brak wymaganego OCR/ASR oznacza blokadę, nie pozorowane powodzenie. Niepewny mówca jest transformowany, a nie automatycznie uznawany za reportera.
- Przetwarzanie klatek i audio są oddzielnymi adapterami. Output MP4/H264/AAC albo MP3, ze sprawdzonym muxem/czasem. Brak odporności na re-identyfikację i brak pomiarów recall/WER/4K/live15s.

## Granice bezpieczeństwa

Jeden worker offline RQ, bez nowych usług poza workerem korzystającym z istniejących DB/Redis. Oryginały i drafty zaszyfrowane na oddzielnych ścieżkach trwałego wolumenu; klucz tylko env. Wszystkie raw/temp/dekodowane pliki wyłącznie w zweryfikowanym tmpfs, sprzątane również przy błędach. Worker nie ufa ścieżkom klienta ani JSON kolejki innemu niż UUID. Timeout/niepewność/błąd nie może utworzyć eksportowalnego wyniku. S2 limity 256MiB/zasobów pozostają jawnym ograniczeniem prototypu. Aktualne błędy/pytania zachowujemy w OPEN_QUESTIONS.
