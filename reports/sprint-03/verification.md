# Polecenia integracyjne Sprintu 3

## Pełny Linux/PostgreSQL/Redis

Nowa baza rw_sprint03_<losowy id> utworzona przez `docker compose exec -T db createdb -U reporterswatch <baza>`; po testach dropdb usuwał tylko tę nową bazę. Redis testy używają DB15, aplikacja DB0; nie wykonywano FLUSHDB.

```powershell
docker compose run --rm -T --no-deps --entrypoint sh `
  -e RW_ENABLE_DEV_ACCOUNTS=false -e RW_CI_DATABASE_NAME=<jednorazowa-baza> `
  -v 'C:/Users/macie/Documents/ChatGPT/ReportersWatch:/workspace:ro' `
  api -c 'pip install --target /run/reporterswatch-tmp/testdeps pytest==9.2.0 httpx==0.28.1 >/run/reporterswatch-tmp/pip.log && PYTHONPATH=/run/reporterswatch-tmp/testdeps:/workspace/backend/src:/workspace/media_core/src python /workspace/tmp/sprint03_run_tests.py'
```

Lokalny niesekretny helper tmp/sprint03_run_tests.py:

```python
import os
import pytest
os.environ['RW_TEST_DATABASE_URL'] = (
    os.environ['RW_DATABASE_URL'].rsplit('/', 1)[0] + '/' + os.environ['RW_CI_DATABASE_NAME']
)
os.environ['RW_TEST_REDIS_URL'] = os.environ['RW_REDIS_URL'].rsplit('/', 1)[0] + '/15'
raise SystemExit(pytest.main([
    '-p', 'no:cacheprovider', '/workspace/backend/tests', '/workspace/media_core/tests',
    '/workspace/scripts/tests', '-ra',
]))
```

136PASS, zeroSKIP,3warnings. Nie wypisywano DSN/hasła. Repo read-only, tmp i zależności testowe w tmpfs. W zwykłym środowisku odpowiada temu `pytest backend/tests media_core/tests scripts/tests -ra` z osobnymi RW_TEST_DATABASE_URL i RW_TEST_REDIS_URL oraz lokalnymi FFmpeg/FFprobe.

## Rzeczywiste API

Helper tmp/sprint03_api_demo.py odczytał prywatne konto ADMIN lokalnie, obliczył TOTP, założył sesję w pamięci i wysłał SHA-sprawdzony offline-demo.mp4 z trzema cechami. Odpytano stan do IN_REVIEW, pobrano /review, pojedynczy Range oraz cały draft do artefaktu własnego syntetycznego materiału. Logout potwierdził401. Zapisane API-offline-flow nie zawiera cookie/CSRF/hasła/TOTP. Pełny plaintext oryginału nie był pobierany ani zapisywany przez API.

## Procesy/bufory i audyt

Odczyt /proc/1/status potwierdza UID1000 API/worker. Bufory importu/przetwarzania/podglądu są zweryfikowanymi tmpfs; root administracyjnego docker exec nie jest uprawnieniem procesu API. Oryginały/drafty na trwałym wolumenie są szyfrogramami, nie surowymi plikami.

Zestaw plików do kontroli sekretów pochodzi z `git ls-files --cached --others --exclude-standard`; nie obejmuje prywatnego .env/secrets. Gitleaks z redakcją oraz kontrolę zgodności z faktycznymi prywatnymi sekretami zapisano w artifacts/security-check.txt. Brak wykryć nie stanowi pełnego audytu produkcyjnego.
