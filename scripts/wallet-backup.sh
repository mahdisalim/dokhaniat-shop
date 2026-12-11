#!/usr/bin/env bash
# Logical dump plus a physical base backup and WAL archive for wallet PITR.
set -euo pipefail
umask 077
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:?usage: wallet-backup.sh OUTPUT_DIRECTORY}"
mkdir -p "$OUT"

ENV_FILE="${WALLET_ENV_FILE:-${BACKUP_ENV_FILE:-$ROOT_DIR/.env}}"
envval() {
  local key="$1" value
  value="${!key:-}"
  if [[ -n "$value" ]]; then printf '%s' "$value"; return; fi
  grep -E "^${key}=" "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- || true
}
PREFIX="$(envval CONTAINER_PREFIX)"
PREFIX="${PREFIX:-mkt}"
CONTAINER="${PREFIX}-wallet-postgres"
PGUSER_="$(envval WALLET_POSTGRES_USER)"
PGUSER_="${PGUSER_:-marketplace}"
PGPASSWORD_="$(envval WALLET_POSTGRES_PASSWORD)"
[[ -n "$PGPASSWORD_" ]] || { echo "WALLET_POSTGRES_PASSWORD is required for wallet backup" >&2; exit 1; }
[[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" == true ]] || {
  echo "wallet PostgreSQL container is not running: $CONTAINER" >&2; exit 1;
}

TMP="$(mktemp -d "${TMPDIR:-/tmp}/wallet-backup.XXXXXX")"
REMOTE_BASE="/tmp/wallet-base-$(date -u +%Y%m%d%H%M%S)-$$"
cleanup() {
  docker exec "$CONTAINER" rm -rf -- "$REMOTE_BASE" >/dev/null 2>&1 || true
  rm -rf -- "$TMP"
}
trap cleanup EXIT

docker exec "$CONTAINER" pg_dump -U "$PGUSER_" --no-owner wallet | gzip -6 > "$OUT/wallet.sql.gz"
dump_head="$( (gzip -dc "$OUT/wallet.sql.gz" 2>/dev/null || true) | head -c 4096 || true)"
[[ "$dump_head" == *"PostgreSQL database dump"* ]] || { echo "bad dump: wallet" >&2; exit 1; }

base_started_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
docker exec -e PGPASSWORD="$PGPASSWORD_" "$CONTAINER" \
  pg_basebackup -h 127.0.0.1 -U "$PGUSER_" -D "$REMOTE_BASE" -Fp -X stream
base_finished_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
wal_file="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
  "SELECT pg_walfile_name(pg_create_restore_point('wallet_backup'))")"
docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -c "SELECT pg_switch_wal()" >/dev/null
archived=false
for _ in $(seq 1 60); do
  last_archived="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
    "SELECT COALESCE(last_archived_wal, '') FROM pg_stat_archiver")"
  if [[ "$last_archived" == "$wal_file" ]]; then archived=true; break; fi
  sleep 1
done
[[ "$archived" == true ]] || { echo "wallet WAL archiving did not finish in time" >&2; exit 1; }

mkdir "$TMP/base" "$TMP/wal"
docker cp "$CONTAINER:$REMOTE_BASE/." "$TMP/base/"
docker cp "$CONTAINER:/var/lib/postgresql/wal-archive/." "$TMP/wal/"
tar czf "$OUT/wallet-base.tar.gz" -C "$TMP/base" .
tar czf "$OUT/wallet-wal.tar.gz" -C "$TMP/wal" .
chmod 600 "$OUT/wallet.sql.gz" "$OUT/wallet-base.tar.gz" "$OUT/wallet-wal.tar.gz"
cat > "$OUT/wallet-backup-metadata.txt" <<EOF
postgres_image=postgres:16-alpine
base_backup_started_at=$base_started_at
base_backup_finished_at=$base_finished_at
wal_archived_through=$wal_file
EOF
chmod 600 "$OUT/wallet-backup-metadata.txt"
echo "wallet logical, base, and WAL backups created in $OUT"
