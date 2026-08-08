#!/usr/bin/env bash
# Container entrypoint: wait for the database, migrate, seed, then exec the app.
#
# `set -euo pipefail` matters here: without it a failed migration would be
# ignored and the API would start against an outdated schema.
set -euo pipefail

log() { printf '{"event":"entrypoint","message":"%s","ts":"%s"}\n' "$1" "$(date -Iseconds)"; }

: "${POSTGRES_HOST:=postgres}"
: "${POSTGRES_PORT:=5432}"
: "${DB_WAIT_TIMEOUT:=90}"

log "waiting for postgres at ${POSTGRES_HOST}:${POSTGRES_PORT}"
deadline=$(( SECONDS + DB_WAIT_TIMEOUT ))
until python - <<'PY'
import os
import sys

import psycopg

try:
    psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ.get("POSTGRES_PORT", 5432)),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
        connect_timeout=3,
    ).close()
except Exception as exc:  # noqa: BLE001
    print(exc, file=sys.stderr)
    sys.exit(1)
PY
do
    if (( SECONDS >= deadline )); then
        log "postgres did not become ready within ${DB_WAIT_TIMEOUT}s"
        exit 1
    fi
    sleep 2
done
log "postgres ready"

log "applying migrations"
python manage.py migrate --noinput

# Idempotent: seeds the questionnaire and the bootstrap administrator. Safe on
# every start (both the `api` and `scheduler` services share this entrypoint),
# which keeps a redeploy from needing manual follow-up steps.
log "seeding baseline data"
python manage.py seed_data

log "starting: $*"
exec "$@"
