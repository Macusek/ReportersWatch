#!/bin/sh
set -eu
umask 077
alembic upgrade head
if [ "${RW_ENABLE_DEV_ACCOUNTS:-false}" = "true" ]; then
  python -m reporterswatch_api.dev_accounts
fi
mkdir -p "${RW_STORAGE_DIR:-/var/lib/reporterswatch}"
chown appuser:appuser "${RW_STORAGE_DIR:-/var/lib/reporterswatch}"
chmod 700 "${RW_STORAGE_DIR:-/var/lib/reporterswatch}"
export RW_ENABLE_DEV_ACCOUNTS=false
if [ "${1:-}" = "worker" ]; then
  exec gosu appuser python -m reporterswatch_api.worker
fi
exec gosu appuser uvicorn reporterswatch_api.main:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log --log-level critical
