#!/usr/bin/env bash
# Build the stack's images WITHOUT a registry or buildx (e.g. a VM that cannot reach Docker Hub).
# Each new image is layered on an image that is already loaded on this host:
#   * Python services: the base image already has the pinned dependencies; we replace app code,
#     migrations and content, then `docker commit`.
#   * Frontends: `npm ci && next build` runs inside the base frontend image (node:20-alpine), then
#     the standalone output is copied into a fresh container of that image and committed.
# Usage: BASE_IMAGE_PREFIX=<prefix of loaded images> scripts/build-overlay-images.sh [service...]
# Reads IMAGE_PREFIX / IMAGE_TAG / BRAND_* / PUBLIC_BASE_URL / ADMIN_BASE_URL from .env.
# Requirements must be unchanged vs the base image (otherwise do a normal `docker compose build`).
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

py_service() {
  local svc=$1 c="ovl-$1-$$" src="services/$1"
  docker rm -f "$c" >/dev/null 2>&1 || true
  docker run --name "$c" -u root --entrypoint sh "$BASE-$svc:$BASE_TAG" -c 'rm -rf /app/app /app/alembic /app/content' >/dev/null
  docker cp "$src/app" "$c:/app/app"
  docker cp "$src/alembic" "$c:/app/alembic"
  docker cp "$src/alembic.ini" "$c:/app/alembic.ini"
  [ -d "$src/content" ] && docker cp "$src/content" "$c:/app/content"
  docker cp "$src/entrypoint.sh" "$c:/entrypoint.sh"
  docker commit -q --change 'USER app' --change 'WORKDIR /app' --change 'ENTRYPOINT ["/entrypoint.sh"]' \
    --change 'CMD ["serve"]' "$c" "$PREFIX-$svc:$TAG" >/dev/null
  docker rm "$c" >/dev/null
  echo "built $PREFIX-$svc:$TAG (overlay on $BASE-$svc:$BASE_TAG)"
}

fe_service() {
  local app=$1 c="ovl-$1-$$" base="$BASE-$1:$BASE_TAG" public_url
  if [ "$app" = "admin-frontend" ]; then public_url="$(envval ADMIN_BASE_URL)"; else public_url="$(envval PUBLIC_BASE_URL)"; fi
  rm -rf "$app/.next" "$app/node_modules"
  docker run --rm -u root --network host -v "$ROOT/$app:/w" -w /w --entrypoint sh \
    -e NEXT_TELEMETRY_DISABLED=1 -e NEXT_PUBLIC_API_BASE="$(envval NEXT_PUBLIC_API_BASE)" \
    -e PUBLIC_BASE_URL="$public_url" -e NEXT_PUBLIC_SHOP_URL="$(envval PUBLIC_BASE_URL)" \
    -e NEXT_PUBLIC_BRAND_NAME="$(envval BRAND_NAME_FA)" -e NEXT_PUBLIC_BRAND_TAGLINE="$(envval BRAND_TAGLINE_FA)" \
    -e NEXT_PUBLIC_BRAND_THEME="$(envval BRAND_THEME)" -e NEXT_PUBLIC_BRAND_KEY="$(envval BRAND_KEY)" \
    -e CATALOG_INTERNAL_URL=http://127.0.0.1:9 \
    "$base" -c "npm ci --no-audit --no-fund --loglevel=error && npm run build && chown -R $(id -u):$(id -g) /w" 
  docker rm -f "$c" >/dev/null 2>&1 || true
  docker run --name "$c" -u root --entrypoint sh "$base" -c 'rm -rf /app/* /app/.next' >/dev/null
  docker cp "$app/public" "$c:/app/public"
  docker cp "$app/.next/standalone/." "$c:/app/"
  docker cp "$app/.next/static" "$c:/app/.next/static"
  docker commit -q --change 'USER node' --change 'WORKDIR /app' --change 'ENTRYPOINT ["docker-entrypoint.sh"]' \
    --change 'CMD ["node", "server.js"]' "$c" "$PREFIX-$app:$TAG" >/dev/null
  docker rm "$c" >/dev/null
  rm -rf "$app/node_modules"
  echo "built $PREFIX-$app:$TAG (next build inside $base)"
}

for s in "${SERVICES[@]}"; do
  case "$s" in
    frontend|admin-frontend) fe_service "$s" ;;
    *) py_service "$s" ;;
  esac
done
