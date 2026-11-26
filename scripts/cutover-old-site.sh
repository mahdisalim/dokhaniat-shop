#!/usr/bin/env bash
# Post-backup cutover on the shop server: rebuild, migrate, import 28 old-site
# products, then delete the 8 is_demo products without touching order history.
# Usage (on the server, as the deploy user):
#   /srv/isense-shop/scripts/cutover-old-site.sh --data-dir /srv/isense-shop/var/old-site
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
DATA=""
STOCK=15
SKIP_BUILD=0
SKIP_PURGE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --data-dir) DATA="$2"; shift 2;;
    --stock) STOCK="$2"; shift 2;;
    --skip-build) SKIP_BUILD=1; shift;;
    --skip-purge) SKIP_PURGE=1; shift;;
    *) echo "unknown arg $1" >&2; exit 2;;
  esac
done
if [[ -z "$DATA" || ! -f "$DATA/products.json" ]]; then
  echo "need --data-dir pointing at the crawled tree (products.json + images/)" >&2
  exit 2
fi

if [[ "$SKIP_BUILD" -eq 0 ]]; then
  echo "== build + up (migrations run first)"
  docker compose up -d --build
fi

echo "== wait for catalog/orders healthy"
for i in $(seq 1 60); do
  if docker exec shop-catalog python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" >/dev/null 2>&1 \
     && docker exec shop-orders python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" >/dev/null 2>&1; then
    break
  fi
  sleep 2
  if [[ "$i" -eq 60 ]]; then echo "services did not become healthy" >&2; exit 1; fi
done

echo "== alembic heads (inside migrate images / running services)"
docker exec shop-catalog python -m alembic current || true
docker exec shop-orders python -m alembic current || true

echo "== copy import tree into catalog container"
docker exec shop-catalog rm -rf /tmp/old-site
docker cp "$DATA" shop-catalog:/tmp/old-site
# docker cp may wrap the folder as /tmp/old-site/old-site if DATA is a dir named old-site
if docker exec shop-catalog test -f /tmp/old-site/products.json; then
  IMPORT=/tmp/old-site
elif docker exec shop-catalog test -f /tmp/old-site/old-site/products.json; then
  IMPORT=/tmp/old-site/old-site
else
  echo "products.json not found after docker cp" >&2
  docker exec shop-catalog ls -la /tmp/old-site || true
  exit 1
fi

echo "== import products from $IMPORT"
docker exec shop-catalog python -m app.import_old_site --data-dir "$IMPORT" --stock "$STOCK"

if [[ "$SKIP_PURGE" -eq 0 ]]; then
  echo "== demo products (dry-run)"
  DRY=$(docker exec shop-catalog python -m app.purge_demo_products)
  echo "$DRY"
  IDS=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(",".join(str(p["id"]) for p in d.get("products") or []))' "$DRY")
  if [[ -n "$IDS" ]]; then
    echo "== clean orders refs for demo ids $IDS"
    docker exec shop-orders python -m app.purge_demo_refs --ids "$IDS" --yes
    echo "== delete demo products + media"
    docker exec shop-catalog python -m app.purge_demo_products --yes
  else
    echo "no is_demo products found"
  fi
fi

echo "== verify links + flags"
docker exec shop-catalog python -m app.verify_old_site_import

echo "CUTOVER OK"
