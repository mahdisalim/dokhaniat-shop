#!/usr/bin/env bash
# Run live API checks on the shop server host, then clean QA data. Usage: run-api.sh <check_script.py> [...]
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
export ADMIN_FILE=/tmp/qa-admin.json META_FILE=/tmp/qa-meta.json
SHOP_URL="${SHOP_URL:-${E2E_BASE_URL:-http://127.0.0.1}}"
SHOP_HOST="${SHOP_HOST:-shop.local}"
ADMIN_HOST="${ADMIN_HOST:-admin.shop.local}"
export SHOP_URL E2E_BASE_URL SHOP_HOST ADMIN_HOST
cd "$(dirname "$HERE")"
docker compose cp "$HERE/api/mint_admin.py" auth:/tmp/mint_admin.py >/dev/null
docker compose exec -T -e ADMIN_FILE=/tmp/qa-admin.json -e PYTHONPATH=/app auth python /tmp/mint_admin.py
docker compose cp auth:/tmp/qa-admin.json "$ADMIN_FILE" >/dev/null
docker compose exec -T -u 0 auth rm -f /tmp/qa-admin.json /tmp/mint_admin.py
chmod 600 "$ADMIN_FILE"
RC=0
for s in "$@"; do
  echo "===== $s ====="
  python3 "$HERE/api/$s" || RC=1
done
echo "===== cleanup ====="
python3 "$HERE/server/cleanup.py" || RC=1
rm -f "$ADMIN_FILE"
echo "API_E2E_RC=$RC"
exit $RC
