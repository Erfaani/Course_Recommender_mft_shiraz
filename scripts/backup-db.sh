#!/usr/bin/env bash
# Dump the PostgreSQL database to ./backups/, keeping the newest 14 dumps.
#
#   ./scripts/backup-db.sh
#
# Run from the repository root on the VPS. Restore instructions are in
# DEPLOYMENT_FA.md. The vector index is not backed up: `manage.py reindex`
# rebuilds it from the database.
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p backups
stamp=$(date +%Y%m%d-%H%M%S)
file="backups/db-${stamp}.dump"

# -Fc: compressed custom format, restorable with pg_restore.
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$file"
echo "wrote $file ($(du -h "$file" | cut -f1))"

ls -1t backups/db-*.dump | tail -n +15 | xargs -r rm --
