#!/usr/bin/env bash
# End-to-end WAL backup and PITR smoke test using an isolated disposable PostgreSQL.
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d /tmp/wallet-pitr-test.XXXXXX)"
PREFIX="ciwallet$$"
NAME="$PREFIX-wallet-postgres"
MAIN="$PREFIX-postgres"
GATEWAY="$PREFIX-gateway"
RESTORED="$PREFIX-pitr-restored"
VENDOR_VOLUME="$PREFIX-vendor-media"
CREATOR_VOLUME="${PREFIX}_creator_media"
cleanup() {
  docker rm -f "$NAME" "$MAIN" "$GATEWAY" "$RESTORED" >/dev/null 2>&1 || true
  docker volume rm "$VENDOR_VOLUME" "$CREATOR_VOLUME" >/dev/null 2>&1 || true
  if [[ -d "$TMP" ]]; then
    docker run --rm --user root --entrypoint chown -v "$TMP:/cleanup" postgres:16-alpine \
      -R "$(id -u):$(id -g)" /cleanup >/dev/null 2>&1 || true
  fi
  rm -rf -- "$TMP"
}
trap cleanup EXIT
mkdir -p "$TMP/wal-archive" "$TMP/media"
docker run --rm --user root -v "$TMP/wal-archive:/var/lib/postgresql/wal-archive" \
  postgres:16-alpine chown postgres:postgres /var/lib/postgresql/wal-archive
cat > "$TMP/wallet.env" <<EOF
CONTAINER_PREFIX=$PREFIX
WALLET_POSTGRES_USER=marketplace
WALLET_POSTGRES_PASSWORD=ci-test-password
COMPOSE_PROJECT_NAME=$PREFIX
EOF
cat > "$TMP/vendor.env" <<EOF
VENDOR_CONTAINER_PREFIX=$PREFIX-vendor
VENDOR_MEDIA_VOLUME=$VENDOR_VOLUME
EOF
docker volume create "$VENDOR_VOLUME" >/dev/null
docker volume create "$CREATOR_VOLUME" >/dev/null
docker run --rm --user root -v "$VENDOR_VOLUME:/v" -v "$CREATOR_VOLUME:/c" postgres:16-alpine sh -ec \
  'echo vendor-private > /v/probe; chmod 700 /v; chown 12345:12345 /v /v/probe; echo creator-private > /c/probe; chmod 700 /c; chown 23456:23456 /c /c/probe'

docker run -d --name "$NAME" \
  -e POSTGRES_USER=marketplace -e POSTGRES_PASSWORD=ci-test-password -e POSTGRES_DB=wallet \
  -v "$TMP/wal-archive:/var/lib/postgresql/wal-archive" \
  postgres:16-alpine postgres \
    -c wal_level=replica -c archive_mode=on -c archive_timeout=1s \
    -c "archive_command=if test -f /var/lib/postgresql/wal-archive/%f; then cmp -s %p /var/lib/postgresql/wal-archive/%f; else cp %p /var/lib/postgresql/wal-archive/%f; fi" \
  >/dev/null

ready=false
ready_checks=0
for _ in $(seq 1 60); do
  if docker exec "$NAME" psql -U marketplace -d wallet -tAc 'SELECT 1' >/dev/null 2>&1; then
    ready_checks=$((ready_checks + 1))
    if [[ "$ready_checks" -ge 2 ]]; then ready=true; break; fi
  else
    ready_checks=0
  fi
  sleep 1
done
[[ "$ready" == true ]] || { docker logs "$NAME"; echo "wallet PostgreSQL failed to start" >&2; exit 1; }
docker exec "$NAME" psql -U marketplace -d wallet -v ON_ERROR_STOP=1 -c \
  "CREATE TABLE pitr_probe (marker text PRIMARY KEY); INSERT INTO pitr_probe VALUES ('baseline');" >/dev/null

docker run -d --name "$MAIN" \
  -e POSTGRES_USER=marketplace -e POSTGRES_PASSWORD=ci-test-password -e POSTGRES_DB=postgres \
  postgres:16-alpine >/dev/null
ready=false
ready_checks=0
for _ in $(seq 1 60); do
  if docker exec "$MAIN" psql -U marketplace -d postgres -tAc 'SELECT 1' >/dev/null 2>&1; then
    ready_checks=$((ready_checks + 1))
    if [[ "$ready_checks" -ge 2 ]]; then ready=true; break; fi
  else
    ready_checks=0
  fi
  sleep 1
done
[[ "$ready" == true ]] || { docker logs "$MAIN"; echo "main PostgreSQL failed to start" >&2; exit 1; }
for db in auth catalog orders payments notifications; do
  docker exec "$MAIN" createdb -U marketplace "$db"
done
docker run -d --name "$GATEWAY" -v "$TMP/media:/data/media:ro" alpine:3.20 sh -c 'sleep 600' >/dev/null

BACKUP_ENV_FILE="$TMP/wallet.env" VENDOR_ENV_FILE="$TMP/vendor.env" BACKUP_DIR="$TMP/full-backups" "$ROOT_DIR/scripts/backup.sh"
backup_dir="$(find "$TMP/full-backups/daily" -mindepth 1 -maxdepth 1 -type d -print -quit)"
[[ -s "$backup_dir/wallet-base.tar.gz" && -s "$backup_dir/wallet-wal.tar.gz" ]] || {
  echo "main backup script did not include wallet base and WAL archives" >&2; exit 1;
}
(cd "$backup_dir" && sha256sum -c SHA256SUMS)
[[ "$(tar xOzf "$backup_dir/vendor-media.tar.gz" ./probe)" == vendor-private ]]
[[ "$(tar xOzf "$backup_dir/creator-media.tar.gz" ./probe)" == creator-private ]]
[[ "$(stat -c %u "$backup_dir/vendor-media.tar.gz")" == "$(id -u)" ]]
[[ "$(stat -c %u "$backup_dir/creator-media.tar.gz")" == "$(id -u)" ]]
echo "read-only volume archives verified with different owners and caller-owned output"
docker exec "$NAME" psql -U marketplace -d wallet -v ON_ERROR_STOP=1 -c \
  "INSERT INTO pitr_probe VALUES ('before_target');" >/dev/null
target_time="$(docker exec "$NAME" psql -U marketplace -d wallet -tAc \
  "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US+00:00')" | tr -d '[:space:]')"
[[ -n "$target_time" ]] || { echo "could not capture PITR target time" >&2; exit 1; }
echo "PITR target time: $target_time"
sleep 5
docker exec "$NAME" psql -U marketplace -d wallet -v ON_ERROR_STOP=1 -c \
  "INSERT INTO pitr_probe VALUES ('after_target');" >/dev/null
after_target_time="$(docker exec "$NAME" psql -U marketplace -d wallet -tAc \
  "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US+00:00')" | tr -d '[:space:]')"
echo "PITR after-target insert completed at: $after_target_time"
docker exec "$NAME" psql -U marketplace -d wallet -c "SELECT pg_switch_wal()" >/dev/null
wal_file="$(docker exec "$NAME" psql -U marketplace -d wallet -tAc \
  "SELECT pg_walfile_name(pg_create_restore_point('pitr_archive_end'))" | tr -d '[:space:]')"
docker exec "$NAME" psql -U marketplace -d wallet -c "SELECT pg_switch_wal()" >/dev/null
archived=false
for _ in $(seq 1 60); do
  last_archived="$(docker exec "$NAME" psql -U marketplace -d wallet -tAc \
    "SELECT COALESCE(last_archived_wal, '') FROM pg_stat_archiver" | tr -d '[:space:]')"
  if [[ "$last_archived" == "$wal_file" ]]; then archived=true; break; fi
  sleep 1
done
[[ "$archived" == true ]] || { echo "WAL archive did not flush the test transaction" >&2; exit 1; }
# A failed space preflight must not alter an earlier backup.
mkdir "$TMP/no-space"
original_sum="$(sha256sum "$backup_dir/wallet-wal.tar.gz")"
if BACKUP_MIN_FREE_KB=999999999999 BACKUP_ENV_FILE="$TMP/wallet.env" \
    "$ROOT_DIR/scripts/wallet-backup.sh" --wal-only "$TMP/no-space" >"$TMP/no-space.log" 2>&1; then
  echo "unreasonably high free-space threshold unexpectedly succeeded" >&2; exit 1
fi
grep -q 'insufficient or unknown free space' "$TMP/no-space.log"
[[ "$(sha256sum "$backup_dir/wallet-wal.tar.gz")" == "$original_sum" ]]
# A WAL-only snapshot is written to a new directory; the original stays immutable.
mkdir "$TMP/wal-snapshot"
original_sum="$(sha256sum "$backup_dir/wallet-wal.tar.gz")"
BACKUP_ENV_FILE="$TMP/wallet.env" "$ROOT_DIR/scripts/wallet-backup.sh" --wal-only "$TMP/wal-snapshot"
[[ "$(sha256sum "$backup_dir/wallet-wal.tar.gz")" == "$original_sum" ]]
if BACKUP_ENV_FILE="$TMP/wallet.env" "$ROOT_DIR/scripts/wallet-backup.sh" --wal-only "$TMP/wal-snapshot" >"$TMP/overwrite.log" 2>&1; then
  echo "WAL snapshot overwrite unexpectedly succeeded" >&2; exit 1
fi
grep -q 'refusing to overwrite' "$TMP/overwrite.log"
WAL_TAR="$TMP/wal-snapshot/wallet-wal.tar.gz"
BASE_TAR="$backup_dir/wallet-base.tar.gz"

check_rows() {
  local data_dir="$1" expected="$2" markers ready ready_checks
  docker run -d --name "$RESTORED" --network none \
    -e POSTGRES_USER=marketplace -e POSTGRES_PASSWORD=ci-test-password \
    -v "$data_dir/data:/var/lib/postgresql/data" postgres:16-alpine >/dev/null
  ready=false; ready_checks=0
  for _ in $(seq 1 60); do
    if docker exec "$RESTORED" psql -U marketplace -d wallet -tAc 'SELECT 1' >/dev/null 2>&1; then
      ready_checks=$((ready_checks + 1))
      if [[ "$ready_checks" -ge 2 ]]; then ready=true; break; fi
    else
      ready_checks=0
    fi
    sleep 1
  done
  [[ "$ready" == true ]] || { docker logs "$RESTORED"; echo "restored wallet database failed to start" >&2; exit 1; }
  markers="$(docker exec "$RESTORED" psql -U marketplace -d wallet -tAc \
    "SELECT string_agg(marker, ',' ORDER BY marker) FROM pitr_probe" | tr -d '[:space:]')"
  [[ "$markers" == "$expected" ]] || { echo "unexpected PITR rows: $markers (expected $expected)" >&2; exit 1; }
  docker rm -f "$RESTORED" >/dev/null
  echo "PITR rows verified: $markers"
}

target_z="${target_time/%+00:00/Z}"
target_offset="$(TZ=Etc/GMT-3 date -d "$target_time" '+%Y-%m-%dT%H:%M:%S.%N%:z')"
"$ROOT_DIR/scripts/restore-wallet-pitr.sh" "$BASE_TAR" "$WAL_TAR" "$target_z" "$TMP/restored-z"
check_rows "$TMP/restored-z" "baseline,before_target"
"$ROOT_DIR/scripts/restore-wallet-pitr.sh" "$BASE_TAR" "$WAL_TAR" "$target_offset" "$TMP/restored-offset"
check_rows "$TMP/restored-offset" "baseline,before_target"
"$ROOT_DIR/scripts/restore-wallet-pitr.sh" "$BASE_TAR" "$WAL_TAR" --name wallet_backup "$TMP/restored-name"
check_rows "$TMP/restored-name" "baseline"
if "$ROOT_DIR/scripts/restore-wallet-pitr.sh" "$BASE_TAR" "$WAL_TAR" \
    "2100-01-01T00:00:00Z" "$TMP/restored-too-late" >"$TMP/too-late.log" 2>&1; then
  echo "unexpected success beyond available WAL" >&2; exit 1
fi
grep -q 'required WAL may be missing' "$TMP/too-late.log"
echo "wallet backup, Z and offset timestamp restores, named restore point, and insufficient-WAL failure verified"
