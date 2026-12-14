"""Typed principal validation for the shared customer / creator club service."""
from __future__ import annotations

import jwt

from app.config import settings
from app.realm_jwt import decode_realm_token, principal_realm_matches


def decode_access_token(token: str) -> dict:
    payload = decode_realm_token(token, settings.jwt_secret, [settings.jwt_algorithm])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("access token required")
    return payload


def require_principal_realm(payload: dict, realm: str) -> dict:
    role = payload.get("role")
    token_realm = payload.get("realm")
    if (token_realm and token_realm != realm) or not principal_realm_matches(payload, role):
        raise jwt.InvalidTokenError("principal belongs to a different identity realm")
    return payload


def require_customer(payload: dict) -> dict:
    if payload.get("role") != "customer":
        raise jwt.InvalidTokenError("customer principal required")
    return require_principal_realm(payload, "customer")


def require_creator(payload: dict) -> dict:
    if payload.get("role") != "content_creator":
        raise jwt.InvalidTokenError("creator principal required")
    return require_principal_realm(payload, "creator")


def require_admin(payload: dict) -> dict:
    if payload.get("role") not in {"super_admin", "admin"}:
        raise jwt.InvalidTokenError("admin principal required")
    return require_principal_realm(payload, "admin")
