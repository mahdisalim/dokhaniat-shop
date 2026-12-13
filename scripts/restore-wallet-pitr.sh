#!/usr/bin/env bash
# Restore a wallet physical backup to an explicit point in time in a fresh directory.
set -euo pipefail
umask 077
if [[ $# -eq 5 && "$3" == "--name" ]]; then
  BASE_TAR="$1"; WAL_TAR="$2"; TARGET_KIND=name; TARGET_NAME="$4"; TARGET_DIR="$5"
  [[ "$TARGET_NAME" =~ ^[A-Za-z0-9._-]{1,63}$ ]] || {
    echo "restore point name must contain only letters, digits, dot, underscore or hyphen (1-63 characters)" >&2; exit 1;
  }
elif [[ $# -eq 4 ]]; then
  BASE_TAR="$1"; WAL_TAR="$2"; TARGET_KIND=time; TARGET_TIME="$3"; TARGET_DIR="$4"
else
  echo "usage: restore-wallet-pitr.sh BASE_TAR WAL_TAR TIMESTAMP EMPTY_TARGET_DIRECTORY" >&2
  echo "   or: restore-wallet-pitr.sh BASE_TAR WAL_TAR --name RESTORE_POINT EMPTY_TARGET_DIRECTORY" >&2
  exit 2
fi
POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:16-alpine}"

[[ -f "$BASE_TAR" && -f "$WAL_TAR" ]] || { echo "base and WAL archives must exist" >&2; exit 1; }
if [[ "$TARGET_KIND" == time ]]; then
  [[ "$TARGET_TIME" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$ ]] || {
    echo "target must be an ISO-8601 timestamp with an explicit timezone" >&2; exit 1;
  }
  # PostgreSQL 16 accepts the explicit offset but not the ISO Z suffix here.
  TARGET_TIME="${TARGET_TIME/%Z/+00:00}"
  TARGET_TIME="${TARGET_TIME/T/ }"
fi
[[ "$TARGET_DIR" == /* && "$TARGET_DIR" != "/" ]] || { echo "target directory must be an absolute non-root path" >&2; exit 1; }
if [[ -L "$TARGET_DIR" ]]; then echo "target directory must not be a symlink" >&2; exit 1; fi
mkdir -p "$TARGET_DIR"
[[ -z "$(find "$TARGET_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]] || {
  echo "target directory must be empty; live or existing data is never overwritten" >&2; exit 1;
}

mkdir -p "$TARGET_DIR/data" "$TARGET_DIR/wal-archive"
tar xzf "$BASE_TAR" --no-same-owner -C "$TARGET_DIR/data"
tar xzf "$WAL_TAR" --no-same-owner -C "$TARGET_DIR/wal-archive"
[[ -s "$TARGET_DIR/data/PG_VERSION" ]] || { echo "base archive is not a PostgreSQL data directory" >&2; exit 1; }
touch "$TARGET_DIR/data/recovery.signal"
chmod 700 "$TARGET_DIR/data" "$TARGET_DIR/wal-archive"

container_name="wallet-pitr-restore-$$"
restore_command="restore_command=cp /wallet-wal/%f %p"
if [[ "$TARGET_KIND" == name ]]; then
  target_setting="recovery_target_name=$TARGET_NAME"
  target_description="restore point $TARGET_NAME"
else
  target_setting="recovery_target_time=$TARGET_TIME"
  target_description="time $TARGET_TIME"
fi
PGUSER_="${WALLET_POSTGRES_USER:-${POSTGRES_USER:-marketplace}}"
docker run --rm --network none --user root --entrypoint chown \
  -v "$TARGET_DIR/wal-archive:/wallet-wal" \
  "$POSTGRES_IMAGE" -R postgres:postgres /wallet-wal
cleanup_restore_container() {
  docker rm -f "$container_name" >/dev/null 2>&1 || true
}
trap cleanup_restore_container EXIT
docker run -d --name "$container_name" --network none -e PGUSER="$PGUSER_" \
  -v "$TARGET_DIR/data:/var/lib/postgresql/data" \
  -v "$TARGET_DIR/wal-archive:/wallet-wal:ro" \
  "$POSTGRES_IMAGE" postgres -D /var/lib/postgresql/data \
  -c "$restore_command" -c "$target_setting" -c recovery_target_action=promote >/dev/null

recovery_complete=false
for _ in $(seq 1 120); do
  running="$(docker inspect -f '{{.State.Running}}' "$container_name" 2>/dev/null || true)"
  if [[ "$running" != true ]]; then
    logs="$(docker logs "$container_name" 2>&1 || true)"
    printf '%s\n' "$logs" >&2
    if [[ "$logs" == *"recovery ended before configured recovery target was reached"* ]]; then
      echo "PITR target was not reached: required WAL may be missing, or target is later than the available WAL. No recovery range can be inferred from archive filename alone." >&2
    fi
    echo "temporary PostgreSQL exited before reaching the PITR target" >&2
    exit 1
  fi
  if docker exec "$container_name" pg_isready -q -U "$PGUSER_" -d wallet; then
    in_recovery="$(docker exec "$container_name" psql -U "$PGUSER_" -d wallet -tAc \
      "SELECT pg_is_in_recovery()" 2>/dev/null | tr -d '[:space:]' || true)"
    if [[ "$in_recovery" == f ]]; then recovery_complete=true; break; fi
  fi
  sleep 1
done
[[ "$recovery_complete" == true ]] || {
  docker logs "$container_name" >&2 || true
  echo "temporary PostgreSQL did not reach the PITR target" >&2
  exit 1
}
docker stop "$container_name" >/dev/null
docker rm "$container_name" >/dev/null

# The recovery container runs as postgres and may leave the bind-mounted tree
# unreadable to the caller. Return ownership so validation and inspection work.
docker run --rm --user root --entrypoint chown \
  -v "$TARGET_DIR/data:/wallet-data" \
  "$POSTGRES_IMAGE" -R "$(id -u):$(id -g)" /wallet-data
[[ -s "$TARGET_DIR/data/PG_VERSION" ]] || { echo "PITR did not leave a valid PostgreSQL data directory" >&2; exit 1; }
[[ ! -e "$TARGET_DIR/data/recovery.signal" ]] || {
  echo "PITR target was not promoted; refusing a restore that could replay later WAL" >&2
  exit 1;
}
echo "wallet PITR restore reached $target_description in $TARGET_DIR/data"
