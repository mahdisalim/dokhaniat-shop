#!/usr/bin/env bash
# Run Playwright UI checks against the live shop from the server host. Usage: run-ui.sh <file.mjs> [ONLY=groups]
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${1:-ui-checks.mjs}"
export ADMIN_FILE=/tmp/qa-admin.json
SHOP_HOST="${SHOP_HOST:-shop.local}"
ADMIN_HOST="${ADMIN_HOST:-admin.shop.local}"
E2E_BASE_URL="${E2E_BASE_URL:-http://$SHOP_HOST}"
SHOP_BASE="${SHOP_BASE:-$E2E_BASE_URL}"
ADMIN_BASE="${ADMIN_BASE:-http://$ADMIN_HOST}"
export E2E_BASE_URL SHOP_BASE ADMIN_BASE
cd "$(dirname "$HERE")"
docker compose cp "$HERE/api/mint_admin.py" auth:/tmp/mint_admin.py >/dev/null
docker compose exec -T -e ADMIN_FILE=/tmp/qa-admin.json -e PYTHONPATH=/app auth python /tmp/mint_admin.py 2>/dev/null | grep mint-admin
docker compose cp auth:/tmp/qa-admin.json "$ADMIN_FILE" >/dev/null
docker compose exec -T -u 0 auth rm -f /tmp/qa-admin.json /tmp/mint_admin.py
chmod 600 "$ADMIN_FILE"
mkdir -p /tmp/pw-cache
docker run --rm --network host --add-host="$SHOP_HOST:127.0.0.1" --add-host="$ADMIN_HOST:127.0.0.1" \
  -v "$HERE/playwright:/work:ro" -v "$ADMIN_FILE:$ADMIN_FILE:ro" -v /tmp/pw-cache:/cache \
  -e ADMIN_FILE -e ONLY="${ONLY:-}" -e E2E_BASE_URL -e SHOP_BASE -e ADMIN_BASE \
  mcr.microsoft.com/playwright:v1.48.0-jammy bash -lc \
  'mkdir -p /tmp/w && cd /tmp/w && cp /work/*.mjs . && ( [ -d /cache/node_modules/playwright ] || (cd /cache && npm init -y >/dev/null && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm i -s playwright@1.48.0 >/dev/null) ) && ln -s /cache/node_modules node_modules && node '"$SCRIPT"
RC=$?
rm -f "$ADMIN_FILE"
echo "UI_RC=$RC"
exit $RC
