"""Exercise the customer, creator, seller and admin Auth realms through their gateways.

This script is intended for a fresh, disposable CI Compose stack only. It creates
synthetic accounts and never performs a checkout or touches an existing database.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request


CORE = os.environ.get("CORE_GATEWAY", "http://127.0.0.1:18092")
SELLER_GATEWAY = os.environ.get("SELLER_GATEWAY", "http://127.0.0.1:18094")
PHONE = "+989120001234"
PASSWORD = "FourRealm-QA-Password-123"
EMAIL = os.environ.get("ADMIN_E2E_EMAIL", "qa-admin@example.invalid")
ADMIN_PASSWORD = os.environ["ADMIN_E2E_PASSWORD"]
HOSTS = {
    "customer": os.environ["SHOP_DOMAIN"],
    "creator": os.environ["CREATOR_DOMAIN"],
    "admin": os.environ["ADMIN_DOMAIN"],
    "seller": os.environ["VENDOR_DOMAIN"],
}
CLIENT_IP = os.environ.get("API_SMOKE_CLIENT_IP", "198.51.100.77")


def call(
    realm: str,
    path: str,
    body: dict | None = None,
    token: str | None = None,
    method: str | None = None,
):
    base = SELLER_GATEWAY if realm == "seller" else CORE
    raw = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Host": HOSTS[realm], "Accept": "application/json", "X-Real-IP": CLIENT_IP}
    if raw is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        base + path,
        data=raw,
        headers=headers,
        method=method or ("GET" if raw is None else "POST"),
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = response.read().decode("utf-8")
            return response.status, json.loads(data) if data else {}
    except urllib.error.HTTPError as error:
        data = error.read().decode("utf-8")
        try:
            payload = json.loads(data) if data else {}
        except ValueError:
            payload = {"detail": data[:300]}
        return error.code, payload


def require_ok(realm: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    status, payload = call(realm, path, body, token)
    if status != 200:
        raise AssertionError(f"{realm} {path} returned HTTP {status}: {payload}")
    return payload


def signup_customer() -> dict:
    terms = require_ok("customer", "/api/auth/terms?persona=customer")
    issued = require_ok("customer", "/api/auth/register/verified/request", {"identifier": PHONE})
    code = issued.get("dev_code")
    assert code, "customer OTP was not exposed to the disposable test allowlist"
    proof = require_ok("customer", "/api/auth/register/verified/verify",
                       {"identifier": PHONE, "code": code})
    return require_ok("customer", "/api/auth/register/verified/complete", {
        "ticket": proof["ticket"], "password": PASSWORD, "accept_terms": True,
        "terms_version": terms["version"],
    })


def signup_creator() -> dict:
    terms = require_ok("creator", "/api/auth/terms?persona=creator")
    issued = require_ok("creator", "/api/auth/creator/register/request", {"identifier": PHONE})
    code = issued.get("dev_code")
    assert code, "creator OTP was not exposed to the disposable test allowlist"
    proof = require_ok("creator", "/api/auth/creator/register/verify",
                       {"identifier": PHONE, "code": code})
    return require_ok("creator", "/api/auth/creator/register/complete", {
        "ticket": proof["ticket"], "password": PASSWORD, "accept_terms": True,
        "terms_version": terms["version"],
    })


def signup_seller() -> dict:
    terms = require_ok("seller", "/api/auth/terms?persona=vendor")
    issued = require_ok("seller", "/api/auth/vendor/register", {
        "phone": PHONE, "password": PASSWORD, "full_name": "QA Seller",
        "accept_terms": True, "terms_version": terms["version"],
    })
    code = issued.get("dev_code")
    assert code, "seller OTP was not exposed to the disposable test allowlist"
    return require_ok("seller", "/api/auth/vendor/register/verify", {"phone": PHONE, "code": code})


def main() -> None:
    created = {
        "customer": signup_customer(),
        "creator": signup_creator(),
        "seller": signup_seller(),
    }
    assert created["customer"]["role"] == "customer"
    assert created["creator"]["role"] == "content_creator"
    assert created["seller"]["role"] == "vendor"

    logged = {
        "customer": require_ok("customer", "/api/auth/login", {"identifier": PHONE, "password": PASSWORD}),
        "creator": require_ok("creator", "/api/auth/login", {"identifier": PHONE, "password": PASSWORD}),
        "seller": require_ok("seller", "/api/auth/login", {"identifier": PHONE, "password": PASSWORD}),
    }
    logged["admin"] = require_ok("admin", "/api/auth/admin/login", {
        "email": EMAIL, "password": ADMIN_PASSWORD,
    })
    expected_roles = {"customer": "customer", "creator": "content_creator",
                      "seller": "vendor", "admin": "super_admin"}
    for realm, session in logged.items():
        assert session["role"] == expected_roles[realm], f"wrong role from {realm} Auth"
        require_ok(realm, "/api/auth/me", token=session["access_token"])

    # OTP login also resolves only within the selected realm when phones match.
    otp_logged = {}
    for realm in ("customer", "creator", "seller"):
        if realm == "seller":
            request_path = "/api/auth/vendor/otp/request"
            verify_path = "/api/auth/vendor/otp/verify"
            request_body = {"phone": PHONE}
            verify_body = {"phone": PHONE}
        else:
            request_path = "/api/auth/otp/request"
            verify_path = "/api/auth/otp/verify"
            request_body = {"identifier": PHONE}
            verify_body = {"identifier": PHONE}

        issued = require_ok(realm, request_path, request_body)
        code = issued.get("dev_code")
        assert code, f"{realm} OTP login code was not exposed to the disposable test allowlist"
        verify_body = {**verify_body, "code": code}
        otp_logged[realm] = require_ok(
            realm, verify_path, verify_body
        )
        assert otp_logged[realm]["user_id"] == logged[realm]["user_id"]
        assert otp_logged[realm]["role"] == logged[realm]["role"]

    # Equal numeric subjects and identical phone/password must remain realm-bound.
    for token_realm, session in logged.items():
        for target_realm in logged:
            if target_realm == token_realm:
                continue
            status, _ = call(target_realm, "/api/auth/me", token=session["access_token"])
            assert status in (401, 403), f"{token_realm} token crossed into {target_realm}: HTTP {status}"
            status, _ = call(target_realm, "/api/auth/refresh", {"refresh_token": session["refresh_token"]})
            assert status in (401, 403), f"{token_realm} refresh crossed into {target_realm}: HTTP {status}"

    # Equal numeric subjects stay distinct in shared business-service ownership checks.
    assert len({logged[realm]["user_id"] for realm in ("customer", "creator", "seller")}) == 1
    require_ok("customer", "/api/orders/cart", token=logged["customer"]["access_token"])
    for realm in ("creator", "seller", "admin"):
        status, _ = call("customer", "/api/orders/cart", token=logged[realm]["access_token"])
        assert status == 403, f"{realm} token reached customer cart: HTTP {status}"

    # The admin directory reads each account from its owning Auth process and cannot
    # change an account's role into another realm.
    admin_token = logged["admin"]["access_token"]
    for realm in ("customer", "creator", "seller"):
        query = urllib.parse.urlencode({"realm": realm, "q": PHONE})
        status, rows = call("admin", f"/api/auth/admin/users?{query}", token=admin_token)
        assert status == 200 and isinstance(rows, list), (
            f"admin directory {realm} lookup failed: HTTP {status}: {rows}"
        )
        assert any(int(row.get("id") or 0) == int(created[realm]["user_id"]) for row in rows), (
            f"admin directory did not find the {realm} account with the shared phone"
        )
    creator_id = created["creator"].get("user_id") or created["creator"].get("id")
    status, _ = call(
        "admin",
        f"/api/auth/admin/users/{creator_id}?realm=creator",
        {"role": "customer"},
        admin_token,
        method="PATCH",
    )
    assert status == 422, f"admin directory allowed a cross-realm role change: HTTP {status}"

    # Refresh rotates within one realm; logout-all revokes only the customer's sessions.
    refreshed = require_ok("customer", "/api/auth/refresh", {
        "refresh_token": logged["customer"]["refresh_token"],
    })
    require_ok("customer", "/api/auth/logout-all", {}, token=refreshed["access_token"])
    status, _ = call("customer", "/api/auth/refresh", {"refresh_token": refreshed["refresh_token"]})
    assert status == 401, "customer logout-all did not revoke the customer's refresh session"
    require_ok("creator", "/api/auth/refresh", {"refresh_token": logged["creator"]["refresh_token"]})
    require_ok("seller", "/api/auth/refresh", {"refresh_token": logged["seller"]["refresh_token"]})

    # A realm's signup endpoints cannot be reached through another realm's public host.
    status, _ = call("customer", "/api/auth/creator/register/request", {"identifier": PHONE})
    assert status == 404, f"creator registration leaked onto customer host: HTTP {status}"
    status, _ = call("seller", "/api/auth/register/verified/request", {"identifier": PHONE})
    assert status == 404, f"customer registration leaked onto seller host: HTTP {status}"

    print("four_realm_auth_smoke: four Auth realms; shared phone and numeric ids; OTP signup/login and password login; "
          "realm-bound access/refresh; admin directory ownership; customer-only cart; logout-all; "
          "and host route isolation passed")


if __name__ == "__main__":
    main()
