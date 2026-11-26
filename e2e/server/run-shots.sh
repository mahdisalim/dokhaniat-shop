#!/usr/bin/env bash
# Screenshot imported product + section pages. Usage: run-shots.sh [outdir]
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-/tmp/isense-shots}"
mkdir -p "$OUT" /tmp/pw-cache
chmod 777 "$OUT"
docker run --rm --network host --add-host=shop.isense.lan:127.0.0.1 \
  -v "$HERE/playwright:/work:ro" -v /tmp/pw-cache:/cache -v "$OUT:/out" \
  -e SHOT_DIR=/out -e SHOP_BASE=http://shop.isense.lan \
  mcr.microsoft.com/playwright:v1.48.0-jammy bash -lc \
  'mkdir -p /tmp/w && cd /tmp/w && cp /work/*.mjs . && ( [ -d /cache/node_modules/playwright ] || (cd /cache && npm init -y >/dev/null && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm i -s playwright@1.48.0 >/dev/null) ) && ln -s /cache/node_modules node_modules && node imported-shots.mjs'
echo "SHOTS_DIR=$OUT"
ls -l "$OUT"
