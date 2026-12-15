# Mapowanie DIW — sprint 01

## Aktualizacja Sprint 04 (2026-12-13)

| Wymagania | Zakres bety / ograniczenie |
|---|---|
| WF-01..08 | Zachowane MFA, RBAC, rzeczywisty import, walidacja i zapis cech. Brak produkcyjnego zarządzania kontami. |
| WF-09..18 | Zintegrowane maski obrazu i audio, formaty MP4/MOV→MP4 oraz MP3; jawne adaptery fixture i manualny profil reportera. Brak potwierdzonego recall/WER/biometrii. |
| WF-23..25 | Trwałe korekty masek i regeneracja nowej wersji z oryginału; chroniony player/timeline. |
| WF-26..28 | Osobna akceptacja konkretnej wersji, eksport blokowany przed akceptacją i cofany po korekcie; rzeczywiste statystyki operacyjne. |
| WF-30..31, NFW-10..12 | AES-GCM, tmpfs, odzyskanie każdej roli z ponownym TOTP/uzasadnieniem/audytem. Produkcyjne klucze/TLS/swap pozostają luką. |
| WF-32..35, NFW-13..14 | Polityka 24 h, ADMIN 5s–7d, deadline UI, lokalne sprzątanie i audyt błędów; niezmienialny audyt i awarie hosta nieukończone. Q-02/Q-03/Q-21/Q-22 otwarte. |
| WF-22, NFW-16..17 | Kontrola wersji/statusu/akceptacji/integralności/retencji fail-closed. Preview dla uprawnionego redaktora nie gwarantuje DLP. |
| WF-19..21/29/36, NFW-01..07/18..19 | Live, progi jakości, 4K i 15 s niezmierzone i poza betą. |
| NFW-15/20..24 | Rozwijane testy UI/E2E i rozdzielone lokalne adaptery, własne fixture; pełne WCAG, wszystkie Must i audyt licencji nadal wymagają osobnego odbioru. |

Rzeczywiste wyniki testów i kryteria wyjścia: reports/sprint-04/report.md. Poniżej historyczne stany S1–S3.

## Aktualizacja Sprint 03 (2026-12-10)

| Wymagania | Status S3 / dowód i ograniczenie |
|---|---|
| WF-01..08 | Zachowane MFA/RBAC/import/cechy; rozszerzone o prawdziwą kolejkę i trwałe statusy. |
| WF-09..11 | Rzeczywiste czarne maski i tracking IoU; detekcje/OCR fixture jawne, baseline Haar dla innych danych, brak pełnych modeli tablic/OCR i pomiarów recall. |
| WF-12..14 | Oddzielne ASR/PII/audio; kontrolowane ASR tylko fixture, regex PII, faktyczna cisza i prototypowy pitch-shift. Brak modelu PL/EN i odporności na re-identyfikację. |
| WF-15..17 | Reporter nadal placeholder/UNCERTAIN, bez automatycznego wyłączenia twarzy/głosu; rozbieżności pozostają otwarte. |
| WF-18 | Pierwszy rzeczywisty wynik MP4/H264/AAC lub MP3 na obsługiwanym fixture, raport zdarzeń i adapterów; to draft IN_REVIEW, nie wynik zatwierdzony. |
| WF-22, NFW-17 | Worker i dostęp do preview blokują brak/awarię/niezgodność wyniku; brak bezpiecznego passthrough oryginału. Live nadal poza zakresem. |
| WF-23..25 | Player, timeline i zdarzenia; korekty tylko w lokalnym modelu UI, bez zapisu/przeliczenia pliku, zatem WF-24/25 nie są ukończone. |
| WF-26..27 | Brak akceptacji/eksportu; żadna awaria nie tworzy APPROVED/EXPORTED. |
| WF-30, NFW-10..11 | Oryginały i drafty szyfrowane, raw tylko tmpfs, preview po auth/owner/retencji i pełnej weryfikacji GCM. Produkcyjne klucze/swap/rotacja nadal nieukończone. |
| WF-32..35, NFW-13..14 | Statusy/historia/terminy/audyt rozwinięte; brak pełnego kasowania i produkcyjnej niezmienialności audytu. |
| WF-19..21/29/36, NFW-01..07/18..19 | Brak RTSP, benchmarku jakości i sprzętu; nie deklarujemy recall/WER/4K/15s. |
| NFW-15/16/20..22 | Rozwijane testy UI/lifecycle/awarii, osobne lokalne adaptery; brak pełnego audytu WCAG i testów wszystkich Must całego systemu. |

Poniższe aktualizacje S2/S1 zachowano historycznie; raport bieżącego sprintu znajduje się w reports/sprint-03/.

## Aktualizacja Sprint 02 (2026-12-09)

| Wymagania | Status S2 | Dowód / ograniczenie |
|---|---|---|
| WF-01..03; NFW-11..12 | Implementacja demo | Hasło+TOTP, sesje/CSRF/RBAC i właściciel zadania. Brak produkcyjnego enrollmentu/resetu kont, HTTPS i pełnego hardeningu. |
| WF-04, WF-15..17 | Placeholder/interfejs | Wybrany profil demo zapisany w zadaniu; nie jest biometrią ani automatycznym wyłączeniem reportera. |
| WF-05..08; NFW-08 | Import i walidacja serwerowa | MP4/MOV/MP3, rzeczywiste sygnatury/strumienie, limity 30 min/720p–4K i kodeki, zapis cech. Limit prototypu 256 MiB, jeden import i ograniczony decode smoke. |
| WF-09 | Baseline częściowy | Rzeczywista detekcja twarzy OpenCV, bez trackingu/pipeline'u i potwierdzonego recall. |
| WF-10..14, WF-18 | Niewdrożone | Adaptery OCR/tablic sygnalizują brak implementacji. Brak ASR, redakcji głosu i końcowego wyniku. |
| WF-22; NFW-17 | Import fail-closed | Przyjęty plik SAFE_BLOCKED, brak udostępniania oryginału/wyniku. Nie przetestowano awarii live. |
| WF-23..27 | Poza S2 | Brak osi czasu, korekt, akceptacji i eksportu. |
| WF-30; NFW-10 | Fundament wdrożony | AES-256-GCM oryginału, zaszyfrowane TOTP, plaintext tylko RAM/tmpfs, klucz poza wolumenem i Git. Swap/produkcja/rotacja pozostają ograniczeniem. |
| WF-31 | Poza S2 | Nie ma odzyskiwania oryginału ani endpointu odszyfrowania. |
| WF-32..34; NFW-14 | Częściowo | Retencja konfiguracyjna i widoczny expires_at/status, brak kompletnego kasowania. |
| WF-35; NFW-13 | Częściowo | Zdarzenia auth/importu w AuditEvent bez treści/sekretów; brak produkcyjnej niezmienialności audytu. |
| NFW-15, NFW-16, NFW-20..22 | Rozwinięte | Formularze/fokus, błędy fail-safe, testy auth/importu i niezależne lokalne adaptery. Nie deklarujemy pełnego WCAG ani testów każdego Must całego systemu. |
| WF-19..21, WF-28..29, WF-36; NFW-01..07, NFW-18..19 | Poza S2 / niezmierzone | Brak RTSP, pełnego monitoringu i oznaczonego zbioru jakości/performance. |

Poniższe mapowanie zachowuje stan historyczny S1; aktualne dowody S2 znajdują się w reports/sprint-02/report.md.

Źródło: dostarczona DIW, §6 (WF/NFW), §11 (testy akceptacyjne). „Fundament” oznacza część techniczną, nie spełnienie wymagania.

| Wymagania | Status S1 | Dowód / luka |
|---|---|---|
| WF-01, WF-03; NFW-11..12 | Poza S1 | Brak auth/MFA/RBAC; demo nie daje dostępu do danych. |
| WF-02 | Fundament | Role i model User; brak pełnego zarządzania kontami. |
| WF-04, WF-15..17 | Interfejs / poza S1 | ReporterMatcher i jawny syntetyczny placeholder; brak biometrii i OCR. WF-17 rozbieżność Q-01. |
| WF-05..07; NFW-08 | Spike | FFprobe zawartości syntetycznych MP4/MOV/MP3; brak endpointu uploadu i pełnego odbioru profili 4K/H.265. |
| WF-08..14, WF-18 | Kontrakty / poza S1 | Typy danych, brak detekcji, ASR, redakcji i muxowania zanonimizowanego wyniku. |
| WF-19..21, WF-29; NFW-07 | Poza S1 | Brak RTSP i pomiarów 15 s. |
| WF-22; NFW-17 | Fundament | Demo processor blokuje wynik; brak całego pipeline'u i awarii live. |
| WF-23..28, WF-34 | Shell / kontrakt | Dashboard pusty, enum statusów i model zadań; brak timeline/korekt/akceptacji/eksportu/statystyk. |
| WF-30..31; NFW-10 | Poza S1 | Brak magazynu i AES/MFA/odzyskania. Nie przyjmujemy realnych mediów. |
| WF-32..33; NFW-14 | Fundament | Walidowana konfiguracja retencji; brak UI ADMIN, kasowania i obsługi błędów usunięcia. Q-02. |
| WF-35; NFW-13 | Fundament | Model AuditEvent i migracja, brak audytu operacji biznesowych i ochrony przed edycją. |
| WF-36; NFW-01..06, NFW-18..19 | Nie zmierzono | Brak oznaczonego zbioru, ML i serwera referencyjnego. Zero deklaracji jakości. |
| NFW-09 | Niespełnione w dev | HTTP loopback; TLS wymagany przed wdrożeniem. Q-05. |
| NFW-15 | Częściowo | Semantyczny GUI, fokus, dostępne stany; brak pełnego audytu WCAG/czytnika. |
| NFW-16 | Fundament | Błędy DB/probe obsłużone, brak całego pipeline'u. |
| NFW-20..21 | Fundament | Moduły lokalne i rozdzielone; brak usług chmurowych do przetwarzania. |
| NFW-22 | Częściowo | Testy zakresu S1; nie wszystkie Must mają implementację ani test akceptacyjny. |
| NFW-23..24 | W trakcie | Syntetyczne fixture i inwentarz licencji; decyzje prawne klienta i pełny audyt zależności pozostają. |

Testy T-01..22 DIW pozostają kryteriami systemowymi. Testy S1 nie są ich pełnym wykonaniem. Realne wyniki poleceń i braki są w raporcie sprintu.
