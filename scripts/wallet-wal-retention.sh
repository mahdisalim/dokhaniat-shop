#!/usr/bin/env bash
# Safely prune archived WAL segments older than the start segment of the oldest
# retained physical wallet base backup. Disabled unless explicitly enabled.
set -euo pipefail

DRY_RUN=false
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=true
  shift
fi
CONTAINER="${1:?usage: wallet-wal-retention.sh [--dry-run] POSTGRES_CONTAINER CURRENT_BACKUP_DIR}"
CURRENT_BACKUP_DIR="${2:?usage: wallet-wal-retention.sh [--dry-run] POSTGRES_CONTAINER CURRENT_BACKUP_DIR}"

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -v WALLET_WAL_RETENTION_ENABLED ]]; then
  enabled="$WALLET_WAL_RETENTION_ENABLED"
else
  ENV_FILE="${BACKUP_ENV_FILE:-$ROOT_DIR/.env}"
  enabled="$(grep -E '^WALLET_WAL_RETENTION_ENABLED=' "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- || true)"
fi
enabled="${enabled,,}"
if [[ "$enabled" != true && "$enabled" != 1 ]]; then
  echo "wallet WAL retention is disabled; archive unchanged"
  exit 0
fi

BACKUP_ROOT="${WALLET_BACKUP_ROOT:-${BACKUP_DIR:-$ROOT_DIR/backups}}"
ARCHIVE_DIR="${WALLET_WAL_ARCHIVE_DIR:-/var/lib/postgresql/wal-archive}"

shopt -s nullglob
backups=("$BACKUP_ROOT"/daily/*/wallet-base.tar.gz "$BACKUP_ROOT"/weekly/*/wallet-base.tar.gz)
shopt -u nullglob
if [[ -f "$CURRENT_BACKUP_DIR/wallet-base.tar.gz" ]]; then
  backups+=("$CURRENT_BACKUP_DIR/wallet-base.tar.gz")
fi
if (( ${#backups[@]} == 0 )); then
  echo "no retained wallet base backups found; WAL archive unchanged"
  exit 0
fi

oldest_started_at=""
oldest_wal=""
for base_archive in "${backups[@]}"; do
  backup_dir="${base_archive%/wallet-base.tar.gz}"
  metadata="$backup_dir/wallet-backup-metadata.txt"
  if [[ ! -f "$metadata" ]]; then
    echo "wallet WAL retention skipped: metadata is missing beside $base_archive" >&2
    exit 0
  fi
  started_at="$(sed -n 's/^base_backup_started_at=//p' "$metadata" | tail -n 1)"
  if [[ -z "$started_at" ]]; then
    echo "wallet WAL retention skipped: base backup start time is missing in $metadata" >&2
    exit 0
  fi
  label="$(tar -xOzf "$base_archive" ./backup_label 2>/dev/null || tar -xOzf "$base_archive" backup_label 2>/dev/null || true)"
  wal_segment="$(sed -nE 's/^START WAL LOCATION:.*\(file ([[:xdigit:]]{24})\).*/\1/p' <<<"$label" | head -n 1)"
  if [[ ! "$wal_segment" =~ ^[[:xdigit:]]{24}$ ]]; then
    echo "wallet WAL retention skipped: could not read the required WAL segment from $base_archive" >&2
    exit 0
  fi
  if [[ -z "$oldest_started_at" || "$started_at" < "$oldest_started_at" ]]; then
    oldest_started_at="$started_at"
    oldest_wal="$wal_segment"
  fi
done

if [[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" != true ]]; then
  echo "wallet WAL retention skipped: PostgreSQL container $CONTAINER is not running"
  exit 0
fi

args=(pg_archivecleanup)
if [[ "$DRY_RUN" == true ]]; then args+=(-n); fi
echo "wallet WAL retention: keep $oldest_wal (oldest retained base starts $oldest_started_at)"
docker exec "$CONTAINER" "${args[@]}" "$ARCHIVE_DIR" "$oldest_wal"
