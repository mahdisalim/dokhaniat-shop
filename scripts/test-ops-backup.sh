#!/usr/bin/env bash
# Disposable regression checks for optional-stack backups and safe WAL retention.
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/shop-backup-test.XXXXXX")"
trap 'rm -rf -- "$TMP_DIR"' EXIT
FAKE_BIN="$TMP_DIR/bin"
mkdir -p "$FAKE_BIN"

cat > "$FAKE_BIN/docker" <<'FAKE_DOCKER'
#!/usr/bin/env bash
set -euo pipefail
printf '%q ' "$@" >> "$DOCKER_CALL_LOG"
printf '\n' >> "$DOCKER_CALL_LOG"
operation="${1:-}"
case "$operation" in
  compose)
    service="${@: -1}"
    [[ "$service" != "${FAKE_AUTH_CONTAINER_MISSING:-}" ]] || exit 0
    echo "test-auth-$service"
    ;;
  inspect)
    target="${@: -1}"
    case "$target" in
      *wallet-postgres) echo "${FAKE_WALLET_RUNNING:-false}" ;;
      vendorx-postgres) echo "${FAKE_VENDOR_RUNNING:-true}" ;;
      testproject-creator-postgres-1) echo "${FAKE_CREATOR_RUNNING:-true}" ;;
      *) echo true ;;
    esac
    ;;
  volume)
    if [[ "${2:-}" == inspect && "${3:-}" == testproject_orders_b2b_media ]]; then
      exit 1
    fi
    ;;
  exec)
    if [[ "$*" == *pg_dump* ]]; then
      echo "-- PostgreSQL database dump"
    elif [[ "$*" == *psql* ]]; then
      echo 1
    elif [[ "$*" == *"tar czf -"* ]]; then
      echo fake-gateway-media
    fi
    ;;
  run)
    # Simulate both a streamed volume and an unreadable volume.
    [[ "${FAKE_VOLUME_FAILURE:-false}" != true ]] || { echo "permission denied" >&2; exit 1; }
    printf 'fake volume archive\n'
    ;;
esac
FAKE_DOCKER
chmod +x "$FAKE_BIN/docker"

cat > "$TMP_DIR/.env" <<'ENV_FILE'
CONTAINER_PREFIX=testshop
COMPOSE_PROJECT_NAME=testproject
COMPOSE_PROFILES=creators
POSTGRES_USER=marketplace
CUSTOMER_AUTH_DB_PASSWORD=fixture-customer
CREATOR_AUTH_DB_PASSWORD=fixture-creator
ADMIN_AUTH_DB_PASSWORD=fixture-admin
ENV_FILE
cat > "$TMP_DIR/.env.vendor" <<'VENDOR_ENV'
VENDOR_COMPOSE_PROJECT=testvendor
VENDOR_CONTAINER_PREFIX=vendorx
VENDOR_POSTGRES_USER=vendor_user
VENDOR_MEDIA_VOLUME=vendor-media-volume
SELLER_AUTH_DB_PASSWORD=fixture-seller
VENDOR_DATA_KEY=must-never-be-backed-up
VENDOR_ENV

export PATH="$FAKE_BIN:$PATH"
export DOCKER_CALL_LOG="$TMP_DIR/docker.log"
export BACKUP_ENV_FILE="$TMP_DIR/.env"
export VENDOR_ENV_FILE="$TMP_DIR/.env.vendor"
export BACKUP_HELPER_IMAGE=postgres:16-alpine

VENDOR_COMPOSE_PROJECT=testvendor-runtime BACKUP_AUTH_REALMS_REQUIRED=1 BACKUP_DIR="$TMP_DIR/backups-present" \
  "$ROOT_DIR/scripts/backup.sh" > "$TMP_DIR/backup-present.log"
backup_dir=("$TMP_DIR/backups-present"/daily/*/)
[[ ${#backup_dir[@]} == 1 ]]
backup_dir="${backup_dir[0]}"
for expected in vendor.sql.gz creator.sql.gz vendor-media.tar.gz creator-media.tar.gz media.tar.gz \
  auth-customer.sql.gz auth-creator.sql.gz auth-admin.sql.gz auth-seller.sql.gz auth-realms-status.txt; do
  [[ -f "$backup_dir/$expected" ]] || { echo "expected backup artifact missing: $expected" >&2; exit 1; }
done
for realm in customer creator admin seller; do
  grep -Fqx "$realm$(printf '\t')backed_up" "$backup_dir/auth-realms-status.txt"
done
grep -q "orders-b2b-media volume testproject_orders_b2b_media is absent; skipped" "$TMP_DIR/backup-present.log"
grep -q -- '--project-name testvendor-runtime' "$DOCKER_CALL_LOG"
if find "$TMP_DIR/backups-present" -type f \( -name '.env*' -o -name '*VENDOR_DATA_KEY*' \) | grep -q .; then
  echo "secret file was copied into the backup" >&2
  exit 1
fi
if grep -R -q 'must-never-be-backed-up' "$TMP_DIR/backups-present"; then
  echo "vendor data key leaked into the backup" >&2
  exit 1
fi

FAKE_VENDOR_RUNNING=false BACKUP_ENV_FILE="$TMP_DIR/.env" VENDOR_ENV_FILE="$TMP_DIR/.env.vendor" \
  COMPOSE_PROFILES= BACKUP_DIR="$TMP_DIR/backups-optional-missing" \
  "$ROOT_DIR/scripts/backup.sh" > "$TMP_DIR/backup-missing.log"
grep -q "vendor database container vendorx-postgres is absent or stopped; skipped" "$TMP_DIR/backup-missing.log"
grep -q "creators Compose profile is off; creator database skipped" "$TMP_DIR/backup-missing.log"
grep -q "orders-b2b-media volume testproject_orders_b2b_media is absent; skipped" "$TMP_DIR/backup-missing.log"

# A helper read failure must not mark success or alter an earlier backup.
prior_dir="$TMP_DIR/backups-denied/daily/20000101-000000"
mkdir -p "$prior_dir"
printf 'preserve me\n' > "$prior_dir/sentinel"
if FAKE_VOLUME_FAILURE=true BACKUP_DIR="$TMP_DIR/backups-denied" "$ROOT_DIR/scripts/backup.sh" >"$TMP_DIR/denied.log" 2>&1; then
  echo "unreadable volume unexpectedly succeeded" >&2; exit 1
fi
grep -q 'cannot read vendor-media volume' "$TMP_DIR/denied.log"
[[ "$(cat "$prior_dir/sentinel")" == 'preserve me' ]]
[[ ! -e "$TMP_DIR/backups-denied/LAST_OK" ]]

# Configured realms must fail closed if any Auth database is unavailable.
if FAKE_AUTH_CONTAINER_MISSING=creator-auth-postgres BACKUP_AUTH_REALMS_REQUIRED=1 \
  BACKUP_DIR="$TMP_DIR/backups-auth-incomplete" "$ROOT_DIR/scripts/backup.sh" > "$TMP_DIR/auth-incomplete.log" 2>&1; then
  echo "incomplete realm Auth backup unexpectedly succeeded" >&2; exit 1
fi
grep -q 'required Auth realm creator was not backed up' "$TMP_DIR/auth-incomplete.log"
[[ ! -e "$TMP_DIR/backups-auth-incomplete/LAST_OK" ]]

# A pre-rollout backup can explicitly skip configured realms whose new services do not exist yet.
FAKE_AUTH_CONTAINER_MISSING=creator-auth-postgres BACKUP_AUTH_REALMS_REQUIRED=0 \
  BACKUP_DIR="$TMP_DIR/backups-pre-rollout" "$ROOT_DIR/scripts/backup.sh" > "$TMP_DIR/pre-rollout.log"
grep -q 'creator Auth database container is absent; skipped' "$TMP_DIR/pre-rollout.log"
[[ -e "$TMP_DIR/backups-pre-rollout/LAST_OK" ]]
partial_backup_dir=($(find "$TMP_DIR/backups-pre-rollout/daily" -mindepth 1 -maxdepth 1 -type d -print))
[[ ${#partial_backup_dir[@]} == 1 ]]
if bash "$ROOT_DIR/scripts/restore-auth-realms-scratch.sh" "${partial_backup_dir[0]}" > "$TMP_DIR/restore-incomplete.log" 2>&1; then
  echo "scratch restore unexpectedly accepted an incomplete realm backup" >&2; exit 1
fi
grep -q 'backup does not contain a verified dump for Auth realm creator' "$TMP_DIR/restore-incomplete.log"

make_base_backup() {
  local directory="$1" started="$2" wal="$3"
  mkdir -p "$directory/base"
  printf 'START WAL LOCATION: 0/4000028 (file %s)\n' "$wal" > "$directory/base/backup_label"
  tar czf "$directory/wallet-base.tar.gz" -C "$directory/base" .
  printf 'base_backup_started_at=%s\nwal_archived_through=%s\n' "$started" "$wal" \
    > "$directory/wallet-backup-metadata.txt"
}

RETENTION_ROOT="$TMP_DIR/retained"
make_base_backup "$RETENTION_ROOT/daily/20261201-140000" 2026-12-01T14:00:00Z 000000010000000000000002
make_base_backup "$RETENTION_ROOT/daily/20261202-140000" 2026-12-02T14:00:00Z 000000010000000000000003
export WALLET_BACKUP_ROOT="$RETENTION_ROOT"
export WALLET_WAL_RETENTION_ENABLED=true
export FAKE_WALLET_RUNNING=true
export DOCKER_CALL_LOG="$TMP_DIR/retention.log"
"$ROOT_DIR/scripts/wallet-wal-retention.sh" --dry-run dkh-wallet-postgres "$RETENTION_ROOT/daily/20261202-140000" > "$TMP_DIR/retention-dry.log"
grep -q 'pg_archivecleanup -n /var/lib/postgresql/wal-archive 000000010000000000000002' "$TMP_DIR/retention.log" || {
  cat "$TMP_DIR/retention-dry.log" >&2
  cat "$TMP_DIR/retention.log" >&2
  exit 1
}
"$ROOT_DIR/scripts/wallet-wal-retention.sh" dkh-wallet-postgres "$RETENTION_ROOT/daily/20261202-140000" > "$TMP_DIR/retention-live.log"
grep -q 'pg_archivecleanup /var/lib/postgresql/wal-archive 000000010000000000000002' "$TMP_DIR/retention.log"
before_disabled="$(wc -l < "$TMP_DIR/retention.log")"
WALLET_WAL_RETENTION_ENABLED=false "$ROOT_DIR/scripts/wallet-wal-retention.sh" dkh-wallet-postgres "$RETENTION_ROOT/daily/20261202-140000" > "$TMP_DIR/retention-disabled.log"
after_disabled="$(wc -l < "$TMP_DIR/retention.log")"
[[ "$before_disabled" == "$after_disabled" ]]
grep -q 'retention is disabled' "$TMP_DIR/retention-disabled.log"

export FAKE_WALLET_RUNNING=true
export DOCKER_CALL_LOG="$TMP_DIR/wallet-backup-dry-run.log"
WALLET_ENV_FILE="$TMP_DIR/.env" WALLET_WAL_RETENTION_ENABLED=true \
  WALLET_BACKUP_ROOT="$RETENTION_ROOT" \
  "$ROOT_DIR/scripts/wallet-backup.sh" --dry-run "$RETENTION_ROOT/daily/20261202-140000" \
  > "$TMP_DIR/wallet-backup-dry-run.out"
grep -q 'pg_archivecleanup -n /var/lib/postgresql/wal-archive 000000010000000000000002' "$TMP_DIR/wallet-backup-dry-run.log"
if grep -q 'pg_basebackup\|pg_dump' "$TMP_DIR/wallet-backup-dry-run.log"; then
  echo "wallet backup dry-run unexpectedly started a backup" >&2
  exit 1
fi

echo "backup and wallet WAL retention shell checks passed"
