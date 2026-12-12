#!/usr/bin/env bash
# Shop health push for Uptime Kuma (#16). Runs from cron every 5 minutes.
# Checks shop containers healthy (Club and Wallet when enabled), migrations, restarts, disk, RAM, backup
# freshness, gateway 5xx in the last 5 minutes. Pushes up/down + a short message.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# push.env holds PUSH_URL (http://127.0.0.1:3001/api/push/<token>), mode 600
# shellcheck disable=SC1091
. "$HERE/push.env"
SHOP="${SHOP_ROOT:-$(cd "$HERE/../.." && pwd)}"
CONTAINER_PREFIX=$(
  sed -n 's/^CONTAINER_PREFIX=//p' "$SHOP/.env" 2>/dev/null |
    tail -n 1 | tr -d '[:space:]"' || true
)
CONTAINER_PREFIX=${CONTAINER_PREFIX:-mkt}
PROJECT_NAME=$(
  sed -n 's/^COMPOSE_PROJECT_NAME=//p' "$SHOP/.env" 2>/dev/null |
    tail -n 1 | tr -d '[:space:]"' || true
)
PROJECT_NAME=${PROJECT_NAME:-marketplace}
COMPOSE_PROFILES=$(
  printf '%s' "${COMPOSE_PROFILES:-$(sed -n 's/^COMPOSE_PROFILES=//p' "$SHOP/.env" 2>/dev/null | tail -n 1)}" |
    tr -d '[:space:]' | tr '[:upper:]' '[:lower:]'
)
VENDOR_ENV_FILE="${VENDOR_ENV_FILE:-$SHOP/.env.vendor}"
VENDOR_PREFIX=$(
  sed -n 's/^VENDOR_CONTAINER_PREFIX=//p' "$VENDOR_ENV_FILE" 2>/dev/null |
    tail -n 1 | tr -d '[:space:]"' || true
)
VENDOR_PREFIX=${VENDOR_PREFIX:-vnd}
STATE="$HERE/state"; mkdir -p "$STATE"
DISK_MAX=${DISK_MAX:-85}          # % used on /
MEM_MIN=${MEM_MIN:-10}            # % available RAM
BACKUP_MAX_H=${BACKUP_MAX_H:-26}  # hours since last good daily backup
ERR5XX_MAX=${ERR5XX_MAX:-20}      # gateway 5xx per 5 min
EXPECT="$CONTAINER_PREFIX-gateway $CONTAINER_PREFIX-frontend $CONTAINER_PREFIX-admin-frontend $CONTAINER_PREFIX-auth $CONTAINER_PREFIX-catalog $CONTAINER_PREFIX-orders $CONTAINER_PREFIX-payments $CONTAINER_PREFIX-postgres $CONTAINER_PREFIX-redis $CONTAINER_PREFIX-orders-worker $CONTAINER_PREFIX-notifications $CONTAINER_PREFIX-notifications-worker"
# Vendor is a separate Compose project. Presence of .env.vendor means that stack
# is configured and all its long-running containers are expected to be healthy.
VENDOR_REQUIRED=0
if [[ -f "$VENDOR_ENV_FILE" ]]; then
  EXPECT+=" $VENDOR_PREFIX-postgres $VENDOR_PREFIX-vendor $VENDOR_PREFIX-vendor-worker $VENDOR_PREFIX-vendor-panel $VENDOR_PREFIX-gateway"
  VENDOR_REQUIRED=1
fi
# These services have no explicit container_name, so Compose uses project-service-1.
CREATOR_REQUIRED=0
case ",$COMPOSE_PROFILES," in
  *,creators,*)
    EXPECT+=" $PROJECT_NAME-creator-postgres-1 $PROJECT_NAME-creator-1 $PROJECT_NAME-creator-worker-1 $PROJECT_NAME-creator-panel-1"
    CREATOR_REQUIRED=1
    ;;
esac
# The Club Compose profile is optional. Read only its public feature flag from .env;
# never source the deployment file into this monitoring process.
CLUB_ENABLED=$(
  sed -n 's/^FEATURE_CLUB=//p' "$SHOP/.env" 2>/dev/null |
    tail -n 1 | tr -d '[:space:]"' | tr '[:upper:]' '[:lower:]' || true
)
if [[ "$CLUB_ENABLED" == "true" || "$CLUB_ENABLED" == "1" ]]; then
  EXPECT+=" $CONTAINER_PREFIX-club $CONTAINER_PREFIX-club-worker"
  CLUB_REQUIRED=1
else
  CLUB_REQUIRED=0
fi
WALLET_ENABLED=$(
  sed -n 's/^FEATURE_WALLET=//p' "$SHOP/.env" 2>/dev/null |
    tail -n 1 | tr -d '[:space:]"' | tr '[:upper:]' '[:lower:]' || true
)
if [[ "$WALLET_ENABLED" == "true" || "$WALLET_ENABLED" == "1" ]]; then
  EXPECT+=" $CONTAINER_PREFIX-wallet-postgres $CONTAINER_PREFIX-wallet $CONTAINER_PREFIX-wallet-worker"
  WALLET_REQUIRED=1
else
  WALLET_REQUIRED=0
fi

problems=()
info=()

ok=0
for c in $EXPECT; do
  st=$(docker inspect -f '{{.State.Status}}/{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}/{{.RestartCount}}' "$c" 2>/dev/null || echo "missing/none/0")
  status=${st%%/*}; rest=${st#*/}; health=${rest%%/*}; rc=${rest#*/}
  if [[ "$status" != "running" || ( "$health" != "healthy" && "$health" != "none" ) ]]; then
    problems+=("$c:$status/$health")
  else
    ok=$((ok+1))
  fi
  prev=$(cat "$STATE/rc-$c" 2>/dev/null || echo "$rc")
  if [[ "$rc" =~ ^[0-9]+$ && "$prev" =~ ^[0-9]+$ && "$rc" -gt "$prev" ]]; then
    problems+=("$c restarted ($prev→$rc)")
  fi
  echo "$rc" > "$STATE/rc-$c"
done
n_expect=$(wc -w <<<"$EXPECT")
info+=("containers ${ok}/${n_expect}")
# #30: one-shot migrate services must have exited 0 on their last run
for m in "$CONTAINER_PREFIX-auth-migrate" "$CONTAINER_PREFIX-catalog-migrate" "$CONTAINER_PREFIX-orders-migrate" "$CONTAINER_PREFIX-payments-migrate" "$CONTAINER_PREFIX-notifications-migrate"; do
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' "$m" 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" || "$ex" == "missing/0" ]] || problems+=("$m:$ex")
done
if (( CLUB_REQUIRED )); then
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' "$CONTAINER_PREFIX-club-migrate" 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" ]] || problems+=("$CONTAINER_PREFIX-club-migrate:$ex")
fi
if (( WALLET_REQUIRED )); then
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' "$CONTAINER_PREFIX-wallet-migrate" 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" ]] || problems+=("$CONTAINER_PREFIX-wallet-migrate:$ex")
fi
if (( VENDOR_REQUIRED )); then
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' "$VENDOR_PREFIX-vendor-migrate" 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" ]] || problems+=("$VENDOR_PREFIX-vendor-migrate:$ex")
fi
if (( CREATOR_REQUIRED )); then
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' "$PROJECT_NAME-creator-migrate-1" 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" ]] || problems+=("$PROJECT_NAME-creator-migrate-1:$ex")
fi

disk=$(df -P / | awk 'NR==2{gsub("%","",$5); print $5}')
(( disk > DISK_MAX )) && problems+=("disk ${disk}%")
info+=("disk ${disk}%")

mem=$(awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{printf "%d", a*100/t}' /proc/meminfo)
(( mem < MEM_MIN )) && problems+=("ram free ${mem}%")
info+=("ram free ${mem}%")

if [[ -f "$SHOP/backups/LAST_OK" ]]; then
  age_h=$(( ( $(date +%s) - $(stat -c %Y "$SHOP/backups/LAST_OK") ) / 3600 ))
  (( age_h > BACKUP_MAX_H )) && problems+=("backup ${age_h}h old")
  info+=("backup ${age_h}h")
else
  problems+=("no daily backup yet")
fi

if (( WALLET_REQUIRED )); then
  wallet_backup_max_h=${WALLET_BACKUP_MAX_H:-$BACKUP_MAX_H}
  if [[ -f "$SHOP/backups/WALLET_LAST_OK" ]]; then
    wallet_age_h=$(( ( $(date +%s) - $(stat -c %Y "$SHOP/backups/WALLET_LAST_OK") ) / 3600 ))
    (( wallet_age_h > wallet_backup_max_h )) && problems+=("wallet backup ${wallet_age_h}h old")
    info+=("wallet backup ${wallet_age_h}h")
  else
    problems+=("no wallet backup yet")
  fi
fi

n5xx=$(docker logs --since 5m "$CONTAINER_PREFIX-gateway" 2>/dev/null | awk '$9 ~ /^5[0-9][0-9]$/ {n++} END{print n+0}')
(( n5xx > ERR5XX_MAX )) && problems+=("5xx ${n5xx}/5m")
info+=("5xx ${n5xx}/5m")

if (( ${#problems[@]} )); then
  status=down; msg="$(IFS='; '; echo "${problems[*]}") | $(IFS=', '; echo "${info[*]}")"
else
  status=up; msg="OK | $(IFS=', '; echo "${info[*]}")"
fi
curl -fsS -m 10 -G "$PUSH_URL" --data-urlencode "status=$status" --data-urlencode "msg=$msg" --data-urlencode "ping=" >/dev/null 2>&1 || true
echo "$(date -u +%FT%TZ) $status $msg" >> "$STATE/last.log"
tail -n 2000 "$STATE/last.log" > "$STATE/last.log.tmp" && mv "$STATE/last.log.tmp" "$STATE/last.log"
