# API - fundament sprintu 1

Python 3.12+. Instalacja: `python -m pip install -e "backend[dev]"` z katalogu repo.
Start: `python -m uvicorn reporterswatch_api.main:app --port 8000 --no-access-log`.
Domyślny adres PostgreSQL jest wyłącznie lokalną konfiguracją demonstracyjną.
Docelowo użyj `RW_DATABASE_URL=postgresql+psycopg://...` i uruchom
`python -m alembic -c backend/alembic.ini upgrade head` przed startem.
Compose wykonuje migrację automatycznie.

- `/health` zawsze 200 z faktycznym wynikiem zapytania DB; brak DB daje `degraded`.
- `/ready` daje 503 przy braku DB. Diagnostyka nie ujawnia błędu sterownika ani sekretów.
- `/jobs` to zawsze pusta lista demonstracyjna. Nie odczytuje rzeczywistych zadań.
- `/contract` pokazuje wersję, role i statusy; `/docs` prezentuje OpenAPI.
- Brak logowania, MFA, RBAC, uploadu, odzyskiwania, eksportu, szyfrowania i retencji plików.
  `RW_ENV=production` jest celowo odrzucane do wdrożenia wymaganych zabezpieczeń.
- Redis jest skonfigurowany dla przyszłego RQ, ale w tym sprincie API go nie używa.

Przykładowe konta: po migracji ustaw `RW_ENV=dev`, `RW_ENABLE_DEV_ACCOUNTS=true`
i uruchom `python -m reporterswatch_api.dev_accounts`. Powstaną trzy nieaktywne
tożsamości `demo-editor`, `demo-admin`, `demo-original_recovery` bez haseł i sekretów MFA.
Nie umożliwiają zalogowania. Seed jest idempotentny i niedostępny poza dev.

Testy: `python -m pytest -c backend/pyproject.toml backend/tests -q`.
Opcjonalna integracja PostgreSQL wymaga `RW_TEST_DATABASE_URL` wskazującego osobną,
jednorazową bazę testową; test migruje ją do head i nie usuwa istniejących danych.
Bez tej zmiennej test PostgreSQL jest jawnie SKIP, a migracja up/down sprawdzana na SQLite.
SQLite dopuszczone jest tylko przy `RW_ENV=test`; nie zastępuje PostgreSQL w aplikacji.

Lint: `python -m ruff check backend`; format: `python -m ruff format --check backend`.
Generowanie kontraktu: `PYTHONPATH=backend/src python -m reporterswatch_api.export_contract contracts`
(PowerShell: `$env:PYTHONPATH='backend/src'` przed komendą Python).
Test porównuje dokładnie wygenerowany schemat i statusy z plikami wersjonowanymi.

Windows w tej sesji blokował natywny moduł SQLAlchemy. Instalacja źródłowa
`python -m pip install --force-reinstall --no-deps --no-binary sqlalchemy sqlalchemy==2.1.9`
dała czysto pythonowy wheel i umożliwiła testy. Sandbox blokował socketpair asyncio;
testy HTTP wykonano poza sandboxem, bez zmiany kodu aplikacji.
