"""Loopback-only smoke, running against a disposable test stack."""
from pathlib import Path
import json
import os
import secrets
import subprocess
import time
from urllib import error, request, parse

import jwt

from phase2c_stack import development_stack


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(service, path, method="GET", body=None, headers=None, status=200):
    content_type = "application/json"
    if isinstance(body, tuple):
        body, content_type = body
    elif body is not None:
        body = json.dumps(body).encode()
    req = request.Request(origins[service] + path, data=body, method=method, headers={
        "Content-Type": content_type, **(headers or {}),
    })
    try:
        result = request.build_opener(NoRedirect).open(req, timeout=15)
    except error.HTTPError as exc:
        result = exc
    with result:
        code = result.code
        if code == 302:
            assert status == 302, (service, path, code)
            return result.headers["Location"]
        if result.headers.get("Content-Type", "").startswith("text/csv"):
            assert code == status
            return result.read().decode()
        raw = result.read()
        data = json.loads(raw) if raw else None
        detail = data.get("detail", {}) if isinstance(data, dict) else {}
        diagnostic = detail.get("code") if isinstance(detail, dict) else str(detail)[:130]
        assert code in (status if isinstance(status, tuple) else (status,)), (service, path, code, status, diagnostic)
        return data


def bearer(user_id, role):
    value = jwt.encode({"type": "access", "sub": str(user_id), "role": role, "name": "آزمون"},
                       jwt_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {value}"}


def expect_code(service, path, code, method, body, headers, status):
    result = call(service, path, method, body, headers, status)
    assert result["detail"]["code"] == code, (path, result["detail"]["code"])
    return result


def customer(number):
    body = {"identifier": number}
    issued = call("auth", "/register/verified/request", "POST", body, status=(200, 404))
    if issued.get("detail") == "Not Found":
        password = secrets.token_hex(18)
        pending = call("auth", "/register", "POST", {"phone": number, "password": password})
        identity = call("auth", "/register/verify", "POST", {**body, "code": pending["dev_code"]})
        return identity["user_id"], {"Authorization": f"Bearer {identity['access_token']}"}
    proof = call("auth", "/register/verified/verify", "POST", {**body, "code": issued["dev_code"]})
    identity = call("auth", "/register/verified/complete", "POST", {
        "ticket": proof["ticket"], "password": secrets.token_hex(18), "accept_terms": True,
    })
    return identity["user_id"], {"Authorization": f"Bearer {identity['access_token']}"}


def poll(fn):
    for attempt in range(25):
        result = fn()
        if result:
            return result
        time.sleep(0.4)
    raise AssertionError("Outbox projection did not arrive")


def journey(stack, *, check_failure=False):
    global origins, ih, jwt_secret
    origins, env, docker, _ = stack
    ih = {"X-Internal-Token": env["INTERNAL_API_TOKEN"]}
    jwt_secret = env["JWT_SECRET"]
    admin = bearer(101, "super_admin")
    tag = secrets.token_hex(4)
    buyer, bh = customer("09121230001")
    seller_phone = "09121230002"
    password = secrets.token_hex(18)
    seller_code = call("auth", "/vendor/register", "POST", {"phone": seller_phone, "password": password, "accept_terms": True})["dev_code"]
    seller = call("auth", "/vendor/register/verify", "POST", {"phone": seller_phone, "code": seller_code})
    seller_user = seller["user_id"]
    vh = bearer(seller_user, "vendor")
    vendor = call("catalog", "/internal/vendors", "POST", {
        "slug": f"qa-{tag}", "name_fa": "فروشگاه آزمون", "owner_user_id": seller_user, "status": "active",
        "fulfillment_modes": ["vendor_direct"], "contact": {"city": "تهران"},
        "delivery": {"vendor_direct": {"rate_toman": 0, "eta_days_min": 1, "eta_days_max": 1}},
    }, ih)
    vendor_id = vendor["id"]
    subprocess.run(docker + ["psql", "-U", "postgres", "-d", "vendor", "-q",
                    "-c", f"INSERT INTO vendor_profiles (user_id, catalog_vendor_id, slug, shop_name_fa, status, sales_mode) "
                          f"VALUES ({seller_user},{vendor_id},'qa-{tag}','آزمون','approved','both')"], check=True)
    call("vendor", "/me/wholesale", "PUT", {
        "sales_mode": "both", "wholesale_min_order_toman": 8500,
        "wholesale_required_docs": ["license"], "wholesale_price_visibility": "approved_only",
    }, vh)
    product = call("catalog", "/admin/products", "POST", {
        "sku": f"QA-WHOLESALE-{tag}", "name_fa": "کالای آزمون", "price_toman": 1500, "stock": 0,
    }, admin)
    pid = product["id"]
    offer = call("vendor", "/offers", "POST", {
        "product_id": pid, "sale_mode": "wholesale", "stock": 240, "pack_unit": "carton", "units_per_pack": 10,
        "min_order_qty": 5, "tiers": [{"min_qty": 5, "price_toman": 1200}, {"min_qty": 10, "price_toman": 900}],
        "fulfillment_modes": ["vendor_direct"],
    }, vh)
    if check_failure:
        raise RuntimeError("intentional cleanup check")
    oid = offer["id"]
    path = f"/wholesale/offers?product_id={pid}"
    for headers in ({}, bh):
        public = call("orders", path, headers=headers)["items"][0]
        assert public["price_toman"] is None and not public["tiers"]
    profile = call("orders", "/b2b/me", "PUT", {"business_name": "فروشگاه آزمون", "business_type": "shop",
        "city": "تهران", "address": "نشانی آزمون", "consent": True}, bh)
    expect_code("orders", "/wholesale/access", "docs_missing", "POST", {"vendor_id": vendor_id}, bh, 422)
    body = b'--qa-b2b\r\nContent-Disposition: form-data; name="kind"\r\n\r\nlicense\r\n--qa-b2b\r\nContent-Disposition: form-data; name="file"; filename="qa.pdf"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.4\n% QA fixture\r\n--qa-b2b--\r\n'
    call("orders", "/b2b/me/documents", "POST", (body, "multipart/form-data; boundary=qa-b2b"), bh, 201)
    rel = call("orders", "/wholesale/access", "POST", {"vendor_id": vendor_id}, bh)
    assert rel["status"] == "requested"
    add = "/cart/items?channel=wholesale"
    item = {"product_id": pid, "offer_id": oid}
    expect_code("orders", add, "wholesale_not_approved", "POST", {**item, "qty": 10}, bh, 403)
    poll(lambda: next((row for row in call("vendor", "/wholesale-requests", headers=vh) if row["id"] == rel["id"]), None))
    decision = f"/wholesale-requests/{rel['id']}/decision"
    def shown():
        return call("orders", path, headers=bh)["items"][0]

    assert shown()["access"] == "requested"
    call("vendor", decision, "POST", {"action": "reject", "reason": "مدرک تکمیلی"}, vh)
    assert shown()["access"] == "rejected" and shown()["reason"] == "مدرک تکمیلی" and not shown()["tiers"]
    call("orders", "/wholesale/access", "POST", {"vendor_id": vendor_id}, bh)
    call("orders", f"/wholesale/access/{rel['id']}/withdraw", "POST", {}, bh)
    assert shown()["access"] == "withdrawn"
    call("orders", "/wholesale/access", "POST", {"vendor_id": vendor_id}, bh)
    call("vendor", decision, "POST", {"action": "approve"}, vh)
    assert shown()["access"] == "approved" and shown()["price_toman"] == 1200
    suspension = f"/admin/vendors/{vendor_id}/wholesale-suspension"
    call("catalog", suspension, "PATCH", {"suspended": True, "reason": "آزمون وضعیت دسترسی"}, admin)
    assert shown()["access"] == "suspended" and not shown()["tiers"]
    call("catalog", suspension, "PATCH", {"suspended": False, "reason": "پایان آزمون"}, admin)
    assert shown()["access"] == "approved"
    print("PASS seller row states, reason, withdrawal and vendor suspension without private prices")
    expect_code("orders", add, "below_moq", "POST", {**item, "qty": 4}, bh, 422)
    cart = call("orders", add, "POST", {**item, "qty": 5}, bh)
    assert cart["checkout_blocked"]
    cart = call("orders", f"/cart/items/{pid}?channel=wholesale", "PATCH", {"qty": 10}, bh)
    assert cart["total_toman"] == 9000 and not cart["checkout_blocked"]
    address = call("orders", "/addresses", "POST", {"full_name": "آزمون", "phone": "09121230000", "city": "تهران",
                                                    "line1": "نشانی آزمون"}, bh)
    checkout = {"channel": "wholesale", "shipping_address": "نشانی آزمون", "address_id": address["id"]}
    quote = call("orders", "/checkout/delivery-options", "POST", checkout, bh)
    assert quote["groups"][0]["chosen"]
    order = call("orders", "/checkout", "POST", checkout, bh)
    order_id = order["id"]
    assert order["items"][0]["units_per_pack"] == 10 and order["channel"] == "wholesale"
    started = call("payments", "/pay", "POST", {"order_id": order_id, "gateway_code": "fake"}, bh)
    query = parse.urlparse(started["redirect_url"]).query
    assert "paid=" in call("payments", "/callback?" + query, status=302)
    print("PASS private tiers, document workflow, buyer approval, separate cart, pack checkout and fake payment")
    vo_id = order["vendor_orders"][0]["id"]
    for state in ("accepted", "shipped", "delivered"):
        call("orders", f"/internal/vendor-orders/{vo_id}/status", "POST", {
            "vendor_id": vendor_id, "status": state, "tracking_code": "123456789012345", "actor": "vendor:qa",
        }, ih)
    stock = call("catalog", f"/internal/offers?ids={oid}", headers=ih)[0]
    assert stock["stock"] == 140 and stock["reserved"] == 0
    call("payments", f"/admin/finance/sync?order_id={order_id}", "POST", {}, admin)
    ledger = call("payments", f"/admin/finance/orders/{order_id}", headers=admin)
    assert ledger["balanced"]
    assert {row["channel"] for row in ledger["entries"]} == {"wholesale"}
    print("PASS seller dispatch, 100-unit stock decrement and balanced wholesale ledger")
    call("vendor", decision, "POST", {"action": "suspend", "reason": "آزمون توسعه"}, vh)
    expect_code("orders", add, "wholesale_not_approved", "POST", {**item, "qty": 10}, bh, 403)
    for action in ("block", "unblock"):
        call("orders", f"/admin/wholesale/profiles/{profile['id']}/{action}", "POST", {"reason": "آزمون توسعه"}, admin)
    print("PASS seller suspension and platform emergency block/unblock")
    payout = call("payments", "/admin/payouts", "POST", {"vendor_ids": [vendor_id]}, admin)
    csv_text = call("payments", f"/admin/payouts/{payout['id']}/csv", headers=admin)
    assert "wholesale" in csv_text
    print("PASS payout CSV channel")
    return dict(order_id=order_id, shipment=vo_id, vendor_id=vendor_id, buyer=bh,
                admin=admin, seller=vh, item=item, decision=decision, checkout=checkout, offer_id=oid)


def run_smoke(journey):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-failure-cleanup", action="store_true")
    args = parser.parse_args()
    try:
        with development_stack() as stack:
            name = stack[2][-1]
            work = Path(stack[1]["B2B_MEDIA_DIR"]).parent
            journey(stack, check_failure=args.check_failure_cleanup)
    except RuntimeError as err:
        if not args.check_failure_cleanup or str(err) != "intentional cleanup check":
            raise
    else:
        assert not args.check_failure_cleanup, "failure was not injected"
    assert not work.exists(), "temporary media or logs survived cleanup"
    containers = subprocess.check_output(["docker", "ps", "-aq", "--filter", f"name=^{name}$"], text=True)
    assert not containers.strip(), "disposable database survived cleanup"
    print("PASS disposable stack cleanup")
