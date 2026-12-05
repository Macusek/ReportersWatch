# Otwarte kwestie i rozbieżności

Data przeglądu: 2026-11-25. Poniższe kwestie zachowujemy do jawnej decyzji; brak implementacji nie jest akceptacją wymagania.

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
