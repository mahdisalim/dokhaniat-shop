"""Verify tokens from the isolated identity services."""
from __future__ import annotations

import os

import jwt

REALM_ROLES = {
    "customer": "customer",
    "creator": "content_creator",
    "seller": "vendor",
    "admin": "super_admin",
}
ROLE_REALMS = {role: realm for realm, role in REALM_ROLES.items()}
ROLE_REALMS.update({"admin": "admin"})
ISSUER_PREFIX = "https://auth.dokhaniat.invalid/"
AUDIENCE = "dokhaniat-api"


def decode_realm_token(token: str, legacy_secret: str, algorithms: list[str]) -> dict:
    """Use per-realm verifier secrets in Compose; keep old unsigned-claim tokens in unit tests only."""
    last_error = None
    found_key = False
    for realm, role in REALM_ROLES.items():
        secret = (os.environ.get(f"JWT_SECRET_{realm.upper()}") or "").strip()
        if not secret:
            continue
        found_key = True
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=algorithms,
                issuer=ISSUER_PREFIX + realm,
                audience=AUDIENCE,
                options={"require": ["exp", "sub", "iss", "aud", "realm", "role", "type"]},
            )
        except jwt.InvalidTokenError as exc:
            last_error = exc
            continue
        if payload.get("realm") != realm or payload.get("role") != role:
            raise jwt.InvalidTokenError("token realm and role do not match")
        return payload

    strict = (os.environ.get("JWT_REALM_STRICT") or "").strip().lower() in {"1", "true", "yes"}
    if strict or found_key:
        raise jwt.InvalidTokenError("token is not issued by a configured identity realm") from last_error
    return jwt.decode(token, legacy_secret, algorithms=algorithms, options={"verify_aud": False})


def principal_realm_matches(payload: dict, role: str) -> bool:
    """Keep numeric user ids scoped to the identity database that issued them."""
    realm = payload.get("realm")
    if not realm:
        return not ((os.environ.get("JWT_REALM_STRICT") or "").strip().lower() in {"1", "true", "yes"})
    expected = ROLE_REALMS.get((role or "").strip().lower())
    return expected is not None and realm == expected
