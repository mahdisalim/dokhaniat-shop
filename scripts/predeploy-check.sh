#!/usr/bin/env bash
# CI-equivalent pre-deploy gate (#24). No Gitea runner exists, so this runs by hand
# (or from the deploy script) before every deploy:
#   1) pytest for all 7 services     2) tsc + next build for all 4 frontends
#   3) shell syntax of ops scripts   4) optional: nginx -t (needs docker)
# Usage: scripts/predeploy-check.sh [--python /path/to/venv/bin/python] [--skip-build]
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY=python3; BUILD=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --python) PY="$2"; shift 2;;
    --skip-build) BUILD=0; shift;;
    *) echo "unknown arg $1"; exit 2;;
  esac
done
fail=0
step() { printf '\n== %s\n' "$1"; }

# Read only the small KEY=value subset used here; never source the deployment .env file.
env_value() {
  local key=$1 line name value
  if [[ -v $key ]]; then
    printf '%s' "${!key}"
    return
  fi
  [[ -f "$ROOT/.env" ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" =~ ^[[:space:]]*# ]] && continue
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    name=${BASH_REMATCH[1]}
    [[ "$name" == "$key" ]] || continue
    value=${BASH_REMATCH[2]}
    if [[ "$value" =~ ^(.*[^[:space:]])[[:space:]]+#.*$ ]]; then value=${BASH_REMATCH[1]}; fi
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    first=${value:0:1}; last=${value: -1}
    if [[ "$first" == '"' && "$last" == '"' ]] || [[ "$first" == "'" && "$last" == "'" ]]; then
      value=${value:1:${#value}-2}
    fi
    printf '%s' "$value"
    return
  done < "$ROOT/.env"
}

env_defined() {
  local key=$1 line
  [[ -v $key ]] && return 0
  [[ -f "$ROOT/.env" ]] || return 1
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" =~ ^[[:space:]]*# ]] && continue
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)= ]] || continue
    [[ "${BASH_REMATCH[1]}" == "$key" ]] && return 0
  done < "$ROOT/.env"
  return 1
}

for key in SITE_CONTENT_PATH BRAND_NAME_FA BRAND_THEME BRAND_KEY ADMIN_BASE_URL; do
  if ! env_defined "$key" || [[ -z "$(env_value "$key")" ]]; then
    echo "هشدار: $key تنظیم نشده است؛ مقدار خنثی Compose ممکن است برند یا محتوای سایت را تغییر دهد"
  fi
done

if ! env_defined COMPOSE_PROFILES; then
  echo "هشدار: بررسی volume کیف پول انجام نشد؛ COMPOSE_PROFILES تعریف نشده است"
else
  profiles=$(env_value COMPOSE_PROFILES)
  wallet_profile=0
  IFS=',' read -r -a profile_names <<< "$profiles"
  for profile in "${profile_names[@]}"; do
    profile="${profile#"${profile%%[![:space:]]*}"}"
    profile="${profile%"${profile##*[![:space:]]}"}"
    [[ "$profile" == wallet ]] && wallet_profile=1
  done
  if [[ $wallet_profile == 1 ]]; then
    step "wallet volume preflight"
    if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
      echo "wallet profile is enabled, but Docker is unavailable; cannot verify Wallet data volumes"
      fail=1
    else
      wallet_pgdata=$(env_value WALLET_PGDATA_VOLUME)
      wallet_wal_archive=$(env_value WALLET_WAL_ARCHIVE_VOLUME)
      wallet_pgdata=${wallet_pgdata:-dokhaniat_wallet_pgdata}
      wallet_wal_archive=${wallet_wal_archive:-dokhaniat_wallet_wal_archive}
      for volume in "$wallet_pgdata" "$wallet_wal_archive"; do
        if ! docker volume inspect "$volume" >/dev/null 2>&1; then
          echo "wallet profile is enabled, but required Docker volume '$volume' does not exist; verify .env and create/restore it before deploy"
          fail=1
        fi
      done
    fi
  fi
fi

for s in auth catalog orders payments notifications club vendor creator; do
  step "pytest $s"
  ( cd "$ROOT/services/$s" && "$PY" -m pytest -q -p no:cacheprovider 2>&1 | tail -2 ) | tee /tmp/predeploy-$s.log
  grep -qE "[0-9]+ passed" /tmp/predeploy-$s.log && ! grep -qE "failed|error" /tmp/predeploy-$s.log || fail=1
done
for fe in frontend admin-frontend vendor-panel creator-panel; do
  step "tsc $fe"
  ( cd "$ROOT/$fe" && npx --no-install tsc --noEmit -p . ) || fail=1
  if [[ $BUILD == 1 ]]; then
    step "next build $fe"
    ( cd "$ROOT/$fe" && CATALOG_INTERNAL_URL=http://127.0.0.1:9 npx --no-install next build >/tmp/predeploy-build-$fe.log 2>&1 ) && echo "build ok" || { echo "build FAILED (see /tmp/predeploy-build-$fe.log)"; fail=1; }
  fi
done
step "shell syntax"
for f in "$ROOT"/scripts/*.sh "$ROOT"/ops/monitor/*.sh "$ROOT"/e2e/server/*.sh; do bash -n "$f" || { echo "syntax: $f"; fail=1; }; done
if docker info >/dev/null 2>&1; then
  step "nginx -t (gateway)"
  # Render the templates exactly like the gateway container does. Wallet is an
  # optional Compose-profile service (wallet:8000), so validate both gate states.
  for feature_wallet in false true; do
    docker run --rm -v "$ROOT/gateway/templates:/etc/nginx/templates:ro" -e NGINX_ENVSUBST_OUTPUT_DIR=/etc/nginx \
      -e SHOP_DOMAIN=shop.local -e ADMIN_DOMAIN=admin.shop.local -e ADMIN_DOMAIN_ALIASES= \
      -e CREATOR_DOMAIN=creator.local -e FEATURE_CREATORS=false -e GATEWAY_RESOLVER=127.0.0.11 \
      -e UPSTREAM_FRONTEND=http://frontend:3000 -e UPSTREAM_ADMIN_FRONTEND=http://admin-frontend:3000 \
      -e UPSTREAM_AUTH=http://auth:8000 -e UPSTREAM_CATALOG=http://catalog:8000 \
      -e UPSTREAM_ORDERS=http://orders:8000 -e UPSTREAM_PAYMENTS=http://payments:8000 \
      -e UPSTREAM_CREATOR=http://creator:8000 -e UPSTREAM_CREATOR_PANEL=http://creator-panel:3000 \
      -e UPSTREAM_VENDOR=http://vendor:8000 -e UPSTREAM_CLUB=http://club:8000 \
      -e FEATURE_WALLET="$feature_wallet" -e UPSTREAM_WALLET=http://wallet:8000 \
      nginx:1.28.3-alpine sh -c '/docker-entrypoint.d/20-envsubst-on-templates.sh >/dev/null && nginx -t -q' || fail=1
  done
fi
echo
if [[ $fail == 0 ]]; then echo "PREDEPLOY OK"; else echo "PREDEPLOY FAILED"; fi
exit $fail
