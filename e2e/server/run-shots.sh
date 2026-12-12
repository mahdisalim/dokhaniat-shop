#!/usr/bin/env bash
# Screenshot imported product + section pages. Usage: run-shots.sh [outdir]
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-/tmp/marketplace-shots}"
SHOP_HOST="${SHOP_HOST:-shop.local}"
E2E_BASE_URL="${E2E_BASE_URL:-http://$SHOP_HOST}"
SHOP_BASE="${SHOP_BASE:-$E2E_BASE_URL}"
export E2E_BASE_URL SHOP_BASE
mkdir -p "$OUT" /tmp/pw-cache
chmod 777 "$OUT"
docker run --rm --network host --add-host="$SHOP_HOST:127.0.0.1" \
  -v "$HERE/playwright:/work:ro" -v /tmp/pw-cache:/cache -v "$OUT:/out" \
  -e SHOT_DIR=/out -e E2E_BASE_URL -e SHOP_BASE \
  mcr.microsoft.com/playwright:v1.48.0-jammy bash -lc \
  'mkdir -p /tmp/w && cd /tmp/w && cp /work/*.mjs . && ( [ -d /cache/node_modules/playwright ] || (cd /cache && npm init -y >/dev/null && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm i -s playwright@1.48.0 >/dev/null) ) && ln -s /cache/node_modules node_modules && node imported-shots.mjs'
echo "SHOTS_DIR=$OUT"
ls -l "$OUT"
