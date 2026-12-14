"""Realm boundaries for the four independently deployed identity stores."""
from __future__ import annotations

from app.config import settings

REALMS = {"customer", "creator", "seller", "admin"}
REALM_ROLE = {
    "customer": "customer",
    "creator": "content_creator",
    "seller": "vendor",
    "admin": "super_admin",
}
ROLE_REALM = {role: realm for realm, role in REALM_ROLE.items()}
ROLE_REALM["admin"] = "admin"
TOKEN_AUDIENCE = "dokhaniat-api"


def issuer_for(realm: str | None = None) -> str:
    return f"https://auth.dokhaniat.invalid/{realm or settings.auth_realm}"


def role_matches_realm(role: str | None, realm: str | None = None) -> bool:
    realm = realm or settings.auth_realm
    if realm == "legacy":
        return True
    return realm in REALM_ROLE and role == REALM_ROLE[realm]


def realm_for_role(role: str | None) -> str:
    return ROLE_REALM.get((role or "").strip().lower(), settings.auth_realm if settings.auth_realm != "legacy" else "customer")


def route_allowed(realm: str, path: str) -> bool:
    """Fail closed when a public route is sent to the wrong realm's Auth instance."""
    if realm == "legacy":
        return True
    if path in {"/health", "/ready", "/terms", "/internal/verify"}:
        return True
    if path.startswith("/internal/users/") and path.endswith("/contact"):
        return True
    if path.startswith("/internal/admin/users"):
        return True
    common_session_routes = {
        "/refresh", "/logout", "/logout-all", "/me", "/password/forgot", "/password/reset",
        "/account/password", "/account/identifiers/request", "/account/identifiers/verify",
        "/account/profile",
    }
    if path in common_session_routes:
        return True
    if path in {"/otp/request", "/otp/verify", "/signup-config"}:
        return realm in {"customer", "creator", "seller"}
    if realm == "customer":
        return path in {"/register", "/register/resend", "/register/verify",
                        "/register/verified/request", "/register/verified/verify",
                        "/register/verified/complete", "/login"}
    if realm == "creator":
        return path.startswith("/creator/register/") or path == "/login"
    if realm == "seller":
        return path.startswith("/vendor/") or path == "/login"
    if realm == "admin":
        return (
            path in {"/login", "/admin/login"}
            or path.startswith("/admin/users")
            or path.startswith("/users/")
        )
    return False
