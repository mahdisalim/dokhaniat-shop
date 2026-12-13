#!/usr/bin/env bash
# Build the stack's images WITHOUT a registry or buildx (e.g. a VM that cannot reach Docker Hub).
# Each new image is layered on an image that is already loaded on this host:
#   * Python services: the base image already has the pinned dependencies; we replace app code,
#     migrations and content, then `docker commit`.
#   * Frontends: `npm ci && next build` runs inside the base frontend image (node:20-alpine), then
#     the standalone output is copied into a fresh container of that image and committed.
# Usage: BASE_IMAGE_PREFIX=<prefix of loaded images> scripts/build-overlay-images.sh [service...]
# Reads IMAGE_PREFIX / IMAGE_TAG / BRAND_* / PUBLIC_BASE_URL / ADMIN_BASE_URL / VENDOR_PANEL_URL from .env.
# Vendor ecosystem images: `... build-overlay-images.sh vendor vendor-panel`; creator panel: `... creator-panel`.
# FEATURE_CLUB / FEATURE_WHOLESALE / FEATURE_CREATORS / FEATURE_TASTE_TEST /
# FEATURE_TASTE_BUILDER_ADMIN from .env are baked into the frontends (NEXT_PUBLIC_*),
# so flipping one needs a rebuild of frontend / admin-frontend.
# (The base frontend image sets NODE_ENV=production, so devDependencies such as typescript are
# installed explicitly with --include=dev; otherwise tsconfig path aliases are not resolved.)
# Requirements must be unchanged vs the base image (otherwise do a normal `docker compose build`),
# except for extra pinned wheels dropped in vendor-wheels/<service>/ (offline: pip --no-index), e.g.
# the vendor service's `cryptography` (KYC field encryption) on top of the orders base image.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
envval() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- || true; }
PREFIX="$(envval IMAGE_PREFIX)"; PREFIX="${PREFIX:-marketplace}"
TAG="$(envval IMAGE_TAG)"; TAG="${TAG:-latest}"
BASE="${BASE_IMAGE_PREFIX:?set BASE_IMAGE_PREFIX (prefix of images already loaded here)}"
BASE_TAG="${BASE_IMAGE_TAG:-latest}"
SERVICES=("$@")
[ ${#SERVICES[@]} -eq 0 ] && SERVICES=(auth catalog orders payments notifications frontend admin-frontend)

# A new service has no base image of its own yet: layer it on a sibling with the same
# dependencies (the vendor service pins the same requirements as orders; the vendor panel is a
# Next.js app like the storefront).
base_of() {
  case "$1" in
    vendor) echo orders ;;
    club) echo orders ;;
    wallet) echo orders ;;
    vendor-panel|creator-panel) echo frontend ;;
    *) echo "$1" ;;
  esac
}

py_service() {
  local svc=$1 c="ovl-$1-$$" src="services/$1"
  docker rm -f "$c" >/dev/null 2>&1 || true
  docker run -d --name "$c" -u root --entrypoint sh "$BASE-$(base_of "$svc"):$BASE_TAG" -c 'sleep 600' >/dev/null
  docker exec "$c" rm -rf /app/app /app/alembic /app/content
  docker cp "$src/app" "$c:/app/app"
  docker cp "$src/alembic" "$c:/app/alembic"
  docker cp "$src/alembic.ini" "$c:/app/alembic.ini"
  if [ -d "$src/content" ]; then docker cp "$src/content" "$c:/app/content"; fi
  docker cp "$src/entrypoint.sh" "$c:/entrypoint.sh"
  if [ "$svc" = "wallet" ]; then
    docker cp "$src/scripts/migrate-ledger-to-wallet" "$c:/usr/local/bin/migrate-ledger-to-wallet"
    docker exec "$c" chmod 755 /usr/local/bin/migrate-ledger-to-wallet
  fi
  if [ -d "vendor-wheels/$svc" ]; then
    docker cp "vendor-wheels/$svc" "$c:/tmp/wheels"
    docker cp "$src/requirements.txt" "$c:/tmp/requirements.txt"
    docker exec "$c" sh -c 'pip install --no-cache-dir --no-index --find-links=/tmp/wheels -r /tmp/requirements.txt -q && rm -rf /tmp/wheels /tmp/requirements.txt'
  fi
  # private upload volume mount point (named volumes inherit this owner on first use)
  if [ "$svc" = "vendor" ]; then docker exec "$c" sh -c 'mkdir -p /data/vendor-media && chown app:app /data/vendor-media'; fi
  docker exec "$c" sh -c 'chown -R app:app /app/app /app/alembic /app/alembic.ini; [ -d /app/content ] && chown -R app:app /app/content; chmod 755 /entrypoint.sh; find /app -name __pycache__ -prune -exec rm -rf {} +; true'
  docker stop -t 1 "$c" >/dev/null
  docker commit --change 'USER app' --change 'WORKDIR /app' --change 'ENTRYPOINT ["/entrypoint.sh"]' \
    --change 'CMD ["serve"]' "$c" "$PREFIX-$svc:$TAG" >/dev/null
  docker rm "$c" >/dev/null
  echo "built $PREFIX-$svc:$TAG (overlay on $BASE-$(base_of "$svc"):$BASE_TAG)"
}

fe_service() {
  local app=$1 c="ovl-$1-$$" base="$BASE-$(base_of "$1"):$BASE_TAG" public_url
  case "$app" in
    admin-frontend) public_url="$(envval ADMIN_BASE_URL)" ;;
    vendor-panel) public_url="$(envval VENDOR_PANEL_URL)" ;;
    creator-panel) public_url="http://$(envval CREATOR_DOMAIN)" ;;
    *) public_url="$(envval PUBLIC_BASE_URL)" ;;
  esac
  if [[ "$app" == admin-frontend || "$app" == vendor-panel || "$app" == creator-panel ]]; then
    mkdir -p "$ROOT/$app/public/images/verticals"
    cp -R "$ROOT/frontend/public/images/verticals/." "$ROOT/$app/public/images/verticals/"
  fi
  # earlier failed runs may leave root-owned build output behind: clean it as root
  docker run --rm -u root -v "$ROOT/$app:/w" --entrypoint sh "$base" -c 'rm -rf /w/.next /w/node_modules'
  docker run --rm -u root --network host -v "$ROOT/$app:/w" -w /w --entrypoint sh \
    -e NEXT_TELEMETRY_DISABLED=1 -e NEXT_PUBLIC_API_BASE="$(envval NEXT_PUBLIC_API_BASE)" \
    -e PUBLIC_BASE_URL="$public_url" -e NEXT_PUBLIC_SHOP_URL="$(envval PUBLIC_BASE_URL)" \
    -e NEXT_PUBLIC_BRAND_NAME="$(envval BRAND_NAME_FA)" -e NEXT_PUBLIC_BRAND_TAGLINE="$(envval BRAND_TAGLINE_FA)" \
    -e NEXT_PUBLIC_BRAND_THEME="$(envval BRAND_THEME)" -e NEXT_PUBLIC_BRAND_KEY="$(envval BRAND_KEY)" \
    -e NEXT_PUBLIC_BRAND_LOGO="$(envval BRAND_LOGO)" -e NEXT_PUBLIC_FEATURE_SMART_PLANNER="$(envval FEATURE_SMART_PLANNER)" \
    -e NEXT_PUBLIC_FEATURE_HOOKAH_READY_SETS="$(envval FEATURE_HOOKAH_READY_SETS)" \
    -e NEXT_PUBLIC_FEATURE_HOOKAH_BUILDER="$(envval FEATURE_HOOKAH_BUILDER)" \
    -e NEXT_PUBLIC_FEATURE_PROJECTS="$(envval FEATURE_PROJECTS)" -e NEXT_PUBLIC_FEATURE_CONSULT="$(envval FEATURE_CONSULT)" \
    -e NEXT_PUBLIC_FEATURE_CONSULT_FAB="$(envval FEATURE_CONSULT_FAB)" \
    -e NEXT_PUBLIC_FEATURE_CLUB="$(envval FEATURE_CLUB)" \
    -e NEXT_PUBLIC_FEATURE_WALLET="$(envval FEATURE_WALLET)" \
    -e NEXT_PUBLIC_FEATURE_WALLET_VENDOR="$(envval FEATURE_WALLET_VENDOR)" \
    -e NEXT_PUBLIC_FEATURE_WALLET_CREATOR="$(envval FEATURE_WALLET_CREATOR)" \
    -e NEXT_PUBLIC_FEATURE_WALLET_OFFERS="$(envval FEATURE_WALLET_OFFERS)" \
    -e NEXT_PUBLIC_FEATURE_WALLET_GIFTS="$(envval FEATURE_WALLET_GIFTS)" \
    -e NEXT_PUBLIC_FEATURE_TASTE_TEST="$(envval FEATURE_TASTE_TEST)" \
    -e NEXT_PUBLIC_FEATURE_TASTE_BUILDER_ADMIN="$(envval FEATURE_TASTE_BUILDER_ADMIN)" \
    -e NEXT_PUBLIC_LOCALE="$(envval NEXT_PUBLIC_LOCALE)" \
    -e NEXT_PUBLIC_BRAND_THEME_COLOR="$(envval BRAND_THEME_COLOR)" \
    -e NEXT_PUBLIC_FEATURE_WHOLESALE="$(envval FEATURE_WHOLESALE)" -e NEXT_PUBLIC_FEATURE_CREATORS="$(envval FEATURE_CREATORS)" \
    -e NEXT_PUBLIC_VENDOR_PANEL_URL="$(envval VENDOR_PANEL_URL)" \
    -e CATALOG_INTERNAL_URL=http://127.0.0.1:9 \
    "$base" -c "npm ci --include=dev --no-audit --no-fund --loglevel=error && npm run build; rc=\$?; chown -R $(id -u):$(id -g) /w; exit \$rc"
  docker rm -f "$c" >/dev/null 2>&1 || true
  docker run -d --name "$c" -u root --entrypoint sh "$base" -c 'sleep 600' >/dev/null
  docker exec "$c" sh -c 'rm -rf /app/* /app/.next'
  docker cp "$app/public" "$c:/app/public"
  docker cp "$app/.next/standalone/." "$c:/app/"
  docker cp "$app/.next/static" "$c:/app/.next/static"
  docker exec "$c" chown -R node:node /app
  docker stop -t 1 "$c" >/dev/null
  docker commit --change 'USER node' --change 'WORKDIR /app' --change 'ENTRYPOINT ["docker-entrypoint.sh"]' \
    --change 'CMD ["node", "server.js"]' "$c" "$PREFIX-$app:$TAG" >/dev/null
  docker rm "$c" >/dev/null
  docker run --rm -u root -v "$ROOT/$app:/w" --entrypoint sh "$base" -c 'rm -rf /w/node_modules'
  echo "built $PREFIX-$app:$TAG (next build inside $base)"
}

BUILT_SERVICES=()
for requested in "${SERVICES[@]}"; do
  # Compose worker/migrate services share the same club image. Accept their names
  # here so offline VM deployments can pass the compose service list directly.
  case "$requested" in
    club|club-worker|club-migrate) s=club ;;
    wallet|wallet-worker|wallet-migrate) s=wallet ;;
    *) s="$requested" ;;
  esac
  if [[ " ${BUILT_SERVICES[*]} " == *" $s "* ]]; then continue; fi
  BUILT_SERVICES+=("$s")
  case "$s" in
    frontend|admin-frontend|vendor-panel|creator-panel) fe_service "$s" ;;
    *) py_service "$s" ;;
  esac
done
