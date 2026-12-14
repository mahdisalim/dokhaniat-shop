from datetime import datetime, timedelta, timezone
from typing import Any
import secrets
import jwt
from jwt import InvalidTokenError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.models import User
from app.roles import is_super_admin
from app.realm import TOKEN_AUDIENCE, issuer_for, role_matches_realm

MSG_BAD_TOKEN = "نشست شما نامعتبر است؛ لطفاً دوباره وارد شوید"
MSG_NO_AUTH = "برای ادامه وارد حساب خود شوید"
MSG_USER_INACTIVE = "حساب غیرفعال است"
MSG_REVOKED = "نشست شما پایان یافته است؛ لطفاً دوباره وارد شوید"
MSG_ADMIN_ONLY = "دسترسی فقط برای مدیر فروشگاه است"
MSG_NOT_ADMIN = "این حساب دسترسی مدیریت ندارد"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer = HTTPBearer(auto_error=False)

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)

def create_token(
    subject: str,
    role: str,
    token_type: str = "access",
    *,
    token_version: int = 0,
    email: str | None = None,
    name: str | None = None,
) -> str:
    if settings.auth_realm != "legacy" and not role_matches_realm(role):
        raise ValueError("token role does not belong to configured auth realm")
    now = datetime.now(timezone.utc)
    if token_type == "access":
        ttl = timedelta(minutes=settings.jwt_access_ttl_minutes)
    else:
        ttl = timedelta(days=settings.jwt_refresh_ttl_days)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": token_type,
        "tv": int(token_version or 0),
        "iat": int(now.timestamp()),
        "exp": now + ttl,
    }
    if settings.auth_realm != "legacy":
        payload["realm"] = settings.auth_realm
        payload["iss"] = issuer_for()
        payload["aud"] = TOKEN_AUDIENCE
    if token_type == "refresh":
        payload["jti"] = secrets.token_hex(16)
    if email:
        payload["email"] = email
    if name:
        payload["name"] = name[:80]
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def tokens_pair(user: "User") -> tuple[str, str]:
    """Access + refresh for a user, carrying the current token_version (#10)."""
    kw = {
        "token_version": int(getattr(user, "token_version", 0) or 0),
        "email": user.email,
        "name": user.full_name or None,
    }
    return (
        create_token(str(user.id), user.role, "access", **kw),
        create_token(str(user.id), user.role, "refresh", **kw),
    )


def decode_token(token: str) -> dict[str, Any]:
    try:
        if settings.auth_realm == "legacy":
            return jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
                options={"require": ["exp", "sub"]},
            )
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            issuer=issuer_for(),
            audience=TOKEN_AUDIENCE,
            options={"require": ["exp", "sub", "iss", "aud", "realm"]},
        )
        if payload.get("realm") != settings.auth_realm or not role_matches_realm(payload.get("role")):
            raise InvalidTokenError("token role or realm mismatch")
        return payload
    except InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_BAD_TOKEN) from exc


def token_current(payload: dict[str, Any], user: "User") -> bool:
    """False when the token was issued before the user's last revoke (#10)."""
    return int(payload.get("tv", 0) or 0) == int(getattr(user, "token_version", 0) or 0)


def revoke_all_sessions(user: "User") -> None:
    user.token_version = int(getattr(user, "token_version", 0) or 0) + 1

def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_NO_AUTH)
    payload = decode_token(creds.credentials)
    if payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_BAD_TOKEN)
    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_USER_INACTIVE)
    if not role_matches_realm(user.role):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_BAD_TOKEN)
    if not token_current(payload, user):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=MSG_REVOKED)
    return user

def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_super_admin(user.role):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MSG_ADMIN_ONLY)
    return user
