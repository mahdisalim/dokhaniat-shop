"""Wholesale profiles and access. Catalog supplies seller policy; orders owns the decisions."""
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import uuid4
import json

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.b2b_models import BusinessAudit, BusinessDocument, BusinessProfile, WholesaleAccess, WholesaleAccessHistory
from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app.models import EventOutbox
from app.roles import normalize_role
from app.security import get_auth_payload, require_admin
from app.vendor_orders import kick_delivery

router = APIRouter()
AccessStatus = Literal["requested", "approved", "rejected", "suspended", "withdrawn"]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
TRANSITIONS = {
    "approve": ("requested", "approved"),
    "reject": ("requested", "rejected"),
    "suspend": ("approved", "suspended"),
    "reactivate": ("suspended", "approved"),
}


def now() -> datetime:
    return datetime.now(timezone.utc)


def fail(status: int, code: str, message: str, **fields):
    raise HTTPException(status, {"code": code, "message_fa": message, **fields})


def missing():
    fail(404, "not_found", "درخواست پیدا نشد")


def enabled() -> None:
    if not settings.feature_wholesale:
        fail(404, "wholesale_off", "فروش عمده فعال نیست")


def buyer(payload: dict = Depends(get_auth_payload)) -> int:
    if normalize_role(payload.get("role")) != "customer":
        fail(403, "buyer_only", "این بخش برای حساب خریدار است")
    return int(payload["sub"])


def config_list(encoded: str) -> list[dict]:
    try:
        rows = json.loads(encoded)
        if isinstance(rows, list) and all(isinstance(row, dict) and isinstance(row.get("code"), str) for row in rows):
            return rows
    except ValueError:
        pass
    fail(503, "wholesale_config", "تنظیمات فروش عمده در دسترس نیست")


def document_types() -> list[dict]:
    return config_list(settings.b2b_doc_types_json)


def upstream(url: str, path: str) -> dict:
    try:
        response = httpx.get(url.rstrip("/") + path, headers=internal_headers(), timeout=4)
        if response.status_code == 404:
            missing()
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        fail(503, "wholesale_service_unavailable", "در حال حاضر دسترسی به اطلاعات فروش عمده ممکن نیست")


def seller_policy(vendor_id: int) -> dict:
    return upstream(settings.catalog_service_url, f"/internal/vendors/{vendor_id}/wholesale")


def required_kinds(policy: dict) -> set[str]:
    catalog = {row["code"]: row for row in document_types()}
    requested = set(policy.get("wholesale_required_docs") or [])
    if requested.difference(catalog):
        fail(503, "wholesale_config", "تنظیمات مدارک این فروشنده در دسترس نیست")
    return requested | {key for key, row in catalog.items() if row.get("platform_required") is True}


def cipher() -> Fernet:
    try:
        return Fernet(settings.b2b_data_key.encode())
    except (ValueError, TypeError):
        fail(503, "wholesale_config", "ثبت اطلاعات هویتی در حال حاضر ممکن نیست")


def buyer_profile(db: Session, user_id: int, *, lock: bool = False) -> BusinessProfile | None:
    statement = select(BusinessProfile).where(BusinessProfile.user_realm == "customer", BusinessProfile.user_id == user_id)
    return db.scalar(statement.with_for_update() if lock else statement)


def profile_for_id(db: Session, profile_id: int, *, lock: bool = False) -> BusinessProfile:
    profile = db.get(BusinessProfile, profile_id, with_for_update=lock)
    if not profile:
        missing()
    return profile


def live_documents(db: Session, profile_id: int) -> list[BusinessDocument]:
    return list(db.scalars(select(BusinessDocument).where(
        BusinessDocument.profile_id == profile_id, BusinessDocument.deleted_at.is_(None),
    ).order_by(BusinessDocument.id)))


def document_view(doc: BusinessDocument) -> dict:
    return {"id": doc.id, "kind": doc.kind, "mime": doc.mime, "size": doc.size, "uploaded_at": doc.uploaded_at}


def access_view(access: WholesaleAccess) -> dict:
    return {key: getattr(access, key) for key in (
        "id", "vendor_id", "status", "buyer_note", "reason",
        "requested_at", "decided_at", "suspended_at", "updated_at",
    )}


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    business_name: Short
    business_type: str = Field(min_length=1, max_length=64)
    city: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=500)
    entity_type: Literal["person", "company"] = "person"
    company_name: str | None = Field(default=None, max_length=160)
    national_id: str | None = Field(default=None, max_length=11)
    registration_no: str | None = Field(default=None, max_length=64)
    economic_code: str | None = Field(default=None, max_length=64)
    license_type: str | None = Field(default=None, max_length=64)
    license_no: str | None = Field(default=None, max_length=64)
    license_issuer: str | None = Field(default=None, max_length=160)
    license_expires_at: date | None = None
    province: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    landline: str | None = Field(default=None, max_length=32)
    consent: Literal[True]

    @field_validator("national_id")
    @classmethod
    def validate_national_id(cls, value: str | None) -> str | None:
        if not value:
            return None
        value = value.translate(DIGITS)
        if not value.isascii() or not value.isdecimal() or len(set(value)) == 1:
            raise ValueError("کد ملی یا شناسهٔ ملی معتبر نیست")
        digits = list(map(int, value))
        if len(digits) == 10:
            residue = sum(digit * (10 - index) for index, digit in enumerate(digits[:9])) % 11
            check = residue if residue < 2 else 11 - residue
        elif len(digits) == 11:
            weights = (29, 27, 23, 19, 17) * 2
            check = sum((digit + digits[9] + 2) * weight for digit, weight in zip(digits[:10], weights)) % 11 % 10
        else:
            raise ValueError("کد ملی یا شناسهٔ ملی معتبر نیست")
        if digits[-1] != check:
            raise ValueError("کد ملی یا شناسهٔ ملی معتبر نیست")
        return value


PROFILE_FIELDS = set(ProfileInput.model_fields) - {"national_id", "consent"}


def profile_view(profile: BusinessProfile, db: Session) -> dict:
    return {
        **{key: getattr(profile, key) for key in PROFILE_FIELDS},
        "id": profile.id, "national_id_last4": profile.national_id_last4,
        "blocked_by_admin": profile.blocked_by_admin, "blocked_reason": profile.blocked_reason,
        "profile_version": profile.profile_version, "consent_at": profile.consent_at,
        "documents": [document_view(doc) for doc in live_documents(db, profile.id)],
    }


def audit(db: Session, profile: BusinessProfile, actor_id: int, role: str, action: str, **redacted) -> None:
    db.add(BusinessAudit(
        profile_id=profile.id, actor_id=actor_id, actor_role=role, action=action,
        diff_json_redacted=json.dumps(redacted, ensure_ascii=False), at=now(),
    ))


def vendor_view(db: Session, profile: BusinessProfile, access: WholesaleAccess, policy: dict | None = None) -> dict:
    data = {
        **access_view(access), "business_name": profile.business_name, "business_type": profile.business_type,
        "city": profile.city, "profile_updated": (
            access.profile_version_at_decision is not None and profile.profile_version > access.profile_version_at_decision
        ),
        "license_expired": bool(profile.license_expires_at and profile.license_expires_at < now().date()),
        "doc_kinds": sorted({doc.kind for doc in live_documents(db, profile.id)}),
    }
    if policy is not None:
        kinds = required_kinds(policy) if access.status != "withdrawn" else set()
        data["doc_kinds"] = [kind for kind in data["doc_kinds"] if kind in kinds]
        data["documents"] = [document_view(doc) for doc in live_documents(db, profile.id) if doc.kind in kinds]
    return data


def emit(db: Session, profile: BusinessProfile, access: WholesaleAccess, *, new_request: bool = False) -> None:
    snapshot = vendor_view(db, profile, access)
    # The seller inbox does not need the names of documents unrelated to this request.
    snapshot.pop("doc_kinds")
    if new_request:
        snapshot["new_request"] = True
    db.add(EventOutbox(event_id=str(uuid4()), event_type="wholesale_access.upsert", aggregate_id=access.id,
                      payload_json=json.dumps(snapshot, default=lambda value: value.isoformat())))


def reject_block(profile: BusinessProfile, policy: dict | None = None) -> None:
    if profile.blocked_by_admin:
        fail(403, "wholesale_blocked", "خرید عمده برای این حساب مسدود است")
    if policy is not None and (policy.get("wholesale_suspended") or policy.get("status") != "active"):
        fail(403, "vendor_wholesale_suspended", "عمده از این فروشنده فعلاً ممکن نیست")


def change_access(db: Session, profile: BusinessProfile, access: WholesaleAccess, *, previous: str | None,
                  actor_id: int, actor_role: str, reason: str | None = None) -> dict:
    db.flush()
    db.add(WholesaleAccessHistory(
        access_id=access.id, from_status=previous, to_status=access.status, actor_id=actor_id,
        actor_role=actor_role, reason=reason, at=access.updated_at,
    ))
    emit(db, profile, access, new_request=access.status == "requested")
    result = access_view(access)
    db.commit()
    kick_delivery()
    return result


@router.get("/b2b/config", dependencies=[Depends(enabled)])
def business_config():
    return {"business_types": config_list(settings.b2b_business_types_json), "doc_types": document_types()}


@router.get("/b2b/me", dependencies=[Depends(enabled)])
def get_my_profile(user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    profile = buyer_profile(db, user_id)
    return profile_view(profile, db) if profile else None


@router.put("/b2b/me", dependencies=[Depends(enabled)])
def save_profile(body: ProfileInput, user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    if body.business_type not in {row["code"] for row in config_list(settings.b2b_business_types_json)}:
        fail(422, "business_type_invalid", "نوع کسب‌وکار را از فهرست انتخاب کنید")
    contact = upstream(settings.auth_service_url, f"/internal/users/{user_id}/contact")
    if not contact.get("is_active") or not contact.get("phone") or not contact.get("phone_verified"):
        fail(422, "verified_mobile_required", "ابتدا شماره موبایل حساب را تأیید کنید")
    profile = buyer_profile(db, user_id, lock=True)
    values = body.model_dump(include=PROFILE_FIELDS)
    if profile:
        changed = any(getattr(profile, key) != value for key, value in values.items())
        for key, value in values.items():
            setattr(profile, key, value)
    else:
        changed = True
        profile = BusinessProfile(user_id=user_id, **values, profile_version=0, created_at=now(), consent_at=now())
        db.add(profile)
    if "national_id" in body.model_fields_set:
        current = profile.national_id_enc
        if current:
            try:
                current = cipher().decrypt(current.encode()).decode()
            except InvalidToken:
                fail(503, "wholesale_config", "اطلاعات هویتی در دسترس نیست")
        if current != body.national_id:
            profile.national_id_enc = cipher().encrypt(body.national_id.encode()).decode() if body.national_id else None
            profile.national_id_last4 = body.national_id[-4:] if body.national_id else None
            changed = True
    if changed:
        profile.profile_version += 1
        profile.updated_at = now()
    try:
        db.flush()
        if changed:
            audit(db, profile, user_id, "buyer", "profile_saved", profile_version=profile.profile_version)
            for access in db.scalars(select(WholesaleAccess).where(WholesaleAccess.profile_id == profile.id)):
                emit(db, profile, access)
        result = profile_view(profile, db)
        db.commit()
    except IntegrityError:
        db.rollback()
        fail(409, "profile_changed", "پروفایل تغییر کرده است. دوباره تلاش کنید")
    if changed:
        kick_delivery()
    return result


class RequestAccess(BaseModel):
    vendor_id: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=200)


@router.get("/wholesale/access", dependencies=[Depends(enabled)])
def my_access(vendor_ids: str = "", user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    profile = buyer_profile(db, user_id)
    if not profile:
        return {"has_profile": False, "blocked_by_admin": False, "items": []}
    statement = select(WholesaleAccess).where(WholesaleAccess.profile_id == profile.id)
    if vendor_ids:
        keys = vendor_ids.split(",")
        if len(keys) > 100 or any(not key.isascii() or not key.isdecimal() or len(key) > 10 for key in keys):
            fail(422, "vendor_ids_invalid", "شناسهٔ فروشنده نامعتبر است")
        statement = statement.where(WholesaleAccess.vendor_id.in_(map(int, keys)))
    return {"license_expires_at": profile.license_expires_at, "has_profile": True, "blocked_by_admin": profile.blocked_by_admin, "blocked_reason": profile.blocked_reason,
            "items": [access_view(row) for row in db.scalars(statement.order_by(WholesaleAccess.id.desc()))]}


@router.get("/wholesale/vendors/{vendor_id}/conditions", dependencies=[Depends(enabled)])
def conditions(vendor_id: int):
    policy = seller_policy(vendor_id)
    if policy["status"] != "active":
        missing()
    return {
        "store_name": policy["store_name"], "suspended": policy["wholesale_suspended"],
        "min_order_toman": policy["wholesale_min_order_toman"], "required_docs": sorted(required_kinds(policy)),
    }


def update_license_reminders(db: Session, today: date) -> int:
    if not settings.feature_wholesale:
        return 0
    due_dates = [today + timedelta(days=n) for n in (30, 7, 1)]
    candidates = db.scalars(select(BusinessProfile.id).where(BusinessProfile.license_expires_at.in_(due_dates))).all()
    policies = {}
    count = 0
    for profile_id in candidates:
        profile = profile_for_id(db, profile_id, lock=True)
        if profile.license_expires_at not in due_dates:
            db.rollback()
            continue
        days = (profile.license_expires_at - today).days
        key = f"{profile.license_expires_at}:{days}"
        sent = json.loads(profile.reminder_sent_json or "{}")
        if key in sent:
            db.rollback()
            continue
        sellers = db.scalars(select(WholesaleAccess.vendor_id).where(
            WholesaleAccess.profile_id == profile_id, WholesaleAccess.status.in_(("requested", "approved")),
        ))
        for vendor_id in sellers:
            if vendor_id not in policies:
                policies[vendor_id] = required_kinds(seller_policy(vendor_id))
            if policies[vendor_id].intersection({"license", "business_license"}):
                sent[key] = {"id": key, "status": "b2b_license_expiring", "days": days, "at": now().isoformat()}
                profile.reminder_sent_json = json.dumps(sent)
                count += 1
                break
        db.commit()
    return count


@router.get("/b2b/me/notifications", dependencies=[Depends(enabled)])
def buyer_notices(user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    profile = buyer_profile(db, user_id)
    if not profile:
        return []
    history = db.execute(select(WholesaleAccessHistory, WholesaleAccess.vendor_id).join(WholesaleAccess).where(
        WholesaleAccess.profile_id == profile.id, WholesaleAccessHistory.actor_role == "vendor",
    ).order_by(WholesaleAccessHistory.id.desc()).limit(50))
    decisions = [{"id": row.id, "vendor_id": vendor_id, "status": row.to_status, "reason": row.reason, "at": row.at}
            for row, vendor_id in history]
    reminders = list(json.loads(profile.reminder_sent_json or "{}").values())
    return sorted(decisions + reminders, key=lambda row: str(row["at"]), reverse=True)[:50]


@router.post("/wholesale/access", dependencies=[Depends(enabled)])
def request_access(body: RequestAccess, user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    policy = seller_policy(body.vendor_id)
    profile = buyer_profile(db, user_id, lock=True)
    if not profile:
        fail(422, "profile_required", "ابتدا پروفایل کسب‌وکار را کامل کنید")
    reject_block(profile, policy)
    access = db.scalar(select(WholesaleAccess).where(
        WholesaleAccess.profile_id == profile.id, WholesaleAccess.vendor_id == body.vendor_id,
    ).with_for_update())
    previous = access.status if access else None
    if previous == "requested":
        return access_view(access)
    if previous not in (None, "rejected", "withdrawn"):
        fail(409, "wholesale_access_transition", "ارسال دوبارهٔ این درخواست ممکن نیست")
    stamp = now()
    if access:
        updated = access.updated_at.replace(tzinfo=timezone.utc) if access.updated_at.tzinfo is None else access.updated_at
        if stamp < updated + timedelta(hours=settings.b2b_rerequest_hours):
            fail(422, "rerequest_too_soon", "برای ارسال درخواست دوباره کمی صبر کنید")
    kinds = required_kinds(policy)
    missing_kinds = kinds - {doc.kind for doc in live_documents(db, profile.id)}
    if missing_kinds:
        fail(422, "docs_missing", "مدارک درخواستی فروشنده را اضافه کنید", kinds=sorted(missing_kinds))
    if not access:
        access = WholesaleAccess(profile_id=profile.id, vendor_id=body.vendor_id)
        db.add(access)
    access.status, access.buyer_note, access.requested_at, access.updated_at = "requested", body.note, stamp, stamp
    access.reason = access.decided_at = access.decided_by_user_id = access.profile_version_at_decision = None
    return change_access(db, profile, access, previous=previous, actor_id=user_id, actor_role="buyer")


def find_access(db: Session, access_id: int, *, vendor_id: int | None = None,
                profile_id: int | None = None, lock: bool = False) -> WholesaleAccess:
    query = select(WholesaleAccess).where(WholesaleAccess.id == access_id)
    if vendor_id is not None:
        query = query.where(WholesaleAccess.vendor_id == vendor_id)
    if profile_id is not None:
        query = query.where(WholesaleAccess.profile_id == profile_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if not row:
        missing()
    return row


@router.post("/wholesale/access/{access_id}/withdraw", dependencies=[Depends(enabled)])
def withdraw(access_id: int, user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    profile = buyer_profile(db, user_id, lock=True)
    if not profile:
        missing()
    access = find_access(db, access_id, profile_id=profile.id, lock=True)
    if access.status == "withdrawn":
        return access_view(access)
    if access.status != "requested":
        fail(409, "wholesale_access_transition", "فقط درخواست در انتظار تأیید قابل لغو است")
    access.status, access.updated_at = "withdrawn", now()
    return change_access(db, profile, access, previous="requested", actor_id=user_id, actor_role="buyer")


@router.get("/internal/wholesale-access/{access_id}", dependencies=[Depends(enabled)])
def seller_access(access_id: int, vendor_id: int = Query(gt=0), db: Session = Depends(get_db)):
    access = find_access(db, access_id, vendor_id=vendor_id)
    return vendor_view(db, profile_for_id(db, access.profile_id), access, seller_policy(vendor_id))


class Decision(BaseModel):
    vendor_id: int = Field(gt=0)
    actor_user_id: int = Field(gt=0)
    action: Literal["approve", "reject", "suspend", "reactivate"]
    reason: Reason | None = None


@router.post("/internal/wholesale-access/{access_id}/decision", dependencies=[Depends(enabled)])
def decide(access_id: int, body: Decision, db: Session = Depends(get_db)):
    access = find_access(db, access_id, vendor_id=body.vendor_id)
    policy = seller_policy(body.vendor_id)
    profile = profile_for_id(db, access.profile_id, lock=True)
    access = find_access(db, access_id, vendor_id=body.vendor_id, lock=True)
    previous, target = TRANSITIONS[body.action]
    if body.action in ("reject", "suspend") and not body.reason:
        fail(422, "reason_required", "دلیل تغییر را وارد کنید")
    if access.status == target:
        return access_view(access)
    if access.status != previous:
        fail(409, "wholesale_access_transition", "تغییر وضعیت درخواست ممکن نیست")
    if target == "approved":
        reject_block(profile, policy)
        missing_kinds = required_kinds(policy) - {doc.kind for doc in live_documents(db, profile.id)}
        if missing_kinds:
            fail(422, "docs_missing", "مدارک درخواستی فروشنده کامل نیست", kinds=sorted(missing_kinds))
    stamp = now()
    access.status, access.reason, access.updated_at, access.decided_at = target, body.reason, stamp, stamp
    access.suspended_at = stamp if target == "suspended" else None
    access.decided_by_user_id, access.profile_version_at_decision = body.actor_user_id, profile.profile_version
    return change_access(db, profile, access, previous=previous, actor_id=body.actor_user_id,
                         actor_role="vendor", reason=body.reason)


@router.get("/admin/wholesale/settings", dependencies=[Depends(require_admin)])
def wholesale_settings():
    return {"enabled": settings.feature_wholesale, "document_types": document_types()}


@router.get("/admin/wholesale/profiles", dependencies=[Depends(enabled), Depends(require_admin)])
def admin_profiles(q: str = Query("", max_length=160), db: Session = Depends(get_db)):
    statement = select(BusinessProfile)
    if q.strip():
        statement = statement.where(BusinessProfile.business_name.ilike(f"%{q.strip()}%"))
    return [profile_view(profile, db) for profile in db.scalars(statement.order_by(BusinessProfile.id.desc()).limit(100))]


@router.get("/admin/wholesale/profiles/{profile_id}", dependencies=[Depends(enabled), Depends(require_admin)])
def admin_profile(profile_id: int, db: Session = Depends(get_db)):
    profile = profile_for_id(db, profile_id)
    rows = list(db.scalars(select(WholesaleAccess).where(WholesaleAccess.profile_id == profile.id)))
    history = db.scalars(select(WholesaleAccessHistory).where(
        WholesaleAccessHistory.access_id.in_([access.id for access in rows]),
    ).order_by(WholesaleAccessHistory.id.desc()))
    return {**profile_view(profile, db), "relationships": [access_view(row) for row in rows],
            "decision_history": [{key: getattr(row, key) for key in (
                "access_id", "from_status", "to_status", "actor_role", "actor_id", "reason", "at",
            )} for row in history]}


@router.get("/admin/wholesale/access", dependencies=[Depends(enabled), Depends(require_admin)])
def admin_access(vendor_id: int | None = None, status: AccessStatus | None = None, db: Session = Depends(get_db)):
    statement = select(WholesaleAccess)
    if vendor_id is not None:
        statement = statement.where(WholesaleAccess.vendor_id == vendor_id)
    if status:
        statement = statement.where(WholesaleAccess.status == status)
    return [{**access_view(row), "profile_id": row.profile_id}
            for row in db.scalars(statement.order_by(WholesaleAccess.id.desc()).limit(200))]


class AuditReason(BaseModel):
    reason: Reason


def admin_action(profile_id: int, action: Literal["block", "unblock", "reveal"],
                 body: AuditReason, admin: dict, db: Session):
    profile = profile_for_id(db, profile_id, lock=True)
    audit(db, profile, int(admin["sub"]), "admin", action, reason=body.reason)
    if action == "reveal":
        try:
            value = cipher().decrypt(profile.national_id_enc.encode()).decode() if profile.national_id_enc else None
        except InvalidToken:
            fail(503, "wholesale_config", "اطلاعات هویتی در دسترس نیست")
        db.commit()
        return JSONResponse({"national_id": value}, headers={"Cache-Control": "no-store"})
    profile.blocked_by_admin = action == "block"
    profile.blocked_reason = body.reason if profile.blocked_by_admin else None
    result = profile_view(profile, db)
    db.commit()
    return result


@router.post("/admin/wholesale/profiles/{profile_id}/block", dependencies=[Depends(enabled)])
def block(profile_id: int, body: AuditReason, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return admin_action(profile_id, "block", body, admin, db)


@router.post("/admin/wholesale/profiles/{profile_id}/unblock", dependencies=[Depends(enabled)])
def unblock(profile_id: int, body: AuditReason, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return admin_action(profile_id, "unblock", body, admin, db)


@router.post("/admin/wholesale/profiles/{profile_id}/reveal", dependencies=[Depends(enabled)])
def reveal(profile_id: int, body: AuditReason, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return admin_action(profile_id, "reveal", body, admin, db)
