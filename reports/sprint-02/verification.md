# Polecenia integracyjne Sprintu 2

Z root repo wykonano configure_dev, Compose build/up z --wait, lint/format Python, kontenerowy pytest całego repo oraz frontendowe api:check/format/lint/test/build i Playwright. Wyniki znajdują się w report.md i artifacts/.

## Izolowany PostgreSQL i wszystkie testy Python

Utworzono nową losowo nazwaną bazę rw_sprint02_final_<id> przez `docker compose exec -T db createdb -U reporterswatch <nazwa>`. Po testach polecenie dropdb usuwało tylko tę nową bazę. W kontenerze testowym wyłączono bootstrap dev i nadpisano entrypoint, aby testy nie uruchamiały serwera ani nie zmieniały kont aplikacji.

```powershell
docker compose run --rm -T --no-deps --entrypoint sh `
  -e RW_ENABLE_DEV_ACCOUNTS=false -e RW_CI_DATABASE_NAME=<jednorazowa-baza> `
  -v 'C:/Users/macie/Documents/ChatGPT/ReportersWatch:/workspace:ro' `
  api -c 'pip install --target /run/reporterswatch-tmp/testdeps pytest==9.2.0 httpx==0.28.1 >/run/reporterswatch-tmp/pip.log && PYTHONPATH=/run/reporterswatch-tmp/testdeps:/workspace/backend/src:/workspace/media_core/src python /workspace/tmp/sprint02_run_tests.py'
```

Helper tmp/sprint02_run_tests.py był lokalnym niesekretnym skryptem integracyjnym. Nie jest wymagany w normalnym użyciu repo; jego treść:

```python
import os
import pytest
os.environ['RW_TEST_DATABASE_URL'] = (
    os.environ['RW_DATABASE_URL'].rsplit('/', 1)[0] + '/' + os.environ['RW_CI_DATABASE_NAME']
)
raise SystemExit(pytest.main([
    '-p', 'no:cacheprovider', '/workspace/backend/tests', '/workspace/media_core/tests',
    '/workspace/scripts/tests', '-ra',
]))
```

Nie zapisywano ani nie wypisywano DSN z hasłem. Końcowo 89 PASS, zero SKIP, 3 ostrzeżenia deprecacji; wszystkie testy zachowane.

## Kontrola procesu/buforów

Odczytano `/proc/1/status` kontenera API: uvicorn UID/GID1000. `docker compose exec api id` domyślnie odczytuje uprawnienia osobnego procesu administracyjnego i nie jest dowodem uprawnień serwera. Odczyt `/proc/mounts` potwierdził tmpfs /run/reporterswatch-tmp (UID1000) i /var/cache/nginx (UID101), rozmiar po512MiB, mode0700. Nie ujawniano środowiska procesu ani sekretów.

## Audyt sekretów i plików

Prywatne `.env` i secrets/demo-accounts.json są ignorowane. Zestaw plików do audytu buduje się z `git ls-files --cached --others --exclude-standard`, bez katalogów ignorowanych. Raport nie zawiera konfiguracji kont. Wynik kontroli treści sekretów i Gitleaks zapisano w artifacts/security-check.txt; brak detekcji nie zastępuje pełnego audytu produkcyjnego.
