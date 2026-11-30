from typing import Any
import jwt
from jwt import InvalidTokenError as JWTError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.config import settings
from app.roles import is_super_admin, normalize_role

bearer = HTTPBearer(auto_error=False)


def decode_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="نشست شما نامعتبر است؛ لطفاً دوباره وارد شوید",
        ) from exc


def get_auth_payload(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict[str, Any]:
    if creds is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="برای ادامه وارد حساب خود شوید",
        )
    payload = decode_token(creds.credentials)
    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="نشست شما نامعتبر است؛ لطفاً دوباره وارد شوید",
        )
    return payload


def require_admin(
    payload: dict[str, Any] = Depends(get_auth_payload),
) -> dict[str, Any]:
    if not is_super_admin(payload.get("role")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="دسترسی فقط برای مدیر فروشگاه است",
        )
    return payload


def optional_auth(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict[str, Any] | None:
    if creds is None:
        return None
    try:
        payload = decode_token(creds.credentials)
        if payload.get("type") != "access":
            return None
        return payload
    except HTTPException:
        return None


def require_roles(*roles: str):
    """Dependency factory: allow any of ``roles`` (normalized; super_admin always allowed)."""
    wanted = {normalize_role(r) for r in roles}

    def _dep(payload: dict[str, Any] = Depends(get_auth_payload)) -> dict[str, Any]:
        role = payload.get("role")
        if is_super_admin(role) or normalize_role(role) in wanted:
            return payload
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="دسترسی به این بخش برای نقش شما مجاز نیست",
        )

    return _dep
