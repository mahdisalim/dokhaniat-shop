#!/usr/bin/env bash
# Restore from a backup directory created by scripts/backup.sh
# (backups/daily/<stamp> or backups/weekly/<stamp>; plain .sql dirs also work).
# Monthly drill: restore into a scratch postgres container, never over live data.
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"
SRC="${1:-}"
if [[ -z "$SRC" || ! -d "$SRC" ]]; then
  echo "Usage: $0 <backup-dir>" >&2
  exit 1
fi

echo "Restoring databases from $SRC"
for db in auth catalog orders payments notifications club; do
  if [[ -f "$SRC/$db.sql.gz" ]]; then CAT=(zcat "$SRC/$db.sql.gz");
  elif [[ -f "$SRC/$db.sql" ]]; then CAT=(cat "$SRC/$db.sql");
  elif [[ "$db" == notifications || "$db" == club ]]; then echo "No $db dump in $SRC (older or optional backup); skipping"; continue;
  else echo "Missing $SRC/$db.sql(.gz)" >&2; exit 1; fi
  docker compose exec -T postgres psql -U "${POSTGRES_USER:-marketplace}" -d postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$db' AND pid <> pg_backend_pid();" || true
  docker compose exec -T postgres psql -U "${POSTGRES_USER:-marketplace}" -d postgres -c "DROP DATABASE IF EXISTS $db;"
  docker compose exec -T postgres psql -U "${POSTGRES_USER:-marketplace}" -d postgres -c "CREATE DATABASE $db;"
  "${CAT[@]}" | docker compose exec -T postgres psql -U "${POSTGRES_USER:-marketplace}" -d "$db"
done

if [[ -f "$SRC/media.tar.gz" ]]; then
  echo "Restoring media"
  docker run --rm -v "${MEDIA_VOLUME:-marketplace_media}":/data -v "$SRC":/in alpine \
    sh -c "rm -rf /data/*; tar xzf /in/media.tar.gz -C /data"
fi

echo "Restore complete. Restart services: docker compose up -d"
