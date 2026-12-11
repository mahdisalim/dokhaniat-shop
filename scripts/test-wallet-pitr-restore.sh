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
cleanup() {
  docker rm -f "$NAME" "$MAIN" "$GATEWAY" "$RESTORED" >/dev/null 2>&1 || true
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
EOF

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

BACKUP_ENV_FILE="$TMP/wallet.env" BACKUP_DIR="$TMP/full-backups" "$ROOT_DIR/scripts/backup.sh"
backup_dir="$(find "$TMP/full-backups/daily" -mindepth 1 -maxdepth 1 -type d -print -quit)"
[[ -s "$backup_dir/wallet-base.tar.gz" && -s "$backup_dir/wallet-wal.tar.gz" ]] || {
  echo "main backup script did not include wallet base and WAL archives" >&2; exit 1;
}
(cd "$backup_dir" && sha256sum -c SHA256SUMS)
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
BACKUP_ENV_FILE="$TMP/wallet.env" "$ROOT_DIR/scripts/wallet-backup.sh" --wal-only "$backup_dir"
(cd "$backup_dir" && sha256sum -c SHA256SUMS)

"$ROOT_DIR/scripts/restore-wallet-pitr.sh" \
  "$backup_dir/wallet-base.tar.gz" "$backup_dir/wallet-wal.tar.gz" \
  "$target_time" "$TMP/restored"
docker run -d --name "$RESTORED" \
  -e POSTGRES_USER=marketplace -e POSTGRES_PASSWORD=ci-test-password \
  -v "$TMP/restored/data:/var/lib/postgresql/data" postgres:16-alpine >/dev/null
ready=false
ready_checks=0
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
[[ "$markers" == "baseline,before_target" ]] || {
  echo "PITR returned unexpected rows: $markers" >&2; exit 1;
}
echo "wallet backup and timestamp restore verified: $markers"
