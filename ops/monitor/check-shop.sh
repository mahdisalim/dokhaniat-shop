#!/usr/bin/env bash
# Shop health push for Uptime Kuma (#16). Runs from cron every 5 minutes.
# Checks shop containers healthy (Club when enabled), migration exits, restarts, disk, RAM, backup
# freshness, gateway 5xx in the last 5 minutes. Pushes up/down + a short message.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# push.env holds PUSH_URL (http://127.0.0.1:3001/api/push/<token>), mode 600
# shellcheck disable=SC1091
. "$HERE/push.env"
SHOP=/srv/isense-shop
STATE="$HERE/state"; mkdir -p "$STATE"
DISK_MAX=${DISK_MAX:-85}          # % used on /
MEM_MIN=${MEM_MIN:-10}            # % available RAM
BACKUP_MAX_H=${BACKUP_MAX_H:-26}  # hours since last good daily backup
ERR5XX_MAX=${ERR5XX_MAX:-20}      # gateway 5xx per 5 min
EXPECT="shop-gateway shop-frontend shop-admin-frontend shop-auth shop-catalog shop-orders shop-payments shop-postgres shop-redis shop-orders-worker shop-notifications shop-notifications-worker"
# The Club Compose profile is optional. Read only its public feature flag from .env;
# never source the deployment file into this monitoring process.
CLUB_ENABLED=$(
  sed -n 's/^FEATURE_CLUB=//p' "$SHOP/.env" 2>/dev/null |
    tail -n 1 | tr -d '[:space:]"' | tr '[:upper:]' '[:lower:]' || true
)
if [[ "$CLUB_ENABLED" == "true" || "$CLUB_ENABLED" == "1" ]]; then
  EXPECT+=" shop-club shop-club-worker"
  CLUB_REQUIRED=1
else
  CLUB_REQUIRED=0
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
for m in shop-auth-migrate shop-catalog-migrate shop-orders-migrate shop-payments-migrate shop-notifications-migrate; do
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' "$m" 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" || "$ex" == "missing/0" ]] || problems+=("$m:$ex")
done
if (( CLUB_REQUIRED )); then
  ex=$(docker inspect -f '{{.State.Status}}/{{.State.ExitCode}}' shop-club-migrate 2>/dev/null || echo "missing/0")
  [[ "$ex" == "exited/0" || "$ex" == "running/0" ]] || problems+=("shop-club-migrate:$ex")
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

n5xx=$(docker logs --since 5m shop-gateway 2>/dev/null | awk '$9 ~ /^5[0-9][0-9]$/ {n++} END{print n+0}')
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
