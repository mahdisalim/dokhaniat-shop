#!/usr/bin/env bash
# End-to-end smoke against a running stack (guest builder → OTP merge → paid + admin).
# Guest cart uses a temporary priced in-stock product (QA-SMOKE-BUY) and asserts
# that call-for-price items cannot be added.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="${1:-http://127.0.0.1:8090}"
HOST_HEADER="${SMOKE_HOST:-${SHOP_DOMAIN:-shop.local}}"
ADMIN_HOST="${SMOKE_ADMIN_HOST:-${ADMIN_DOMAIN:-admin.shop.local}}"
CURL=(curl -fsS -H "Host: $HOST_HEADER")
ACURL=(curl -fsS -H "Host: $ADMIN_HOST")
QA_SKU="${QA_SKU:-QA-SMOKE-$(python3 -c 'import secrets; print(secrets.token_hex(8))')}"
QA_CLEANUP_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
# curl that does not fail on 4xx (for negative assertions)
CURLS=(curl -sS -H "Host: $HOST_HEADER")

qa_catalog() {
  # $1 = create|cleanup — run scripts/qa_temp_product.py inside shop-catalog
  local cmd="${1:?}"
  docker cp "$ROOT/scripts/qa_temp_product.py" shop-catalog:/tmp/qa_temp_product.py >/dev/null
  docker exec -w /app \
    -e PYTHONPATH=/app \
    -e QA_SKU="$QA_SKU" \
    -e QA_CLEANUP_TOKEN="$QA_CLEANUP_TOKEN" \
    shop-catalog python /tmp/qa_temp_product.py "$cmd"
}

QA_EMAIL=""
QA_ORDER_ID=""
QA_GUEST_TOKEN=""
CLEANED=0
cleanup_qa() {
  if [[ "$CLEANED" -eq 1 ]]; then return 0; fi
  CLEANED=1
  if [[ -n "${QA_EMAIL:-}" || -n "${QA_ORDER_ID:-}" || -n "${QA_GUEST_TOKEN:-}" ]]; then
    QA_EMAIL="${QA_EMAIL:-}" QA_ORDER_ID="${QA_ORDER_ID:-}" QA_GUEST_TOKEN="${QA_GUEST_TOKEN:-}" \
      QA_SKU="$QA_SKU" QA_CLEANUP_TOKEN="$QA_CLEANUP_TOKEN" \
      python3 "$ROOT/scripts/qa_smoke_cleanup.py" --apply || true
  fi
  if [[ -n "${QA_CLEANUP_TOKEN:-}" ]]; then
    qa_catalog cleanup >/dev/null 2>&1 || true
  fi
  docker exec shop-catalog rm -f /tmp/qa_temp_product.py >/dev/null 2>&1 || true
}
trap cleanup_qa EXIT

echo "== health =="
"${CURL[@]}" "$BASE/health" | grep -q ok
"${CURL[@]}" "$BASE/api/auth/health" | grep -q auth
"${CURL[@]}" "$BASE/api/catalog/health" | grep -q catalog
"${CURL[@]}" "$BASE/api/orders/health" | grep -q orders
"${CURL[@]}" "$BASE/api/payments/health" | grep -q payments

echo "== builder meta/recommend =="
"${CURL[@]}" "$BASE/api/catalog/builder/meta" | grep -q rooms
REC=$("${CURL[@]}" -H "Content-Type: application/json" -d '{"budget_toman":150000000,"rooms":{"living":1},"building_state":"ready","priorities":["comfort"]}' "$BASE/api/catalog/builder/recommend")
python3 -c "import json,sys; d=json.load(sys.stdin); assert d.get('status') in ('ok','partial','insufficient',None) or 'packages' in d or 'message_fa' in d; print('builder', d.get('status'), d.get('message_fa','')[:80])" <<<"$REC"

echo "== purchasable QA product + call-for-price guard =="
CREATED=$(qa_catalog create | tail -1)
echo "qa product ready"
BUY_PID=$(python3 -c "import json,sys; print(json.loads(sys.argv[1])['id'])" "$CREATED")
PROD=$("${CURL[@]}" "$BASE/api/catalog/products")
CFR_PID=$(python3 -c "import json,sys; d=json.loads(sys.argv[1]); c=[p['id'] for p in d if p.get('price_on_request')]; assert c, 'no call-for-price product in catalog'; print(c[0])" "$PROD")
echo "== guest cart =="
GC=$("${CURL[@]}" -H "Content-Type: application/json" -X POST "$BASE/api/orders/guest/cart")
GTOKEN=$(python3 -c "import json,sys; print(json.load(sys.stdin)['guest_token'])" <<<"$GC")
QA_GUEST_TOKEN="$GTOKEN"
# call-for-price must be refused (do not use curl -f)
CFR_ADD=$("${CURLS[@]}" -w "\n%{http_code}" -H "Content-Type: application/json" -H "X-Guest-Token: $GTOKEN" \
  -d "{\"product_id\":$CFR_PID,\"qty\":1}" "$BASE/api/orders/guest/cart/items")
python3 -c "
import json,sys
raw=sys.argv[1]
body,code=raw.rsplit('\n',1)
d=json.loads(body)
detail=d.get('detail') or d
assert code=='400', (code, body[:200])
assert detail.get('code')=='price_on_request', detail
print('call-for-price blocked')
" "$CFR_ADD"
# priced in-stock QA product must go into the cart
PID=$BUY_PID
"${CURL[@]}" -H "Content-Type: application/json" -H "X-Guest-Token: $GTOKEN" \
  -d "{\"product_id\":$PID,\"qty\":1}" "$BASE/api/orders/guest/cart/items" >/dev/null
echo "purchasable product in guest cart"

PHONE="09999990080"
EMAIL="qa.smoke.p4c.$(date +%s)@example.com"
QA_EMAIL="$EMAIL"
PASS="$(python3 -c 'import secrets; print("Qa-" + secrets.token_hex(9))')"
echo "== signup + verify (QA email) =="
REG=$("${CURL[@]}" -H "Content-Type: application/json" \
  -d "{\"identifier\":\"$EMAIL\"}" \
  "$BASE/api/auth/register/verified/request")
CODE=$(python3 -c "import json,sys; print((json.loads(sys.argv[1]) or {}).get('dev_code') or '')" "$REG")
if [[ -z "$CODE" ]]; then
  CODE=$(python3 -c '
import re, subprocess, sys, time
target = sys.argv[1]
for _ in range(12):
    out = subprocess.run(["docker", "logs", "--since", "3m", "shop-auth"], capture_output=True, text=True)
    text = out.stdout + out.stderr
    for line in reversed(text.splitlines()):
        if "DevLog" in line and target in line:
            m = re.findall(r"(\d{6})", line.split(target, 1)[-1])
            if m:
                print(m[-1])
                raise SystemExit(0)
    time.sleep(0.5)
raise SystemExit("otp-code-not-found")
' "$EMAIL")
fi
[[ -n "$CODE" ]] || { echo "signup code not available for QA email"; exit 1; }
PROOF=$("${CURL[@]}" -H "Content-Type: application/json" \
  -d "{\"identifier\":\"$EMAIL\",\"code\":\"$CODE\"}" \
  "$BASE/api/auth/register/verified/verify")
TICKET=$(python3 -c "import json,sys; print(json.load(sys.stdin)['ticket'])" <<<"$PROOF")
TOK=$("${CURL[@]}" -H "Content-Type: application/json" \
  -d "{\"ticket\":\"$TICKET\",\"password\":\"$PASS\",\"accept_terms\":true}" \
  "$BASE/api/auth/register/verified/complete")
ACCESS=$(python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])" <<<"$TOK")
AUTH=( -H "Authorization: Bearer $ACCESS" )

echo "== merge guest =="
"${CURL[@]}" "${AUTH[@]}" -H "Content-Type: application/json" -H "X-Guest-Token: $GTOKEN" \
  -X POST "$BASE/api/orders/cart/merge-guest" >/dev/null || true

echo "== checkout + pay =="
ADDR=$("${CURL[@]}" "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"label":"Smoke","full_name":"Smoke QA","phone":"09999990080","city":"تهران","line1":"نشانی آزمون","postal_code":"1234567890","is_default":true}' \
  "$BASE/api/orders/addresses")
AID=$(python3 -c "import json,sys; print(json.load(sys.stdin)['id'])" <<<"$ADDR")
ORDER=$("${CURL[@]}" "${AUTH[@]}" -H "Content-Type: application/json" \
  -d "{\"address_id\":$AID}" "$BASE/api/orders/checkout")
OID=$(python3 -c "import json,sys; print(json.load(sys.stdin)['id'])" <<<"$ORDER")
QA_ORDER_ID="$OID"
PAY=$("${CURL[@]}" "${AUTH[@]}" -H "Content-Type: application/json" \
  -d "{\"order_id\":$OID,\"gateway_code\":\"fake\"}" "$BASE/api/payments/pay")
REDIR=$(python3 -c "import json,sys; print(json.load(sys.stdin)['redirect_url'])" <<<"$PAY")
PATHQ=$(python3 -c "from urllib.parse import urlparse; u=urlparse('$REDIR'); print(u.path + ('?' + u.query if u.query else ''))")
curl -fsS -o /dev/null -H "Host: $HOST_HEADER" "$BASE$PATHQ" || true
sleep 1
ORD=$("${CURL[@]}" "${AUTH[@]}" "$BASE/api/orders/orders/$OID")
python3 -c "import json,sys; o=json.load(sys.stdin); assert o.get('paid_at'), o.get('status'); print('ORDER_PAID', o['id'], o.get('status'))" <<<"$ORD"

echo "== consultation =="
"${CURL[@]}" "${AUTH[@]}" -H "Content-Type: application/json" \
  -d "{\"contact_name\":\"Smoke\",\"phone\":\"$PHONE\",\"note_fa\":\"smoke\",\"package_snapshot\":{\"items\":[{\"product_id\":$PID,\"qty\":1,\"unit_price_toman\":1}]}}" \
  "$BASE/api/orders/consultations" >/dev/null

echo "== admin login (email/password from env or skip detailed) =="
if [[ -n "${SMOKE_ADMIN_EMAIL:-}" && -n "${SMOKE_ADMIN_PASSWORD:-}" ]]; then
  ATOK=$("${ACURL[@]}" -H "Content-Type: application/json" \
    -d "{\"email\":\"$SMOKE_ADMIN_EMAIL\",\"password\":\"$SMOKE_ADMIN_PASSWORD\"}" \
    "$BASE/api/auth/login")
  AACCESS=$(python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])" <<<"$ATOK")
  AAUTH=( -H "Authorization: Bearer $AACCESS" )
  "${ACURL[@]}" "${AAUTH[@]}" "$BASE/api/catalog/admin/products?page=1" | grep -q items
  "${ACURL[@]}" "${AAUTH[@]}" -H "Content-Type: application/json" \
    -d "{\"ids\":[$PID],\"action\":\"activate\"}" "$BASE/api/catalog/admin/products/bulk" >/dev/null
  for state in accepted preparing; do
    "${ACURL[@]}" "${AAUTH[@]}" -X PATCH -H "Content-Type: application/json" \
      -d "{\"status\":\"$state\"}" "$BASE/api/orders/admin/orders/$OID" >/dev/null
  done
  "${ACURL[@]}" "${AAUTH[@]}" "$BASE/api/catalog/admin/audit" | grep -q items
  "${ACURL[@]}" "${AAUTH[@]}" "$BASE/api/orders/admin/consultations" | grep -q phone
  "${ACURL[@]}" "${AAUTH[@]}" "$BASE/api/catalog/admin/builder/rules" >/dev/null
  echo "ADMIN_SMOKE_OK"
else
  echo "ADMIN_SMOKE_SKIPPED (set SMOKE_ADMIN_EMAIL/PASSWORD)"
fi

echo "SMOKE_OK"
