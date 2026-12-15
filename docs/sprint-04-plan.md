# Sprint 04 — beta v0.1: plan i kontrakty przed implementacją

Data: 2026-12-13. Stan wejściowy Git czysty, HEAD bd72d36 (S2/S3 opublikowane; CI48676121605 success). Zachowujemy dotychczasowe MFA/RBAC/CSRF, szyfrogramy, historię i jawne ograniczenia modeli. Brak RTSP i deklaracji progów jakości.

## Zadania równoległe

- Mikołaj: API/migracja korekt i akceptacji wersji, eksport z bramką APPROVED, odzyskanie po świeżym TOTP+reason dla każdej roli, polityka/egzekwowanie retencji i audyt. Bez plaintext na trwałym dysku.
- Jacob: przeliczenie korekt z oryginału, wspólny zsynchronizowany wynik MP4/H264/AAC i MP3, OTHER/UNCERTAIN pitch oraz jawny REPORTER placeholder/manual face matcher wyłącznie na SHA-zweryfikowanym fixture; testy pikseli/audio i ograniczeń.
- Maciej: pełny workflow korekta→wersja→review→checkbox akceptacji→eksport, recovery wszystkich ról, statystyki operacyjne i E2E beta. Chronione pobieranie bez sekretów w URL/logach.
- Root: Compose/świeże środowisko i pakiet beta, dokumentacja/WF-NFW, integracja bezpieczeństwa i testy, raport oraz rzeczywisty lokalny commit/tag po PASS. Bez automatycznego pushu/nowego sprintu.

## Kontrakt API 0.4

- Zachowane auth/me/login/logout, /jobs, /jobs/{id}, /review, /preview. JobResponse rozszerza `approved_version:int|null`, `export_available:bool`, `statistics` z rzeczywistymi licznikami zdarzeń i czasem przetwarzania; nie są to miary jakości.
- Korekty: `POST /jobs/{id}/corrections`, sesja EDITOR(własny)/ADMIN, CSRF, JSON `{version:int, masks:[{id:string,event_id:string|null,kind:FACE|PLATE|TEXT,start_ms:int,end_ms:int,bbox:{x,y,width,height}}]}`. To pełny zapis bieżącego modelu korekt, max100; event_id wskazuje zastępowane zdarzenie bieżącego review, null dodaje nową maskę. Granice względem wymiarów/czasu weryfikuje backend. 409 przy złej wersji/stanie; poprawna korekta atomowo zwiększa version, kasuje akceptację/dostęp do starego wyniku, QUEUED→PROCESSING→IN_REVIEW. Worker przelicza z zaszyfrowanego oryginału, nie z już zamaskowanego filmu. Historia i audyt korekty; brak bezpośredniej akceptacji po zapisie.
- `/review` zawiera również `corrections` i `statistics`; stare preview/review dostępne jedynie dla bieżącej gotowej wersji IN_REVIEW/APPROVED/EXPORTED, nigdy podczas regeneracji.
- Akceptacja: `POST /jobs/{id}/approve`, sesja EDITOR(własny)/ADMIN + CSRF, JSON `{version:int,acknowledged:true}`. Tylko gotowy bieżący wynik IN_REVIEW, nie expired. Utrwala approved_version=current version i APPROVED z audytem. Konflikt/stary draft 409. Nie ma zatwierdzania partii ani automatycznego approve.
- Eksport: `POST /jobs/{id}/export`, te same uprawnienia + CSRF, JSON `{version:int}`. Binary attachment MP4 lub MP3 wyłącznie po akceptacji dokładnej bieżącej wersji. Brak/stara akceptacja 409, expired410, cudzy zasób404. Przyznany eksport zapisuje EXPORTED/audyt; ponowne pobranie EXPORTED dozwolone tylko z nadal ważnym approved_version. GCM zweryfikowany przed pierwszym bajtem, tmpfs i cleanup/deadline jak preview. Nie używamy publicznego URL ani plaintext stałego pliku.
- Odzyskanie: `POST /jobs/{id}/recover`, każda z EDITOR/ADMIN/ORIGINAL_RECOVERY + sesja + CSRF, JSON `{totp:string,reason:string}`. EDITOR wyłącznie własne; ADMIN wszystkie; ORIGINAL_RECOVERY może przeglądać bezpieczne metadane listy i odzyskiwać dowolne zadanie, ale nie importować/korygować/akceptować/eksportować draftów. Świeży nieużyty TOTP sprawdzany atomowo (nie kod z logowania), reason po strip10..500 znaków. Binary attachment oryginału bez trwałej plaintext kopii, kontrolowany tmpfs, GCM-before-plaintext, deadline, audyt sukcesu/odmowy. Nie wypisujemy treści reason: audyt utrwala digest i niesensytywne metadane, nie potencjalne dane osobowe uzasadnienia. Błędne MFA401, limit429, wygasły410, role/CSRF403, integralność409/503.
- Retencja: `GET /settings/retention` dla zalogowanych -> `{seconds:int}`; `PUT /settings/retention` ADMIN+CSRF JSON `{seconds:5..604800}` -> polityka przyszłych uploadów, default86400. Nie przedłuża starych zadań. Aktualna wersja zachowuje expires_at oryginału. Zmiana audytowana. Minimalny sweeper usuwa wygasłe oryginały/drafty/bufory i audytuje błędy; nie usuwa aktywnych plików innych zadań. API blokuje dostęp po terminie niezależnie od schedulera.
- Wszystkie mutacje sprawdzają role/właściciela/wersję/stan na serwerze. Współbieżna korekta/akceptacja/eksport nie może umożliwić eksportu nowej niezatwierdzonej wersji; wymagane transakcyjne blokady/CAS. E2E ma potwierdzić odmowę eksportu przed akceptacją oraz po korekcie do ponownego approve.

## Backend ↔ media_core

- ProcessingRequest dodaje `mask_corrections` (tuple modelu zgodnego z API), `reporter_profile_id` i `version` z wartościami domyślnymi dla S3. Korekty stosowane przed maskowaniem źródła; event_id zastępuje konkretne zdarzenie, nowa maska dodaje obszar. Review report zwraca rzeczywiste nowe zdarzenia/operacyjne liczniki; backend dodaje wersję i zapisane korekty.
- Rozdzielone ASR/PII i transformacja głosu: OTHER podlega pitch, UNCERTAIN konserwatywnie również, REPORTER tylko po jawnym SHA-zweryfikowanym fixture/manual override i wyborze profilu; domyślnie brak wiarygodnego matchera oznacza UNCERTAIN. PII redagowane niezależnie od pitch. Nigdy nie traktuj dowolnego napisu REPORTER/nazwy pliku jako biometrii.
- Zachowaj kanoniczny offline-demo S3 i jego hash. Można dodać beta-demo MP4/MOV/MP3 z manifestem do licencjonowanych własnych fixture, aby pokazać reporter+OTHER i wszystkie formaty. Placeholdery muszą być jawne w API/UI/raporcie. Baseline nie gwarantuje recall/WER/re-identyfikacji.

## Odbiór

Pełny flow na świeżym projekcie Compose, bez ręcznego SQL. Jeden worker/RQ, żadnych nowych zewnętrznych usług. Testy pozytywne/negatywne zabezpieczeń, wersji i wszystkich ról recovery; artefakty bez haseł/TOTP/kluczy. Dopiero po PASS oznacz rzeczywisty commit/tag v0.1.0-beta. Ludzkie review drugiej osoby nie jest zastępowane agentowym przeglądem.
