#!/usr/bin/env bash
# Restore and verify all four realm Auth dumps in disposable, offline, tmpfs-only PostgreSQL containers.
# This is a restore drill; it never targets Compose services or persistent volumes.
set -euo pipefail
umask 077

SRC="${1:-}"
if [[ -z "$SRC" || ! -d "$SRC" ]]; then
  echo "Usage: $0 <backup-directory>" >&2
  exit 1
fi
SRC="$(cd "$SRC" && pwd)"
STATUS_FILE="$SRC/auth-realms-status.txt"
if [[ ! -f "$STATUS_FILE" || ! -f "$SRC/SHA256SUMS" ]]; then
  echo "backup is missing auth-realms-status.txt or SHA256SUMS" >&2
  exit 1
fi

for realm in customer creator admin seller; do
  if [[ ! -f "$SRC/auth-$realm.sql.gz" ]] || ! grep -Fqx "$realm$(printf '\t')backed_up" "$STATUS_FILE"; then
    echo "backup does not contain a verified dump for Auth realm $realm" >&2
    exit 1
  fi
done

( cd "$SRC" && sha256sum --check --strict SHA256SUMS )

run_tag="$$-$(date +%s)-${RANDOM}"
containers=()
cleanup() {
  local container
  for container in "${containers[@]}"; do
    docker rm -f "$container" >/dev/null 2>&1 || true
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

restore_realm() {
  local realm="$1"
  local user="${realm}_auth" database="${realm}_auth"
  local container="auth-restore-${run_tag}-$realm" attempt ready=0 ready_probe revision user_count
  containers+=("$container")
  docker run --detach --name "$container" --network none \
    --tmpfs /var/lib/postgresql/data:rw,noexec,nosuid,size=128m \
    --tmpfs /var/run/postgresql:rw,noexec,nosuid,size=8m \
    --tmpfs /tmp:rw,noexec,nosuid,size=16m \
    -e POSTGRES_DB="$database" -e POSTGRES_USER="$user" \
    -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16-alpine >/dev/null

  for attempt in $(seq 1 60); do
    ready_probe="$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$user" -d "$database" \
      -c 'SELECT 1' 2>/dev/null || true)"
    if [[ "${ready_probe//[[:space:]]/}" == 1 ]]; then
      ready=1
      break
    fi
    sleep 1
  done
  [[ "$ready" == 1 ]] || { echo "scratch PostgreSQL did not become ready for $realm" >&2; return 1; }

  gzip -dc "$SRC/auth-$realm.sql.gz" |
    docker exec -i "$container" psql -X -v ON_ERROR_STOP=1 -U "$user" -d "$database" >/dev/null
  revision="$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$user" -d "$database" \
    -c 'SELECT version_num FROM alembic_version LIMIT 1')"
  user_count="$(docker exec "$container" psql -XAt -v ON_ERROR_STOP=1 -U "$user" -d "$database" \
    -c 'SELECT count(*) FROM users')"
  [[ -n "$revision" && "$user_count" =~ ^[0-9]+$ ]] || {
    echo "restored Auth schema or user table is missing for $realm" >&2
    return 1
  }
  if [[ "${RESTORE_AUTH_REQUIRE_USERS:-0}" == 1 && "$user_count" -lt 1 ]]; then
    echo "restored Auth database has no synthetic user rows for $realm" >&2
    return 1
  fi
  echo "PASS scratch restore $realm (migration and user table present)"
}

for realm in customer creator admin seller; do
  restore_realm "$realm"
done
echo "All four Auth realm dumps restored in disposable scratch databases."
