# Otwarte kwestie i rozbieżności

Data przeglądu: 2026-11-25. Poniższe kwestie zachowujemy do jawnej decyzji; brak implementacji nie jest akceptacją wymagania.

Aktualizacja Sprint 02: 2026-12-09. Zachowano wszystkie kwestie S1; wdrożenie demonstracyjnego MFA/importu nie zamyka pytań o wymagania docelowe.

Aktualizacja Sprint 03: 2026-12-10. Dodanie chronionego draftu i RQ nie zamyka jakości modeli, retencji, TLS, biometrii ani odzyskiwania.

Aktualizacja Sprint 04: 2026-12-13. Implementacja wersjonowanych korekt, akceptacji/eksportu, odzyskania wszystkich ról i lokalnego kasowania zastępuje techniczny stan S3 opisany w Q-13/Q-17/Q-18. Zachowujemy historyczne wpisy oraz rozbieżności DIW Q-01..Q-06. Nie uznajemy demonstracyjnych testów za odbiór wymagań produkcyjnych.

| ID S4 | Kwestia / aktualny stan | Następny krok |
|---|---|---|
| Q-21 | Audyt odzyskania zapisuje SHA256 uzasadnienia, nie jego treść, aby nie gromadzić PII | Potwierdzić, czy klient wymaga odczytu uzasadnienia; ewentualnie osobny szyfrowany dostęp z retencją. |
| Q-22 | Retencja zmieniana przez ADMIN dotyczy nowych importów; nie wydłuża istniejących terminów | Uzgodnić ewentualne skracanie istniejących zadań i politykę awarii hosta. |
| Q-23 | Beta korzysta z kontrolowanych twarzy/OCR/ASR i ręcznej tożsamości reportera na własnym fixture | Wymienić adaptery po benchmarku. Nie pokazywać tej ścieżki jako automatycznej biometrii. |
| Q-24 | Bramka eksportu nie zapobiega kopiowaniu preview przez uprawnionego redaktora | To workflow akceptacji, bez gwarancji DLP. Uzgodnić docelowy model dystrybucji. |

| ID | Źródło / problem | Decyzja prototypowa lub następny krok |
|---|---|---|
| Q-01 | DIW WF-17 oraz §1.4 wymagają domyślnego maskowania danych reportera; prompt dopuszcza znany podpis | Zaprojektować jawną whitelistę podpisu, potwierdzić z klientem zakres wyjątku. Nie implementowano OCR. |
| Q-02 | DIW WF-32 wymaga osobnych retencji; prompt jednej polityki | W prototypie jedna wartość 24 h, zakres 5 s–7 dni. Potwierdzić zgodność przed odbiorem WF-32. |
| Q-03 | DIW T-02 odrzuca odzyskanie przez redaktora, prompt uprawnia wszystkie trzy role | Plan: każda rola + ponowne MFA + uzasadnienie + audyt. Zaktualizować scenariusz T-02 po decyzji klienta. |
| Q-04 | DIW §7.3 rozmycie/pikselizacja i neutralny głos syntetyczny vs prompt czarne maski/pitch-shift | Jawne ograniczenie prototypu; pitch-shift nie gwarantuje anonimowości. Brak implementacji ML/audio w S1. |
| A-01..03 | RTSP, format wyniku, kodeki audio | Prompt ustala RTSP in/out, MP4/H.264/AAC i MP3, wejściowe AAC; sprawdzić profile transportu i nietypowe pliki klienta. |
| A-04 | Brak wiarygodnego profilu głosu | Syntetyczny sygnał jest wyłącznie placeholderem. Wymagana procedura manualna/wiarygodny model i testy. |
| A-05..07 | Wyjątek podpisu oraz definicje jakości | Zob. Q-01; roboczo recall i osobny WER <=10%. Uzgodnić zbiór, adnotacje i sposób liczenia poprawnej maski. |
| A-08 | Próg odporności na re-identyfikację | Klient musi określić akceptowalny wynik ataku. |
| A-09..10 | Retencja, role, podwójna akceptacja | Zob. Q-02/Q-03; dodatkowa akceptacja odzyskania nie jest przyjęta w prototypie. |
| A-11 | Sprzęt referencyjny CPU/GPU/RAM/sieć | Nie wskazano; nie ma pomiarów 4K, recall ani 15 s. |
| A-12..14 | Obciążenie, akceptacja, maski | Prompt: jeden offline + jeden live, osobna akceptacja każdego pliku, czarne maski. Zweryfikować w późniejszych sprintach. |
| A-15 | Podstawa prawna, DPIA i polityka danych | Odpowiada klient; S1 używa tylko danych syntetycznych. |
| Q-05 | DIW NFW-09 HTTPS i szyfrowanie między komponentami | Compose S1 to HTTP na loopback i izolowana sieć dev bez prawdziwych mediów. TLS/certyfikaty przed rzeczywistymi danymi i wdrożeniem. |
| Q-06 | Licencje wag modeli/kodeków i zależności | Brak wybranego ML. Inwentarz zależności nie zastępuje przeglądu transitive dependencies i dystrybucji FFmpeg. |
| Q-07 | Brak silnika Docker podczas początkowej inspekcji | Rozwiązane technicznie: Docker Desktop uruchomiony, Compose PASS. Zastane kontenery wymusiły osobny projekt reporterswatch-sprint01 oraz porty 8081/8001. Zachowano starszy wolumen. |
| Q-08 | Limit pamięci importu S2: 256 MiB i jeden upload naraz | Jawne ograniczenie prototypu; nie wszystkie 30-minutowe/4K materiały zmieszczą się w limicie. Docelowy streaming/spool szyfrowany i budżet zasobów pozostają do ustalenia; nie zmieniamy WF-06/NFW-08. |
| Q-09 | Plaintext dla walidacji wymaga RAM-backed bufora | Pokaz przez Compose Linux i tmpfs. Bez bezpiecznego bufora backend blokuje upload; nie stosujemy cichego fallbacku do trwałego dysku Windows. Swap hosta wymaga osobnego zabezpieczenia przed realnymi danymi. |
| Q-10 | OpenCV Haar baseline i brak danych jakościowych | Detektor nie rozpoznaje reportera, pomija profile/okluzje i nie spełnia wykazanego recall. Wybrać detektor po benchmarku na niezależnym opisanym zbiorze. |
| Q-11 | Konta/secrets demonstracyjne i produkcyjny hardening | Bootstrap wyłącznie dev, bez UI zarządzania/enrollmentu/resetu MFA i bez magazynu kluczy produkcyjnych. HTTP loopback i pliki lokalne nie zastępują TLS, rotacji/backupów kluczy oraz procedur administracyjnych. |
| Q-12 | Walidacja kontenera i ograniczony decode smoke | Odczyt nagłówków/strumieni i krótkiego dekodowania nie gwarantuje braku uszkodzenia późniejszych klatek. Pełne przetwarzanie ma odrzucać późne błędy fail-closed. |
| Q-14 | Zamknięty profil kontenerów i limit 8 ścieżek | S2 odrzuca napisy/timecode/cover art i nieznane marki ftyp. To konserwatywny profil demonstracyjny; uzgodnić obsługę rzeczywistych wariantów klienta przed deklaracją pełnej kompatybilności. |
| Q-13 | expires_at a automatyczne usuwanie | S2 zapisuje termin retencji, ale nie deklaruje jeszcze kompletnego schedulera kasowania/audytu błędów. Przed prawdziwymi danymi wymagane ukończenie WF-33/NFW-14. |
| Q-15 | Budżet przetwarzania offline S3 | Pierwszy pipeline ma jawny limit klatek i zdekodowanych danych w pamięci/tmpfs; dłuższy/większy przyjęty plik może zostać zablokowany zamiast dać draft. Nie zmieniamy wymagania 30min/4K; wymagane dalsze strumieniowanie i pomiary. |
| Q-16 | OCR/ASR i detekcja w demonstracji | Kontrolowane adaptery fixture uruchamiane tylko po zgodności SHA256 z kanonicznym syntetycznym filmem. To nie jest automatyczna detekcja/OCR/transkrypcja dowolnego materiału. Brak adaptera skutkuje blokadą. |
| Q-17 | Korekty masek w S3 | Lokalny model UI nie zmienia pliku ani serwerowej wersji. Zapis, przeliczenie, audyt i ponowna akceptacja są zakresem S4; UI musi to wyraźnie opisywać. |
| Q-18 | Chroniony draft a publikacja | Endpoint preview daje uprawnionemu użytkownikowi dane do review, bez endpointu eksportu/akceptacji. Podgląd przeglądarkowy nie stanowi mechanizmu DLP zapobiegającego samodzielnemu kopiowaniu przez uprawnionego odbiorcę. |
| Q-19 | Pierwszy pipeline offline i czas obrazu | S3 wymaga zgodności bazowej/średniej liczby klatek (CFR), ma limity raw/klatek i ograniczony profil strumieni. VFR i większe materiały wymagają osobnego bezpiecznego rozwiązania oraz pomiarów. |
| Q-20 | Awaria procesu i Redis | RQ ma trwałą kolejkę i kontrolowane callbacki, ale pełne odzyskiwanie po utracie hosta, sprzątanie osieroconych plików i rekonsyliacja utkniętych stanów wymagają dalszej pracy. |
