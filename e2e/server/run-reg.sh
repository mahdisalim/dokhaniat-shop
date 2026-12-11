#!/usr/bin/env bash
# Full UI regression (desktop 1280 + mobile 390) then QA cleanup. Usage: run-reg.sh
set -u
HERE="$(cd "$(dirname "$0")/.." && pwd)"
export ADMIN_FILE=/tmp/qa-admin.json META_FILE=/tmp/qa-meta.json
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
python3 "$HERE/server/code-helper.py" & HELPER=$!
mkdir -p /tmp/reg-out /tmp/pw-cache; rm -f /tmp/reg-out/reg-meta-*.json; chmod 777 /tmp/reg-out
RC=0
for VP in ${REG_VPS:-1280 390}; do
  # fresh rate-limit window per viewport: one IP doing two full journeys back to back is not normal use
  for pat in "rl:otp_send:*" "rl:otp_send_day:*" "rl:register:*" "rl:login:*" "rl:otp_verify:*" "rl:ticket:*"; do
    docker exec shop-redis redis-cli --scan --pattern "$pat" | xargs -r docker exec -i shop-redis redis-cli del >/dev/null 2>&1 || true
  done
  docker run --rm --network host --add-host="$SHOP_HOST:127.0.0.1" --add-host="$ADMIN_HOST:127.0.0.1" \
    -v "$HERE/playwright:/work:ro" -v "$ADMIN_FILE:$ADMIN_FILE:ro" -v /tmp/pw-cache:/cache -v /tmp/reg-out:/out \
    -e ADMIN_FILE -e OUT_META=/out/reg-meta-$VP.json -e VIEWPORTS=$VP -e E2E_BASE_URL -e SHOP_BASE -e ADMIN_BASE \
    mcr.microsoft.com/playwright:v1.48.0-jammy bash -lc \
    'mkdir -p /tmp/w && cd /tmp/w && cp /work/*.mjs . && ln -s /cache/node_modules node_modules && node regression.mjs' || RC=1
done
kill $HELPER 2>/dev/null
echo "UI_RC=$RC"
python3 - <<'PY'
import json, os
import glob
dst = os.environ["META_FILE"]
base = json.load(open(dst)) if os.path.exists(dst) else {}
m = {}
for src in glob.glob("/tmp/reg-out/reg-meta-*.json"):
    for k, v in json.load(open(src)).items():
        m.setdefault(k, []).extend(v); base.setdefault(k, []).extend(v)
json.dump(base, open(dst, "w")); os.chmod(dst, 0o600)
print("meta merged", {k: len(v) for k, v in m.items()})
PY
echo "===== cleanup ====="
python3 "$HERE/server/cleanup.py"
rm -f "$ADMIN_FILE" /tmp/reg-out/reg-meta-*.json
exit $RC
