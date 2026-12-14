from typing import Any
import jwt
from jwt import InvalidTokenError as JWTError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.config import settings
from app.roles import is_super_admin, normalize_role
from app.realm_jwt import decode_realm_token, principal_realm_matches

bearer = HTTPBearer(auto_error=False)

def decode_token(token: str) -> dict[str, Any]:
    try:
        return decode_realm_token(token, settings.jwt_secret, [settings.jwt_algorithm])
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="نشست شما نامعتبر است؛ لطفاً دوباره وارد شوید") from exc

def get_any_auth_payload(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict[str, Any]:
    if creds is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="برای ادامه وارد حساب خود شوید")
    payload = decode_token(creds.credentials)
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="نشست شما نامعتبر است؛ لطفاً دوباره وارد شوید")
    return payload

def get_auth_payload(payload: dict[str, Any] = Depends(get_any_auth_payload)) -> dict[str, Any]:
    if normalize_role(payload.get("role")) != "customer" or not principal_realm_matches(payload, "customer"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer account required")
    return payload

def require_admin(payload: dict[str, Any] = Depends(get_any_auth_payload)) -> dict[str, Any]:
    if not is_super_admin(payload.get("role")) or not principal_realm_matches(payload, payload.get("role")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="دسترسی فقط برای مدیر فروشگاه است")
    return payload

def optional_any_auth(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict[str, Any] | None:
    if creds is None:
        return None
    try:
        payload = decode_token(creds.credentials)
        if payload.get("type") != "access":
            return None
        return payload
    except HTTPException:
        return None


def optional_auth(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict[str, Any] | None:
    payload = optional_any_auth(creds)
    if payload is None or normalize_role(payload.get("role")) != "customer" or not principal_realm_matches(payload, "customer"):
        return None
    return payload


def require_roles(*roles: str):
    """Dependency factory: allow any of ``roles`` (normalized; super_admin always allowed)."""
    wanted = {normalize_role(r) for r in roles}

    def _dep(payload: dict[str, Any] = Depends(get_any_auth_payload)) -> dict[str, Any]:
        role = payload.get("role")
        if principal_realm_matches(payload, role) and normalize_role(role) in wanted:
            return payload
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="دسترسی به این بخش برای نقش شما مجاز نیست")

    return _dep
