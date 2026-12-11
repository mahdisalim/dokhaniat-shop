#!/usr/bin/env bash
# Restore a wallet physical backup to an explicit point in time in a fresh directory.
set -euo pipefail
umask 077
if [[ $# -ne 4 ]]; then
  echo "usage: restore-wallet-pitr.sh BASE_TAR WAL_TAR UTC_TIMESTAMP EMPTY_TARGET_DIRECTORY" >&2
  exit 2
fi
BASE_TAR="$1"
WAL_TAR="$2"
TARGET_TIME="$3"
TARGET_DIR="$4"
POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:16-alpine}"

[[ -f "$BASE_TAR" && -f "$WAL_TAR" ]] || { echo "base and WAL archives must exist" >&2; exit 1; }
[[ "$TARGET_TIME" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$ ]] || {
  echo "target must be an ISO-8601 timestamp with an explicit timezone" >&2; exit 1;
}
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
target_setting="recovery_target_time=$TARGET_TIME"
docker run --rm --network none --user root --entrypoint chown \
  -v "$TARGET_DIR/wal-archive:/wallet-wal" \
  "$POSTGRES_IMAGE" -R postgres:postgres /wallet-wal
docker run --rm --name "$container_name" --network none \
  -v "$TARGET_DIR/data:/var/lib/postgresql/data" \
  -v "$TARGET_DIR/wal-archive:/wallet-wal:ro" \
  "$POSTGRES_IMAGE" postgres -D /var/lib/postgresql/data \
  -c "$restore_command" -c "$target_setting" -c recovery_target_action=shutdown

# The recovery container runs as postgres and may leave the bind-mounted tree
# unreadable to the caller. Return ownership so validation and inspection work.
docker run --rm --user root --entrypoint chown \
  -v "$TARGET_DIR/data:/wallet-data" \
  "$POSTGRES_IMAGE" -R "$(id -u):$(id -g)" /wallet-data
[[ -s "$TARGET_DIR/data/PG_VERSION" ]] || { echo "PITR did not leave a valid PostgreSQL data directory" >&2; exit 1; }
# PostgreSQL intentionally leaves recovery.signal after recovery_target_action=shutdown.
# Remove it so the restored directory can start normally at the recovered point.
rm -f -- "$TARGET_DIR/data/recovery.signal"
echo "wallet PITR restore reached $TARGET_TIME in $TARGET_DIR/data"
