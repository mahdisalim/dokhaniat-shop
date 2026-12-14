"""Typed cross-realm directory calls, owned by the admin Auth process."""
from __future__ import annotations

import hmac
import httpx
from fastapi import APIRouter, HTTPException, Query, Depends, Header
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.identity import to_user_out
from app.models import User
from app.realm import REALM_ROLE
from app.roles import is_super_admin, normalize_role
from app.security import revoke_all_sessions
from app.internal_auth import internal_headers

def directory_headers() -> dict[str, str]:
    token = settings.admin_directory_token.strip()
    return {**internal_headers(), "X-Admin-Directory-Token": token} if token else internal_headers()


def require_directory_token(presented: str | None = Header(default=None, alias="X-Admin-Directory-Token")) -> None:
    expected = settings.admin_directory_token.strip()
    if not expected or not presented or not hmac.compare_digest(expected.encode(), presented.strip().encode()):
        raise HTTPException(403, "Forbidden")


router = APIRouter(dependencies=[Depends(require_directory_token)])

SERVICE_URLS = {
    "customer": "customer_auth_service_url",
    "creator": "creator_auth_service_url",
    "seller": "seller_auth_service_url",
    "admin": "admin_auth_service_url",
}


class RealmUserPatch(BaseModel):
    role: str | None = None
    is_active: bool | None = None


def service_url(realm: str) -> str:
    field = SERVICE_URLS.get(realm)
    if not field:
        raise HTTPException(422, "Unknown identity realm")
    return str(getattr(settings, field)).rstrip("/")


def call_realm(realm: str, method: str, path: str, *, params=None, payload=None):
    """Call a realm-owned internal directory route; never reads another DB directly."""
    try:
        query_params = {key: value for key, value in (params or {}).items() if value is not None}
        response = httpx.request(
            method, service_url(realm) + path, params=query_params, json=payload,
            headers=directory_headers(), timeout=8.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(503, f"Identity realm {realm} is unavailable") from exc
    try:
        body = response.json()
    except ValueError:
        body = {"detail": "Identity realm returned an invalid response"}
    if response.is_error:
        raise HTTPException(response.status_code, body.get("detail", body))
    return body


def _realm_query(db: Session, q: str | None, role: str | None):
    expected_role = REALM_ROLE.get(settings.auth_realm)
    if not expected_role:
        raise HTTPException(404, "Realm directory is unavailable")
    query = db.query(User).filter(User.role == expected_role)
    if role and normalize_role(role) != expected_role:
        return query.filter(User.id < 0)
    if q and q.strip():
        term = f"%{q.strip()}%"
        clauses = [User.full_name.ilike(term), User.email.ilike(term), User.phone.ilike(term)]
        if q.strip().isdigit():
            clauses.append(User.id == int(q.strip()))
        query = query.filter(or_(*clauses))
    return query


@router.get("/internal/admin/users")
def realm_admin_users(q: str | None = None, role: str | None = None,
                     limit: int = Query(100, ge=1, le=50000), before_id: int | None = None,
                     db: Session = Depends(get_db)):
    """The caller is protected by the shared internal-token middleware."""
    query = _realm_query(db, q, role)
    total = query.count()
    if before_id:
        query = query.filter(User.id < int(before_id))
    rows = query.order_by(User.id.desc()).limit(limit + 1).all()
    next_id = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_id = str(rows[-1].id)
    return {"realm": settings.auth_realm, "items": [to_user_out(user).model_dump() for user in rows],
            "total": total, "next": next_id}


@router.get("/internal/admin/users/lookup")
def realm_admin_lookup(ids: str = "", db: Session = Depends(get_db)):
    want = list(dict.fromkeys(int(part.strip()) for part in ids.split(",")
                              if part.strip().isdigit()))[:200]
    if not want:
        return {"realm": settings.auth_realm, "items": {}}
    expected_role = REALM_ROLE.get(settings.auth_realm)
    rows = db.query(User).filter(User.id.in_(want), User.role == expected_role).all()
    return {"realm": settings.auth_realm, "items": {
        str(user.id): {"id": user.id, "realm": settings.auth_realm,
                       "full_name": user.full_name or "", "email": user.email or "",
                       "phone": user.phone or "", "role": user.role}
        for user in rows
    }}


@router.get("/internal/admin/users/{user_id}")
def realm_admin_user(user_id: int, db: Session = Depends(get_db)):
    expected_role = REALM_ROLE.get(settings.auth_realm)
    user = db.query(User).filter(User.id == user_id, User.role == expected_role).first()
    if not user:
        raise HTTPException(404, "Not found")
    return to_user_out(user).model_dump()


def _active_admin_count(db: Session) -> int:
    return db.query(User).filter(User.role == REALM_ROLE["admin"], User.is_active.is_(True)).count()


@router.patch("/internal/admin/users/{user_id}")
def realm_admin_patch_user(user_id: int, body: RealmUserPatch, db: Session = Depends(get_db)):
    expected_role = REALM_ROLE.get(settings.auth_realm)
    if not expected_role:
        raise HTTPException(404, "Realm directory is unavailable")
    user = db.query(User).filter(User.id == user_id, User.role == expected_role).first()
    if not user:
        raise HTTPException(404, "Not found")
    if body.role is not None and normalize_role(body.role) != expected_role:
        raise HTTPException(422, "Role changes cannot move an account between identity realms")
    new_active = user.is_active if body.is_active is None else body.is_active
    if is_super_admin(user.role) and user.is_active and new_active is False and _active_admin_count(db) <= 1:
        raise HTTPException(409, "Cannot deactivate the last active admin")
    changed = new_active != user.is_active
    if body.role is not None:
        user.role = expected_role
    if body.is_active is not None:
        user.is_active = new_active
    if changed:
        revoke_all_sessions(user)
    db.commit()
    db.refresh(user)
    return to_user_out(user).model_dump()
