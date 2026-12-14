import os as _os
from datetime import datetime
from app.cors import cors_kwargs
from app.internal_auth import install as install_internal_guard
from app.api_docs import docs_kwargs
from fastapi import FastAPI, Depends, HTTPException, Response, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.identity import router as identity_router, to_user_out, tokens_for
from app.creator_signup import router as creator_signup_router
from app.vendor_signup import router as vendor_signup_router
from app.terms import router as terms_router
from app.admin_directory import router as admin_directory_router, call_realm
from app.models import User
from app.otp import router as otp_router, otp_pepper
from app.schemas import RefreshIn, TokenOut, UserOut
from app.security import (
    MSG_BAD_TOKEN, MSG_REVOKED, MSG_USER_INACTIVE, decode_token, get_current_user, require_admin, token_current,
    revoke_all_sessions,
)
from app.errors import install_error_handlers
from app.roles import ALL_ROLES, SUPER_ADMIN_ROLES, is_super_admin, normalize_role
from app.realm import REALM_ROLE, route_allowed, role_matches_realm
from app.config import settings
from app import ratelimit
import time

# Fail fast: refuse to start without a strong OTP pepper (#5).
otp_pepper()

app = FastAPI(title=f"{_os.environ.get('BRAND_NAME', 'Marketplace')} Auth Service", version="0.2.0", **docs_kwargs())
install_internal_guard(app)
install_error_handlers(app)
app.include_router(otp_router)
app.include_router(identity_router)
app.include_router(vendor_signup_router)
app.include_router(creator_signup_router)
app.include_router(terms_router)
app.include_router(admin_directory_router)
app.add_middleware(CORSMiddleware, **cors_kwargs())


@app.middleware("http")
async def enforce_auth_realm(request: Request, call_next):
    if not route_allowed(settings.auth_realm, request.url.path):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    return await call_next(request)

@app.get("/health")
def health():
    return {"status": "ok", "service": "auth"}

def _deny_key(jti: str) -> str:
    return f"revoked:refresh:{jti}"


def _refresh_revoked(payload: dict) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    res = ratelimit._safe(ratelimit.store().get, _deny_key(str(jti)))
    return bool(res and res[0] > 0)


@app.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    payload = decode_token(body.refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail=MSG_BAD_TOKEN)
    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail=MSG_USER_INACTIVE)
    if not token_current(payload, user) or _refresh_revoked(payload):
        raise HTTPException(status_code=401, detail=MSG_REVOKED)
    # Rotation: a refresh token works once. Reusing it (stolen copy or replay) is rejected.
    if not _revoke_refresh(payload):
        raise HTTPException(status_code=401, detail=MSG_REVOKED)
    return tokens_for(user)


def _revoke_refresh(payload: dict) -> bool:
    """Deny-list this refresh token's jti. False if it was already used (atomic incr: first caller wins)."""
    jti = payload.get("jti")
    if not jti:
        return True
    ttl = max(60, int(payload.get("exp", 0)) - int(time.time()))
    res = ratelimit._safe(ratelimit.store().incr, _deny_key(str(jti)), ttl)
    return not (res and res[0] > 1)


@app.post("/logout")
def logout(body: RefreshIn):
    """Revoke this device's refresh token (#10). Always answers ok."""
    try:
        payload = decode_token(body.refresh_token)
    except HTTPException:
        return {"ok": True}
    jti = payload.get("jti")
    if payload.get("type") == "refresh" and jti:
        ttl = max(60, int(payload.get("exp", 0)) - int(time.time()))
        ratelimit._safe(ratelimit.store().incr, _deny_key(str(jti)), ttl)
    return {"ok": True}


@app.post("/logout-all")
def logout_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Sign out every device of the current user (#10)."""
    revoke_all_sessions(user)
    db.commit()
    return {"ok": True, "message": "از همه دستگاه‌ها خارج شدید"}

@app.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return to_user_out(user)

@app.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: int, realm: str = "customer", _: User = Depends(require_admin), db: Session = Depends(get_db)):
    if settings.auth_realm == "admin" and realm != "admin":
        return call_realm(realm, "GET", f"/internal/admin/users/{user_id}")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="کاربر پیدا نشد")
    return to_user_out(user)

@app.get("/internal/users/{user_id}/contact")
def internal_user_contact(user_id: int, db: Session = Depends(get_db)):
    """For the notifications service: where to reach a user. No secrets, no tokens."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Not found")
    return {
        "user_id": user.id,
        "realm": settings.auth_realm,
        "created_at": user.created_at,
        "full_name": user.full_name or "",
        "email": user.email or "",
        "email_verified": user.email_verified_at is not None,
        "phone": user.phone or "",
        "phone_verified": user.phone_verified_at is not None,
        "is_active": bool(user.is_active),
    }


class RoleIn(BaseModel):
    role: str


@app.post("/internal/users/{user_id}/role")
def internal_set_role(user_id: int, body: RoleIn, db: Session = Depends(get_db)):
    """Vendor ecosystem (Phase 1): grant / remove the seller role. Only customer <-> vendor; staff
    roles can never be set or removed here. Sessions are kept (the next /refresh carries the role)."""
    if settings.auth_realm != "legacy":
        raise HTTPException(status_code=404, detail="Not found")
    role = (body.role or "").strip().lower()
    if role not in ("customer", "vendor"):
        raise HTTPException(status_code=422, detail="نقش نامعتبر است")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Not found")
    if normalize_role(user.role) not in ("customer", "vendor"):
        raise HTTPException(status_code=409, detail="نقش این کاربر از این مسیر قابل تغییر نیست")
    user.role = role
    db.commit()
    return {"user_id": user.id, "role": user.role}


@app.get("/internal/verify")
def internal_verify(user: User = Depends(get_current_user)):
    """Used by other services to validate a bearer token."""
    return {"user_id": user.id, "realm": settings.auth_realm, "role": user.role,
            "email": user.email, "full_name": user.full_name}


def _users_query(db: Session, q: str | None, role: str | None):
    query = db.query(User)
    if role:
        if is_super_admin(role):
            query = query.filter(User.role.in_(tuple(SUPER_ADMIN_ROLES)))
        else:
            query = query.filter(User.role == role)
    if q and q.strip():
        term = f"%{q.strip()}%"
        clauses = [User.full_name.ilike(term), User.email.ilike(term), User.phone.ilike(term)]
        if q.strip().isdigit():
            clauses.append(User.id == int(q.strip()))
        query = query.filter(or_(*clauses))
    return query


@app.get("/admin/users")
def admin_list_users(
    response: Response,
    q: str | None = None,
    role: str | None = None,
    realm: str = "customer",
    limit: int = 25,
    before_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Newest first. #36 cursor paging: X-Total-Count / X-Next-Cursor (pass back as before_id)."""
    limit = max(1, min(limit, 100))
    if settings.auth_realm == "admin" and realm != "admin":
        data = call_realm(realm, "GET", "/internal/admin/users", params={
            "q": q, "role": role, "limit": limit, "before_id": before_id,
        })
        response.headers["X-Total-Count"] = str(data["total"])
        if data.get("next"):
            response.headers["X-Next-Cursor"] = str(data["next"])
        return data["items"]
    query = _users_query(db, q, role)
    total = query.count()
    if before_id:
        query = query.filter(User.id < int(before_id))
    rows = query.order_by(User.id.desc()).limit(limit + 1).all()
    response.headers["X-Total-Count"] = str(total)
    if len(rows) > limit:
        rows = rows[:limit]
        response.headers["X-Next-Cursor"] = str(rows[-1].id)
    return [to_user_out(u) for u in rows]


@app.get("/admin/users/lookup")
def admin_lookup_users(ids: str = "", realm: str = "customer", db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """#36: names/emails for a list of user ids (audit log, order lists). ids=1,2,3 (max 200)."""
    want = []
    for part in (ids or "").split(","):
        part = part.strip()
        if part.isdigit():
            want.append(int(part))
    want = list(dict.fromkeys(want))[:200]
    if not want:
        return {}
    if settings.auth_realm == "admin" and realm != "admin":
        return call_realm(realm, "GET", "/internal/admin/users/lookup", params={"ids": ",".join(map(str, want))})["items"]
    rows = db.query(User).filter(User.id.in_(want)).all()
    return {str(u.id): {"full_name": u.full_name or "", "email": u.email or "", "phone": u.phone or "", "role": u.role} for u in rows}


@app.get("/admin/users/export.csv")
def admin_export_users(q: str | None = None, role: str | None = None, realm: str = "customer", db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """#37: customers CSV (UTF-8 BOM for Excel). No password hashes or tokens, ever."""
    import csv
    import io
    from datetime import timedelta, timezone as _tz
    from fastapi.responses import StreamingResponse
    teh = _tz(timedelta(hours=3, minutes=30))
    def fmt(dt):
        if not dt:
            return ""
        if isinstance(dt, str):
            try:
                dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
            except ValueError:
                return ""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_tz.utc)
        return dt.astimezone(teh).strftime("%Y-%m-%d %H:%M")
    def safe(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@") else v
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["شناسه", "نام", "ایمیل", "موبایل", "نقش", "فعال", "ایمیل تأییدشده", "موبایل تأییدشده", "تاریخ عضویت"])
    if settings.auth_realm == "admin" and realm != "admin":
        rows = call_realm(realm, "GET", "/internal/admin/users", params={"q": q, "role": role, "limit": 50000})["items"]
    else:
        rows = [to_user_out(u).model_dump() | {
            "email_verified": getattr(u, "email_verified_at", None) is not None,
            "phone_verified": getattr(u, "phone_verified_at", None) is not None,
            "created_at": getattr(u, "created_at", None),
        } for u in _users_query(db, q, role).order_by(User.id.desc()).limit(50000).all()]
    for u in rows:
        w.writerow([u["id"], safe(u.get("full_name")), safe(u.get("email")), safe(u.get("phone")), u.get("role", ""),
                    "بله" if u.get("is_active") else "خیر", "بله" if u.get("email_verified") else "خیر",
                    "بله" if u.get("phone_verified") else "خیر", fmt(u.get("created_at"))])
    return StreamingResponse(iter([buf.getvalue().encode("utf-8")]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="customers.csv"', "Cache-Control": "no-store"})


class AdminUserPatch(BaseModel):
    role: str | None = None
    is_active: bool | None = None


def _active_admin_count(db: Session) -> int:
    return db.query(User).filter(User.role.in_(tuple(SUPER_ADMIN_ROLES)), User.is_active.is_(True)).count()


@app.patch("/admin/users/{user_id}", response_model=UserOut)
def admin_patch_user(user_id: int, body: AdminUserPatch, realm: str = "customer", db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if settings.auth_realm == "admin" and realm != "admin":
        return call_realm(realm, "PATCH", f"/internal/admin/users/{user_id}", payload=body.model_dump(exclude_unset=True))
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Not found")
    permitted_roles = (REALM_ROLE[settings.auth_realm],) if settings.auth_realm in REALM_ROLE else (*ALL_ROLES, "admin")
    if body.role is not None and body.role.strip().lower() not in (*permitted_roles, "admin"):
        raise HTTPException(status_code=422, detail="نقش نامعتبر است")
    new_role = normalize_role(body.role) if body.role is not None else user.role
    if settings.auth_realm == "admin" and new_role != REALM_ROLE["admin"]:
        raise HTTPException(status_code=422, detail="Admin realm only permits admin accounts")
    new_active = user.is_active if body.is_active is None else body.is_active
    would_lose_admin = is_super_admin(user.role) and user.is_active and (not is_super_admin(new_role) or new_active is False)
    if would_lose_admin and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=409, detail="نمی‌توان آخرین مدیر را از نقش مدیریت خارج یا غیرفعال کرد")
    changed = (new_role != user.role) or (new_active != user.is_active)
    if body.role is not None:
        user.role = new_role
    if body.is_active is not None:
        user.is_active = new_active
    if changed:
        revoke_all_sessions(user)  # #10: role/active change ends old sessions
    db.commit()
    db.refresh(user)
    return to_user_out(user)

