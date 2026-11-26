#!/usr/bin/env bash
# CI-equivalent pre-deploy gate (#24). No Gitea runner exists, so this runs by hand
# (or from the deploy script) before every deploy:
#   1) pytest for all 5 services     2) tsc + next build for both frontends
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
for s in auth catalog orders payments notifications; do
  step "pytest $s"
  ( cd "$ROOT/services/$s" && "$PY" -m pytest -q -p no:cacheprovider 2>&1 | tail -2 ) | tee /tmp/predeploy-$s.log
  grep -qE "[0-9]+ passed" /tmp/predeploy-$s.log && ! grep -qE "failed|error" /tmp/predeploy-$s.log || fail=1
done
for fe in frontend admin-frontend; do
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
  docker run --rm -v "$ROOT/gateway/nginx.conf:/etc/nginx/nginx.conf:ro" -v "$ROOT/gateway/snippets:/etc/nginx/snippets:ro" \
    --add-host frontend:127.0.0.1 --add-host admin-frontend:127.0.0.1 --add-host auth:127.0.0.1 --add-host catalog:127.0.0.1 \
    --add-host orders:127.0.0.1 --add-host payments:127.0.0.1 nginx:1.28.3-alpine nginx -t -q || fail=1
fi
echo
if [[ $fail == 0 ]]; then echo "PREDEPLOY OK"; else echo "PREDEPLOY FAILED"; fi
exit $fail
