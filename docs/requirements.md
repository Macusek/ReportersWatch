# Mapowanie DIW — sprint 01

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
