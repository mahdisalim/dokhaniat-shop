#!/usr/bin/env bash
# Logical dump plus a physical base backup and WAL archive for wallet PITR.
set -euo pipefail
umask 077
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
MODE="full"
DRY_RUN=false
OUT=""
while (( $# )); do
  case "$1" in
    --wal-only) MODE="wal-only" ;;
    --dry-run) DRY_RUN=true ;;
    --*) echo "unknown option: $1" >&2; exit 2 ;;
    *) OUT="$1" ;;
  esac
  shift
done
OUT="${OUT:?usage: wallet-backup.sh [--wal-only] [--dry-run] OUTPUT_DIRECTORY}"
mkdir -p "$OUT"

ENV_FILE="${WALLET_ENV_FILE:-${BACKUP_ENV_FILE:-$ROOT_DIR/.env}}"
envval() {
  local key="$1" value
  if [[ -v "$key" ]]; then printf '%s' "${!key}"; return; fi
  grep -E "^${key}=" "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- || true
}
PREFIX="$(envval CONTAINER_PREFIX)"
PREFIX="${PREFIX:-mkt}"
CONTAINER="${PREFIX}-wallet-postgres"
if [[ "$DRY_RUN" == true ]]; then
  retention_enabled="$(envval WALLET_WAL_RETENTION_ENABLED)"
  retention_enabled="${retention_enabled:-false}"
  WALLET_WAL_RETENTION_ENABLED="$retention_enabled" \
  WALLET_BACKUP_ROOT="${WALLET_BACKUP_ROOT:-${BACKUP_DIR:-$ROOT_DIR/backups}}" \
    "$ROOT_DIR/scripts/wallet-wal-retention.sh" --dry-run "$CONTAINER" "$OUT"
  exit 0
fi
PGUSER_="$(envval WALLET_POSTGRES_USER)"
PGUSER_="${PGUSER_:-marketplace}"
PGPASSWORD_="$(envval WALLET_POSTGRES_PASSWORD)"
[[ -n "$PGPASSWORD_" ]] || { echo "WALLET_POSTGRES_PASSWORD is required for wallet backup" >&2; exit 1; }
[[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" == true ]] || {
  echo "wallet PostgreSQL container is not running: $CONTAINER" >&2; exit 1;
}

# Reserve space on the output filesystem; this is a floor, not a size prediction.
min_free_kb="${BACKUP_MIN_FREE_KB:-1048576}"
[[ "$min_free_kb" =~ ^[0-9]+$ ]] || { echo "BACKUP_MIN_FREE_KB must be an integer" >&2; exit 1; }
free_kb="$(df -Pk "$OUT" | awk 'NR == 2 {print $4}')"
[[ "$free_kb" =~ ^[0-9]+$ ]] && (( free_kb >= min_free_kb )) || {
  echo "insufficient or unknown free space on the backup destination; previous backups and WAL remain unchanged" >&2; exit 1;
}

# Stage only compressed output on the destination filesystem, not the host /tmp.
# Refuse to replace any earlier backup or WAL snapshot.
for artifact in wallet.sql.gz wallet-base.tar.gz wallet-wal.tar.gz wallet-backup-metadata.txt; do
  [[ ! -e "$OUT/$artifact" ]] || { echo "refusing to overwrite existing $OUT/$artifact; use a new directory" >&2; exit 1; }
done
TMP="$(mktemp -d "$OUT/.wallet-backup.XXXXXX")"
REMOTE_BASE=""
cleanup() {
  if [[ "$REMOTE_BASE" =~ ^/tmp/wallet-base\.[A-Za-z0-9]+$ ]]; then
    docker exec "$CONTAINER" rm -rf -- "$REMOTE_BASE" >/dev/null 2>&1 || true
  fi
  rm -rf -- "$TMP"
}
trap cleanup EXIT

stream_wal() {
  # gzip runs on the host: no uncompressed copy in host /tmp and caller owns output.
  if ! docker exec -u 0 "$CONTAINER" tar cf - -C /var/lib/postgresql/wal-archive . | gzip -6 > "$TMP/wallet-wal.tar.gz"; then
    echo "WAL archive read failed or destination is full; previous backups and WAL were left unchanged" >&2
    return 1
  fi
}
publish() {
  local name
  for name in "$@"; do
    # Hard link fails rather than replacing an existing artifact, including on races.
    ln "$TMP/$name" "$OUT/$name" || { echo "cannot publish $name without overwriting existing backup" >&2; return 1; }
  done
}

if [[ "$MODE" == wal-only ]]; then
  wal_file="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
    "SELECT COALESCE(last_archived_wal, '') FROM pg_stat_archiver" | tr -d '[:space:]')"
  [[ -n "$wal_file" ]] || { echo "wallet has no archived WAL segments" >&2; exit 1; }
  stream_wal
  printf 'postgres_image=postgres:16-alpine\nwal_archived_through=%s\n' "$wal_file" > "$TMP/wallet-backup-metadata.txt"
  chmod 600 "$TMP/wallet-wal.tar.gz" "$TMP/wallet-backup-metadata.txt"
  publish wallet-wal.tar.gz wallet-backup-metadata.txt
  echo "wallet WAL snapshot created in $OUT through $wal_file; prior snapshots were not changed"
  exit 0
fi

docker exec "$CONTAINER" pg_dump -U "$PGUSER_" --no-owner wallet | gzip -6 > "$TMP/wallet.sql.gz"
dump_head="$( (gzip -dc "$TMP/wallet.sql.gz" 2>/dev/null || true) | head -c 4096 || true)"
[[ "$dump_head" == *"PostgreSQL database dump"* ]] || { echo "bad dump: wallet" >&2; exit 1; }

REMOTE_BASE="$(docker exec "$CONTAINER" mktemp -d /tmp/wallet-base.XXXXXX)"
[[ "$REMOTE_BASE" =~ ^/tmp/wallet-base\.[A-Za-z0-9]+$ ]] || { echo "unexpected temporary base directory" >&2; exit 1; }
base_started_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
docker exec -e PGPASSWORD="$PGPASSWORD_" "$CONTAINER" \
  pg_basebackup -h 127.0.0.1 -U "$PGUSER_" -D "$REMOTE_BASE" -Fp -X stream
base_finished_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
restore_point_before="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
  "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')" | tr -d '[:space:]')"
wal_file="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
  "SELECT pg_walfile_name(pg_create_restore_point('wallet_backup'))" | tr -d '[:space:]')"
restore_point_after="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
  "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')" | tr -d '[:space:]')"
docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -c "SELECT pg_switch_wal()" >/dev/null
archived=false
for _ in $(seq 1 60); do
  last_archived="$(docker exec "$CONTAINER" psql -U "$PGUSER_" -d wallet -tAc \
    "SELECT COALESCE(last_archived_wal, '') FROM pg_stat_archiver")"
  if [[ "$last_archived" == "$wal_file" ]]; then archived=true; break; fi
  sleep 1
done
[[ "$archived" == true ]] || { echo "wallet WAL archiving did not finish in time" >&2; exit 1; }

# The container reads its own data; only compressed archives cross to the host.
if ! docker exec -u 0 "$CONTAINER" tar cf - -C "$REMOTE_BASE" . | gzip -6 > "$TMP/wallet-base.tar.gz"; then
  echo "wallet base archive read failed or destination is full; previous backups and WAL were left unchanged" >&2
  exit 1
fi
stream_wal
chmod 600 "$TMP/wallet.sql.gz" "$TMP/wallet-base.tar.gz" "$TMP/wallet-wal.tar.gz"
cat > "$TMP/wallet-backup-metadata.txt" <<EOF
postgres_image=postgres:16-alpine
base_backup_started_at=$base_started_at
base_backup_finished_at=$base_finished_at
restore_point_name=wallet_backup
restore_point_observed_before=$restore_point_before
restore_point_observed_after=$restore_point_after
wal_archived_through=$wal_file
EOF
chmod 600 "$TMP/wallet-backup-metadata.txt"
publish wallet.sql.gz wallet-base.tar.gz wallet-wal.tar.gz wallet-backup-metadata.txt
echo "wallet logical, base, and WAL backups created in $OUT"

# WAL retention is a separate manual operation; backup never deletes WAL.
