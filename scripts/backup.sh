#!/usr/bin/env bash
# Daily backup of shop databases + media; wallet is optional when its profile is off.
#   backups/daily/<stamp>/*.sql.gz, optional wallet-base.tar.gz / wallet-wal.tar.gz,
#   media.tar.gz, SHA256SUMS
#   Weekly copy on Fridays (hard links) in backups/weekly/<stamp>.
#   Retention: 14 daily, 8 weekly. Secrets (.env) are NEVER copied.
#   On success touches backups/LAST_OK (read by the monitor check).
set -euo pipefail
umask 077
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"
ENV_FILE="${BACKUP_ENV_FILE:-$ROOT_DIR/.env}"
envval() {
  local key="$1" value
  if [[ -v "$key" ]]; then printf '%s' "${!key}"; return; fi
  grep -E "^${key}=" "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- || true
}
fileval() { grep -E "^$1=" "$2" 2>/dev/null | tail -1 | cut -d= -f2- || true; }
BASE="${BACKUP_DIR:-$ROOT_DIR/backups}"
KEEP_DAILY="${KEEP_DAILY:-14}"
KEEP_WEEKLY="${KEEP_WEEKLY:-8}"
CONTAINER_PREFIX_="$(envval CONTAINER_PREFIX)"
CONTAINER_PREFIX_="${CONTAINER_PREFIX_:-mkt}"
POSTGRES_CONTAINER="${CONTAINER_PREFIX_}-postgres"
GATEWAY_CONTAINER="${CONTAINER_PREFIX_}-gateway"
WALLET_POSTGRES_CONTAINER="${CONTAINER_PREFIX_}-wallet-postgres"
PGUSER_="$(envval POSTGRES_USER)"
PGUSER_="${PGUSER_:-marketplace}"
PROJECT_NAME="$(envval COMPOSE_PROJECT_NAME)"
PROJECT_NAME="${PROJECT_NAME:-marketplace}"
VENDOR_ENV_FILE="${VENDOR_ENV_FILE:-$ROOT_DIR/.env.vendor}"
VENDOR_PREFIX="$(fileval VENDOR_CONTAINER_PREFIX "$VENDOR_ENV_FILE")"
VENDOR_PREFIX="${VENDOR_PREFIX:-vnd}"
VENDOR_PGUSER="$(fileval VENDOR_POSTGRES_USER "$VENDOR_ENV_FILE")"
VENDOR_PGUSER="${VENDOR_PGUSER:-marketplace}"
VENDOR_MEDIA_VOLUME="$(fileval VENDOR_MEDIA_VOLUME "$VENDOR_ENV_FILE")"
VENDOR_MEDIA_VOLUME="${VENDOR_MEDIA_VOLUME:-marketplace_vendor_media}"
COMPOSE_PROFILES_="$(envval COMPOSE_PROFILES | tr -d '[:space:]')"
CREATORS_ENABLED=0
case ",$COMPOSE_PROFILES_," in *,creators,*) CREATORS_ENABLED=1 ;; esac
WALLET_WAL_RETENTION_ENABLED="$(envval WALLET_WAL_RETENTION_ENABLED)"
WALLET_WAL_RETENTION_ENABLED="${WALLET_WAL_RETENTION_ENABLED:-false}"
BACKUP_HELPER_IMAGE="${BACKUP_HELPER_IMAGE:-postgres:16-alpine}"
STAMP=$(TZ=Asia/Tehran date +%Y%m%d-%H%M%S)
OUT="$BASE/daily/$STAMP"
mkdir -p "$OUT" "$BASE/weekly"
chmod 700 "$BASE" "$BASE/daily" "$BASE/weekly" "$OUT"

echo "[$(date -u +%FT%TZ)] backup -> $OUT"
for db in auth catalog orders payments notifications club; do
  if [[ "$db" == club ]]; then
    exists="$(docker exec "$POSTGRES_CONTAINER" psql -U "$PGUSER_" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='club'")"
    [[ "$exists" == 1 ]] || { echo "club database is not initialized; skipping optional backup"; continue; }
  fi
  docker exec "$POSTGRES_CONTAINER" pg_dump -U "$PGUSER_" --no-owner "$db" | gzip -6 > "$OUT/$db.sql.gz"
  # sanity: a real dump has the PostgreSQL header and is not tiny
  # (read the head into a variable: `| grep -q` would SIGPIPE the writer under pipefail)
  head_="$( (zcat "$OUT/$db.sql.gz" 2>/dev/null || true) | head -c 4096 || true)"
  [[ "$head_" == *"PostgreSQL database dump"* ]] || { echo "bad dump: $db" >&2; exit 1; }
done

dump_optional_database() {
  local label="$1" container="$2" user="$3" database="$4" running exists head_
  running="$(docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null || true)"
  if [[ "$running" != true ]]; then
    echo "$label database container $container is absent or stopped; skipped"
    return 0
  fi
  exists="$(docker exec "$container" psql -U "$user" -d postgres -tAc \
    "SELECT 1 FROM pg_database WHERE datname='$database'" 2>/dev/null || true)"
  if [[ "${exists//[[:space:]]/}" != 1 ]]; then
    echo "$label database $database is absent; skipped"
    return 0
  fi
  docker exec "$container" pg_dump -U "$user" --no-owner "$database" | gzip -6 > "$OUT/$label.sql.gz"
  head_="$( (zcat "$OUT/$label.sql.gz" 2>/dev/null || true) | head -c 4096 || true)"
  [[ "$head_" == *"PostgreSQL database dump"* ]] || { echo "bad dump: $label" >&2; exit 1; }
  echo "$label database backed up from $container"
}

backup_volume() {
  local label="$1" volume="$2" archive="$3"
  if ! docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "$label volume $volume is absent; skipped"
    return 0
  fi
  docker run --rm -v "$volume:/source:ro" -v "$OUT:/backup" --entrypoint sh "$BACKUP_HELPER_IMAGE" \
    -ec "tar czf '/backup/$archive' -C /source ."
  chmod 600 "$OUT/$archive"
  echo "$label volume backed up from $volume"
}

if [[ -f "$VENDOR_ENV_FILE" ]]; then
  dump_optional_database vendor "$VENDOR_PREFIX-postgres" "$VENDOR_PGUSER" vendor
  backup_volume vendor-media "$VENDOR_MEDIA_VOLUME" vendor-media.tar.gz
else
  echo "vendor environment file is absent; vendor database and media skipped"
fi

CREATOR_POSTGRES_CONTAINER="$PROJECT_NAME-creator-postgres-1"
if (( CREATORS_ENABLED )); then
  dump_optional_database creator "$CREATOR_POSTGRES_CONTAINER" creator creator
else
  echo "creators Compose profile is off; creator database skipped"
fi

CREATOR_MEDIA_VOLUME="${PROJECT_NAME}_creator_media"
ORDERS_B2B_MEDIA_VOLUME="${PROJECT_NAME}_orders_b2b_media"
backup_volume creator-media "$CREATOR_MEDIA_VOLUME" creator-media.tar.gz
backup_volume orders-b2b-media "$ORDERS_B2B_MEDIA_VOLUME" orders-b2b-media.tar.gz

wallet_running="$(docker inspect -f '{{.State.Running}}' "$WALLET_POSTGRES_CONTAINER" 2>/dev/null || true)"
if [[ "$wallet_running" == true ]]; then
  BACKUP_DIR="$BASE" WALLET_WAL_RETENTION_ENABLED="$WALLET_WAL_RETENTION_ENABLED" \
    "$ROOT_DIR/scripts/wallet-backup.sh" "$OUT"
  touch "$BASE/WALLET_LAST_OK"
else
  echo "wallet database is not running; skipping optional wallet backup"
fi
# media lives in the shop_media volume, mounted read-only in the gateway
docker exec "$GATEWAY_CONTAINER" tar czf - -C /data/media . > "$OUT/media.tar.gz"
( cd "$OUT" && shopt -s nullglob && files=( *.gz *.txt ) && sha256sum "${files[@]}" > SHA256SUMS )
chmod 600 "$OUT"/*

# weekly snapshot (Friday, Tehran) via hard links: no extra space
if [[ "$(TZ=Asia/Tehran date +%u)" == "5" ]]; then
  cp -al "$OUT" "$BASE/weekly/$STAMP"
fi

prune() {  # keep newest N entries of a dir (stamps sort lexically = chronologically)
  local dir="$1" keep="$2" i
  local -a entries=()
  shopt -s nullglob
  entries=("$dir"/*/)
  shopt -u nullglob
  (( ${#entries[@]} > keep )) || return 0
  mapfile -t entries < <(printf '%s\n' "${entries[@]}" | sort -r)
  for (( i = keep; i < ${#entries[@]}; i++ )); do rm -rf -- "${entries[$i]}"; done
}
prune "$BASE/daily" "$KEEP_DAILY"
prune "$BASE/weekly" "$KEEP_WEEKLY"

touch "$BASE/LAST_OK"
du -sh "$OUT" | awk '{print "size " $1}'
echo "[$(date -u +%FT%TZ)] backup ok"
