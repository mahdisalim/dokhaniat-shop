#!/usr/bin/env bash
# Daily backup of the 4 shop databases + media (#15).
#   backups/daily/<stamp>/{auth,catalog,orders,payments}.sql.gz, media.tar.gz, SHA256SUMS
#   Weekly copy on Fridays (hard links) in backups/weekly/<stamp>.
#   Retention: 14 daily, 8 weekly. Secrets (.env) are NEVER copied.
#   On success touches backups/LAST_OK (read by the monitor check).
set -euo pipefail
umask 077
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"
BASE="${BACKUP_DIR:-$ROOT_DIR/backups}"
KEEP_DAILY="${KEEP_DAILY:-14}"
KEEP_WEEKLY="${KEEP_WEEKLY:-8}"
PGUSER_="$(grep -E '^POSTGRES_USER=' .env 2>/dev/null | cut -d= -f2- || true)"
PGUSER_="${PGUSER_:-marketplace}"
STAMP=$(TZ=Asia/Tehran date +%Y%m%d-%H%M%S)
OUT="$BASE/daily/$STAMP"
mkdir -p "$OUT" "$BASE/weekly"
chmod 700 "$BASE" "$BASE/daily" "$BASE/weekly" "$OUT"

echo "[$(date -u +%FT%TZ)] backup -> $OUT"
for db in auth catalog orders payments notifications club; do
  if [[ "$db" == club ]]; then
    exists="$(docker exec shop-postgres psql -U "$PGUSER_" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='club'")"
    [[ "$exists" == 1 ]] || { echo "club database is not initialized; skipping optional backup"; continue; }
  fi
  docker exec shop-postgres pg_dump -U "$PGUSER_" --no-owner "$db" | gzip -6 > "$OUT/$db.sql.gz"
  # sanity: a real dump has the PostgreSQL header and is not tiny
  # (read the head into a variable: `| grep -q` would SIGPIPE the writer under pipefail)
  head_="$( (zcat "$OUT/$db.sql.gz" 2>/dev/null || true) | head -c 4096 || true)"
  [[ "$head_" == *"PostgreSQL database dump"* ]] || { echo "bad dump: $db" >&2; exit 1; }
done
# media lives in the shop_media volume, mounted read-only in the gateway
docker exec shop-gateway tar czf - -C /data/media . > "$OUT/media.tar.gz"
( cd "$OUT" && sha256sum ./*.gz > SHA256SUMS )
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
