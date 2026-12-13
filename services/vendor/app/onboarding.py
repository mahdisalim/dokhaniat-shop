"""Phase 2a onboarding / KYC: 5-section wizard, uploads, per-section and per-document review,
audit log and the approval flow (docs/architecture.md §13.2).

Imported at the bottom of app.main (it reuses the profile helpers defined there).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import core, files, kyc, selling
from app.config import settings
from app.db import get_db
from app.main import (
    wholesale_enabled,
    DELIVERY_MODES, SALES_MODES, STATUS_FA, _catalog_sync, _modes, profile_out, require_profile,
)
from app.models import (
    ENTITY_TYPES, SECTIONS, VendorAuditLog, VendorDocument, VendorLicense, VendorLocation, VendorPayoutAccount,
    VendorProfile, VendorReviewItem,
)
from app.security import get_auth_payload, require_admin

router = APIRouter()

SECTION_FA = {"identity": "هویت", "store": "فروشگاه", "licenses": "مجوزها", "finance": "اطلاعات مالی", "operations": "مدل فعالیت"}
DOC_STATUS_FA = {"submitted": "در انتظار بررسی", "approved": "تأیید شده", "rejected": "رد شده"}
REVIEW_FA = {"pending": "در انتظار بررسی", "approved": "تأیید شده", "rejected": "نیاز به اصلاح"}
MAX_DOCS = 30
MAX_LICENSES = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(v):
    return v.isoformat() if v else None


def _err(status: int, message_fa: str, code: str):
    raise HTTPException(status, detail={"message_fa": message_fa, "code": code})


# ------------------------------------------------------------------ state builders
def _warehouse(db: Session, p: VendorProfile) -> VendorLocation | None:
    return (db.query(VendorLocation).filter(VendorLocation.profile_id == p.id, VendorLocation.kind == "warehouse")
            .order_by(VendorLocation.is_default.desc(), VendorLocation.id).first())


def _account(db: Session, p: VendorProfile) -> VendorPayoutAccount | None:
    return db.query(VendorPayoutAccount).filter(VendorPayoutAccount.profile_id == p.id).first()


def _reviews(db: Session, p: VendorProfile) -> dict[str, VendorReviewItem]:
    return {r.section: r for r in db.query(VendorReviewItem).filter(VendorReviewItem.profile_id == p.id)}


def _cities(p: VendorProfile) -> list[str]:
    try:
        v = json.loads(p.coverage_cities_json or "[]")
    except ValueError:
        v = []
    return [str(c) for c in v if str(c).strip()][:200]


def doc_out(d: VendorDocument, *, admin: bool = False) -> dict:
    base = "/vendor/admin/documents" if admin else "/vendor/me/documents"
    return {"id": d.id, "kind": d.kind, "title": d.title, "license_id": d.license_id, "status": d.status,
            "status_fa": DOC_STATUS_FA.get(d.status, d.status), "reject_reason": d.reject_reason,
            "mime": d.mime, "size_bytes": d.size_bytes, "original_name": d.original_name,
            "has_file": bool(d.file_path), "file_url": f"{base}/{d.id}/file" if d.file_path else None,
            "created_at": _iso(d.created_at), "reviewed_at": _iso(d.reviewed_at)}


def license_out(lic: VendorLicense, docs: list[VendorDocument], *, admin: bool = False, today: date | None = None) -> dict:
    today = today or kyc.today()
    types = {t["key"]: t for t in kyc.license_types()}
    t = types.get(lic.type, {"label_fa": lic.type, "required": False})
    return {"id": lic.id, "type": lic.type, "type_fa": t["label_fa"], "required": t["required"], "number": lic.number,
            "issuer": lic.issuer, "issued_at": _iso(lic.issued_at), "expires_at": _iso(lic.expires_at),
            "days_left": (lic.expires_at - today).days if lic.expires_at else None,
            "status": lic.status, "status_fa": DOC_STATUS_FA.get(lic.status, lic.status), "reject_reason": lic.reject_reason,
            "documents": [doc_out(d, admin=admin) for d in docs if d.license_id == lic.id]}


def _missing(db: Session, p: VendorProfile, pickup_active: bool | None = None) -> dict[str, list[str]]:
    from app.pickup_capability import pickup_available
    if pickup_active is None:
        pickup_active = pickup_available()
    today = kyc.today()
    m: dict[str, list[str]] = {s: [] for s in SECTIONS}
    # identity
    if p.entity_type not in ENTITY_TYPES:
        m["identity"].append("نوع شخص")
    if not p.first_name.strip() or not p.last_name.strip():
        m["identity"].append("نام و نام خانوادگی")
    if not p.national_id_enc:
        m["identity"].append("کد ملی")
    if p.entity_type == "company":
        if not p.company_name.strip():
            m["identity"].append("نام شرکت")
        if not kyc.valid_company_id(p.company_national_id):
            m["identity"].append("شناسه ملی شرکت")
        if not p.company_reg_no.strip():
            m["identity"].append("شماره ثبت")
    # store
    if len(p.shop_name_fa.strip()) < 2:
        m["store"].append("نام فروشگاه")
    if not kyc.MOBILE.match(p.phone or ""):
        m["store"].append("موبایل")
    if not p.city.strip():
        m["store"].append("شهر")
    if not p.address.strip():
        m["store"].append("نشانی")
    if p.status != "approved" and not kyc.POSTAL.match(kyc.digits(p.postal_code or "")):
        m["store"].append("کد پستی فروشگاه")
    wh = _warehouse(db, p)
    if not wh or not wh.city.strip() or not wh.address.strip():
        m["store"].append("انبار ارسال")
    if p.status != "approved" and (not wh or not kyc.POSTAL.match(kyc.digits(wh.postal_code or ""))):
        m["store"].append("کد پستی انبار")
    # licences: every required type needs an unexpired, not-rejected licence with an uploaded file
    lics = db.query(VendorLicense).filter(VendorLicense.profile_id == p.id).all()
    docs = db.query(VendorDocument).filter(VendorDocument.profile_id == p.id).all()
    for key in kyc.required_license_types():
        ok = False
        for lic in lics:
            if lic.type != key or lic.status == "rejected" or not lic.expires_at or lic.expires_at < today:
                continue
            if any(d.license_id == lic.id and d.file_path and d.status != "rejected" for d in docs):
                ok = True
                break
        if not ok:
            m["licenses"].append(selling.license_label(key))
    # finance
    acct = _account(db, p)
    if not acct or not acct.iban_enc:
        m["finance"].append("شماره شبا")
    if not acct or not acct.holder_name.strip():
        m["finance"].append("نام صاحب حساب")
    # operations
    modes = _modes(p.delivery_modes_json)
    if not pickup_active:
        modes = [m for m in modes if m != "in_person_pickup"]
    if p.sales_mode not in SALES_MODES:
        m["operations"].append("نوع فروش")
    if not modes:
        m["operations"].append("روش تحویل")
    if "in_person_pickup" in modes and not p.pickup_address.strip():
        m["operations"].append("نشانی تحویل حضوری")
    if p.status != "approved" and "in_person_pickup" in modes and not kyc.POSTAL.match(kyc.digits(p.pickup_postal_code or "")):
        m["operations"].append("کد پستی تحویل حضوری")
    if "vendor_direct" in modes and not _cities(p):
        m["operations"].append("شهرهای تحت پوشش")
    return m


def _has_rejected_license_items(db: Session, p: VendorProfile) -> bool:
    return bool(
        db.query(VendorLicense).filter(VendorLicense.profile_id == p.id, VendorLicense.status == "rejected").first()
        or db.query(VendorDocument).filter(VendorDocument.profile_id == p.id, VendorDocument.status == "rejected",
                                           VendorDocument.file_path != "").first()
    )


def editable(db: Session, p: VendorProfile, section: str) -> bool:
    if p.status == "draft":
        return True
    if p.status == "needs_changes":
        r = _reviews(db, p).get(section)
        if section == "licenses" and _has_rejected_license_items(db, p):
            return True
        return not r or r.status != "approved"
    if p.status == "approved":
        return section in ("store", "operations", "licenses")
    return False


def _require_editable(db: Session, p: VendorProfile, section: str) -> None:
    if not editable(db, p, section):
        if p.status == "submitted":
            _err(409, "درخواست شما در حال بررسی است و فعلاً قابل ویرایش نیست", "under_review")
        _err(409, f"بخش «{SECTION_FA[section]}» در این وضعیت قابل ویرایش نیست", "section_locked")


def logo_url(p: VendorProfile) -> str | None:
    return f"/vendor/logos/{p.logo_path.split('/')[-1]}" if p.logo_path else None


def onboarding_state(db: Session, p: VendorProfile, *, admin: bool = False) -> dict:
    from app.pickup_capability import pickup_available
    pickup_active = pickup_available()
    missing = _missing(db, p, pickup_active)
    reviews = _reviews(db, p)
    wh = _warehouse(db, p)
    acct = _account(db, p)
    docs = db.query(VendorDocument).filter(VendorDocument.profile_id == p.id).order_by(VendorDocument.id).all()
    lics = db.query(VendorLicense).filter(VendorLicense.profile_id == p.id).order_by(VendorLicense.id).all()
    sections = {}
    for s in SECTIONS:
        r = reviews.get(s)
        sections[s] = {"label_fa": SECTION_FA[s], "complete": not missing[s], "missing": missing[s],
                       "review": r.status if r else None, "review_fa": REVIEW_FA.get(r.status, "") if r else "",
                       "reason": r.reason if r else "", "editable": editable(db, p, s)}
    out = {
        "profile": profile_out(p, admin=admin),
        "identity": {"entity_type": p.entity_type, "first_name": p.first_name, "last_name": p.last_name,
                     "national_id_set": bool(p.national_id_enc), "national_id_masked": kyc.mask_tail(p.national_id_last4, 10),
                     "company_name": p.company_name, "company_national_id": p.company_national_id,
                     "company_reg_no": p.company_reg_no},
        "store": {"shop_name_fa": p.shop_name_fa, "slug": p.slug, "description_fa": p.description_fa,
                  "contact_name": p.contact_name, "phone": p.phone, "email": p.email, "landline": p.landline,
                  "city": p.city, "address": p.address, "postal_code": p.postal_code or "", "logo_url": logo_url(p),
                  "warehouse": {"title": wh.title, "province": wh.province, "city": wh.city, "address": wh.address,
                                "postal_code": wh.postal_code, "phone": wh.phone} if wh else None},
        "licenses": [license_out(lic, docs, admin=admin) for lic in lics],
        "license_types": kyc.license_types(),
        "documents": [doc_out(d, admin=admin) for d in docs],
        "finance": {"iban_set": bool(acct and acct.iban_enc), "iban_masked": kyc.mask_iban(acct.iban_last4) if acct else "",
                    "holder_name": acct.holder_name if acct else "", "bank_name": acct.bank_name if acct else ""},
        "operations": {"sales_mode": p.sales_mode, "delivery_modes": _modes(p.delivery_modes_json),
                       "pickup_enabled": pickup_active,
                       "pickup_address": p.pickup_address, "pickup_postal_code": p.pickup_postal_code or "",
                       "coverage_cities": _cities(p), "shipping_note_fa": p.shipping_note_fa},
        "postal_warnings": [label for missing, label in (
            (not kyc.POSTAL.match(kyc.digits(p.postal_code or "")), "کد پستی فروشگاه را تکمیل کنید"),
            (not wh or not kyc.POSTAL.match(kyc.digits(wh.postal_code or "")), "کد پستی انبار را تکمیل کنید"),
            (pickup_active and "in_person_pickup" in _modes(p.delivery_modes_json) and not kyc.POSTAL.match(kyc.digits(p.pickup_postal_code or "")), "کد پستی محل تحویل حضوری را تکمیل کنید"),
        ) if missing],
        "sections": sections,
        "can_submit": p.status in ("draft", "needs_changes") and not any(missing.values()),
        "can_sell": selling.can_sell(p),
        "selling_blocked_reason": p.selling_blocked_reason,
        "selling_blocked_fa": selling.BLOCK_FA.get(p.selling_blocked_reason, ""),
        "limits": {"doc_max_mb": settings.vendor_doc_max_mb, "logo_max_mb": settings.vendor_logo_max_mb},
    }
    return out


# ------------------------------------------------------------------ vendor: wizard
@router.get("/me/onboarding")
def my_onboarding(p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    return onboarding_state(db, p)


class IdentityIn(BaseModel):
    entity_type: str = "person"
    first_name: str = Field(min_length=1, max_length=128)
    last_name: str = Field(min_length=1, max_length=128)
    national_id: str | None = Field(default=None, max_length=20)  # omit to keep the stored one
    company_name: str = Field(default="", max_length=255)
    company_national_id: str = Field(default="", max_length=20)
    company_reg_no: str = Field(default="", max_length=32)


@router.put("/me/onboarding/identity")
def put_identity(body: IdentityIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                 db: Session = Depends(get_db)):
    _require_editable(db, p, "identity")
    if body.entity_type not in ENTITY_TYPES:
        _err(422, "نوع شخص نامعتبر است", "bad_entity_type")
    changed = ["entity_type", "first_name", "last_name"]
    p.entity_type, p.first_name, p.last_name = body.entity_type, body.first_name.strip(), body.last_name.strip()
    if body.national_id is not None and body.national_id.strip():
        nid = kyc.digits(body.national_id)
        if not kyc.valid_national_id(nid):
            _err(422, "کد ملی معتبر نیست", "bad_national_id")
        p.national_id_enc, p.national_id_last4 = kyc.encrypt(nid), nid[-4:]
        changed.append("national_id")
    if body.entity_type == "company":
        cid = kyc.digits(body.company_national_id)
        if not kyc.valid_company_id(cid):
            _err(422, "شناسه ملی شرکت باید ۱۱ رقم باشد", "bad_company_id")
        p.company_name, p.company_national_id, p.company_reg_no = body.company_name.strip(), cid, kyc.digits(body.company_reg_no)
        changed += ["company_name", "company_national_id", "company_reg_no"]
    else:
        p.company_name = p.company_national_id = p.company_reg_no = ""
    p.contact_name = f"{p.first_name} {p.last_name}".strip()
    selling.audit(db, p.id, "identity_saved", actor=payload, diff={"fields": changed})
    db.commit()
    return onboarding_state(db, p)


class WarehouseIn(BaseModel):
    title: str = Field(default="انبار اصلی", max_length=255)
    province: str = Field(default="", max_length=128)
    city: str = Field(min_length=1, max_length=128)
    address: str = Field(min_length=3, max_length=2000)
    postal_code: str = Field(default="", max_length=20)
    phone: str = Field(default="", max_length=32)


class StoreIn(BaseModel):
    shop_name_fa: str = Field(min_length=2, max_length=255)
    description_fa: str = Field(default="", max_length=4000)
    phone: str = Field(max_length=32)
    email: str = Field(default="", max_length=255)
    landline: str = Field(default="", max_length=32)
    city: str = Field(min_length=1, max_length=128)
    address: str = Field(min_length=3, max_length=2000)
    postal_code: str = Field(default="", max_length=20)
    warehouse: WarehouseIn


def _sync_live(db: Session, p: VendorProfile) -> None:
    """An approved vendor's public data (name, city, modes) is pushed to the catalog right away."""
    if p.status == "approved" and p.catalog_vendor_id:
        _catalog_sync(p, selling.desired_catalog_status(p))
        p.catalog_status = selling.desired_catalog_status(p)


@router.put("/me/onboarding/store")
def put_store(body: StoreIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
              db: Session = Depends(get_db)):
    _require_editable(db, p, "store")
    phone, landline = kyc.digits(body.phone), kyc.digits(body.landline)
    if not kyc.MOBILE.match(phone):
        _err(422, "شماره موبایل باید با ۰۹ شروع شود و ۱۱ رقم باشد", "bad_mobile")
    if landline and not kyc.LANDLINE.match(landline):
        _err(422, "تلفن ثابت را با کد شهر و ۱۱ رقم وارد کنید", "bad_landline")
    store_postal = kyc.digits(body.postal_code)
    if store_postal and not kyc.POSTAL.match(store_postal):
        _err(422, "کد پستی فروشگاه باید ۱۰ رقم باشد", "bad_postal_code")
    if p.status != "approved" and not kyc.POSTAL.match(store_postal):
        _err(422, "کد پستی فروشگاه باید ۱۰ رقم باشد", "bad_postal_code")
    postal = kyc.digits(body.warehouse.postal_code)
    if postal and not kyc.POSTAL.match(postal):
        _err(422, "کد پستی انبار باید ۱۰ رقم باشد", "bad_warehouse_postal_code")
    if p.status != "approved" and not kyc.POSTAL.match(postal):
        _err(422, "کد پستی انبار باید ۱۰ رقم باشد", "bad_warehouse_postal_code")
    p.shop_name_fa, p.description_fa, p.phone = body.shop_name_fa.strip(), body.description_fa.strip(), phone
    p.email, p.landline, p.city, p.address = body.email.strip(), landline, body.city.strip(), body.address.strip()
    if store_postal or p.status != "approved":
        p.postal_code = store_postal
    wh = _warehouse(db, p)
    if not wh:
        wh = VendorLocation(profile_id=p.id, kind="warehouse", is_default=True)
        db.add(wh)
    w = body.warehouse
    wh.title, wh.province, wh.city, wh.address = w.title.strip() or "انبار اصلی", w.province.strip(), w.city.strip(), w.address.strip()
    if postal or p.status != "approved":
        wh.postal_code = postal
    wh.phone = kyc.digits(w.phone)
    selling.audit(db, p.id, "store_saved", actor=payload, diff={"shop_name_fa": p.shop_name_fa, "city": p.city})
    _sync_live(db, p)
    db.commit()
    return onboarding_state(db, p)


class FinanceIn(BaseModel):
    iban: str | None = Field(default=None, max_length=40)  # omit to keep the stored one
    holder_name: str = Field(min_length=2, max_length=255)
    bank_name: str = Field(default="", max_length=128)


@router.put("/me/onboarding/finance")
def put_finance(body: FinanceIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                db: Session = Depends(get_db)):
    _require_editable(db, p, "finance")
    acct = _account(db, p)
    if not acct:
        acct = VendorPayoutAccount(profile_id=p.id)
        db.add(acct)
    changed = ["holder_name", "bank_name"]
    if body.iban is not None and body.iban.strip():
        iban = kyc.normalize_iban(body.iban)
        if not kyc.valid_iban(iban):
            _err(422, "شماره شبا معتبر نیست (IR و ۲۴ رقم)", "bad_iban")
        acct.iban_enc, acct.iban_last4 = kyc.encrypt(iban), iban[-4:]
        changed.append("iban")
    acct.holder_name, acct.bank_name = body.holder_name.strip(), body.bank_name.strip()
    selling.audit(db, p.id, "finance_saved", actor=payload, diff={"fields": changed})
    db.commit()
    return onboarding_state(db, p)


class OperationsIn(BaseModel):
    sales_mode: str = "retail_only"
    delivery_modes: list[str] = Field(default_factory=list)
    pickup_address: str = Field(default="", max_length=2000)
    pickup_postal_code: str = Field(default="", max_length=20)
    coverage_cities: list[str] = Field(default_factory=list, max_length=200)
    shipping_note_fa: str = Field(default="", max_length=2000)


@router.put("/me/onboarding/operations")
def put_operations(body: OperationsIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                   db: Session = Depends(get_db)):
    _require_editable(db, p, "operations")
    if body.sales_mode not in SALES_MODES:
        _err(422, "نوع فروش نامعتبر است", "bad_sales_mode")
    from app.models import LEGACY_MODES
    modes = [m for m in dict.fromkeys(LEGACY_MODES.get(x, x) for x in body.delivery_modes) if m in DELIVERY_MODES]
    if not modes or len(modes) != len(set(body.delivery_modes)):
        _err(422, "روش تحویل نامعتبر است", "bad_delivery_modes")
    from app.pickup_capability import pickup_available
    pickup_active = pickup_available()
    if "in_person_pickup" in modes and not pickup_active:
        _err(422, "تحویل حضوری فروشنده برای سفارش‌های جدید غیرفعال است", "vendor_pickup_disabled")
    if "in_person_pickup" in modes and not body.pickup_address.strip():
        _err(422, "برای تحویل حضوری نشانی محل تحویل را وارد کنید", "pickup_address_required")
    pickup_postal = kyc.digits(body.pickup_postal_code)
    existing_modes = set(_modes(p.delivery_modes_json))
    legacy_approved_pickup = p.status == "approved" and "in_person_pickup" in existing_modes and not pickup_postal
    if "in_person_pickup" in modes and pickup_postal and not kyc.POSTAL.match(pickup_postal):
        _err(422, "کد پستی محل تحویل حضوری باید ۱۰ رقم باشد", "bad_pickup_postal_code")
    if "in_person_pickup" in modes and not legacy_approved_pickup and not kyc.POSTAL.match(pickup_postal):
        _err(422, "کد پستی محل تحویل حضوری باید ۱۰ رقم باشد", "bad_pickup_postal_code")
    if "platform_fulfilment" in modes:
        from app.delivery_api import pf_allowed
        if not pf_allowed(p):
            _err(422, "ارسال یکجا توسط فروشگاه را پس از تأیید و فعال‌سازی فروشگاه می‌توانید انتخاب کنید", "platform_fulfilment_not_allowed")
    cities = [c.strip()[:64] for c in body.coverage_cities if c and c.strip()]
    if p.status != "approved" or not p.catalog_vendor_id or not wholesale_enabled():
        p.sales_mode = body.sales_mode
    keep_pickup = not pickup_active and "in_person_pickup" in existing_modes
    stored_modes = modes + (["in_person_pickup"] if keep_pickup else [])
    p.delivery_modes_json = json.dumps(stored_modes)
    if not keep_pickup:
        p.pickup_address = body.pickup_address.strip() if "in_person_pickup" in modes else ""
        if "in_person_pickup" not in modes:
            p.pickup_postal_code = ""
        elif pickup_postal:
            p.pickup_postal_code = pickup_postal
    p.coverage_cities_json = json.dumps(list(dict.fromkeys(cities)), ensure_ascii=False)
    p.shipping_note_fa = body.shipping_note_fa.strip()
    selling.audit(db, p.id, "operations_saved", actor=payload, diff={"sales_mode": p.sales_mode, "delivery_modes": modes})
    _sync_live(db, p)
    db.commit()
    return onboarding_state(db, p)


# ---- logo (the only public file)
def push_logo(db: Session, p: VendorProfile) -> None:
    """Copy the logo to the catalog (public media), so the storefront never depends on this service."""
    if not p.catalog_vendor_id or p.logo_synced:
        return
    path = files.resolve(p.logo_path) if p.logo_path else None
    if path is None:
        code, _ = core.request("DELETE", settings.catalog_service_url, f"/internal/vendors/{p.catalog_vendor_id}/logo")
    else:
        mime = files.LOGO_TYPES.get(path.suffix, "application/octet-stream")
        code, _ = core.request("PUT", settings.catalog_service_url, f"/internal/vendors/{p.catalog_vendor_id}/logo",
                               files={"file": (f"logo{path.suffix}", path.read_bytes(), mime)})
    p.logo_synced = code in (200, 204)


@router.post("/me/logo")
async def upload_logo(file: UploadFile = File(...), payload: dict = Depends(get_auth_payload),
                      p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    _require_editable(db, p, "store")
    data = await files.read_limited(file, settings.vendor_logo_max_mb)
    meta = files.store(data, "logos", files.LOGO_TYPES)
    old = p.logo_path
    p.logo_path, p.logo_synced = meta["file_path"], False
    if old:
        files.remove(old)
    selling.audit(db, p.id, "logo_uploaded", actor=payload, diff={"size": meta["size_bytes"]})
    push_logo(db, p)
    db.commit()
    return onboarding_state(db, p)


@router.get("/logos/{name}")
def public_logo(name: str, db: Session = Depends(get_db)):
    p = db.query(VendorProfile).filter(VendorProfile.logo_path == f"logos/{name}").first()
    if not p:
        _err(404, "تصویر پیدا نشد", "not_found")
    resp = files.serve(p.logo_path, files.LOGO_TYPES.get("." + name.rsplit(".", 1)[-1], "image/png"))
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


# ---- licences
class LicenseIn(BaseModel):
    type: str = Field(max_length=32)
    number: str = Field(min_length=1, max_length=64)
    issuer: str = Field(default="", max_length=255)
    issued_at: date | None = None
    expires_at: date


def _check_license(body: LicenseIn) -> None:
    if body.type not in {t["key"] for t in kyc.license_types()}:
        _err(422, "نوع مجوز نامعتبر است", "bad_license_type")
    if body.expires_at < kyc.today():
        _err(422, "تاریخ انقضای مجوز گذشته است", "license_expired")
    if body.issued_at and body.issued_at > body.expires_at:
        _err(422, "تاریخ صدور بعد از انقضا است", "bad_dates")


def _my_license(db: Session, p: VendorProfile, lid: int) -> VendorLicense:
    lic = db.get(VendorLicense, lid)
    if not lic or lic.profile_id != p.id:
        _err(404, "مجوز پیدا نشد", "not_found")
    return lic


@router.post("/me/licenses")
def add_license(body: LicenseIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                db: Session = Depends(get_db)):
    _require_editable(db, p, "licenses")
    _check_license(body)
    if db.query(VendorLicense).filter(VendorLicense.profile_id == p.id).count() >= MAX_LICENSES:
        _err(400, f"حداکثر {MAX_LICENSES} مجوز", "too_many")
    lic = VendorLicense(profile_id=p.id, type=body.type, number=kyc.digits(body.number) or body.number.strip(),
                        issuer=body.issuer.strip(), issued_at=body.issued_at, expires_at=body.expires_at, status="submitted")
    db.add(lic)
    db.flush()
    selling.audit(db, p.id, "license_added", actor=payload, entity="license", entity_id=lic.id,
                  diff={"type": lic.type, "expires_at": lic.expires_at.isoformat()})
    db.commit()
    return onboarding_state(db, p)


@router.put("/me/licenses/{lid}")
def edit_license(lid: int, body: LicenseIn, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                 db: Session = Depends(get_db)):
    _require_editable(db, p, "licenses")
    lic = _my_license(db, p, lid)
    if lic.status == "approved":
        _err(409, "مجوز تأییدشده قابل ویرایش نیست؛ برای تمدید، مجوز جدید ثبت کنید", "license_locked")
    _check_license(body)
    lic.type, lic.number, lic.issuer = body.type, kyc.digits(body.number) or body.number.strip(), body.issuer.strip()
    lic.issued_at, lic.expires_at, lic.status, lic.reject_reason = body.issued_at, body.expires_at, "submitted", ""
    selling.audit(db, p.id, "license_edited", actor=payload, entity="license", entity_id=lic.id,
                  diff={"type": lic.type, "expires_at": lic.expires_at.isoformat()})
    db.commit()
    return onboarding_state(db, p)


@router.delete("/me/licenses/{lid}")
def delete_license(lid: int, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                   db: Session = Depends(get_db)):
    _require_editable(db, p, "licenses")
    lic = _my_license(db, p, lid)
    if lic.status == "approved":
        _err(409, "مجوز تأییدشده قابل حذف نیست", "license_locked")
    for d in db.query(VendorDocument).filter(VendorDocument.license_id == lic.id).all():
        files.remove(d.file_path)
        db.delete(d)
    selling.audit(db, p.id, "license_deleted", actor=payload, entity="license", entity_id=lic.id, diff={"type": lic.type})
    db.delete(lic)
    db.commit()
    return onboarding_state(db, p)


# ---- documents (private uploads)
@router.get("/me/documents")
def my_documents(p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    return [doc_out(d) for d in db.query(VendorDocument).filter(VendorDocument.profile_id == p.id).order_by(VendorDocument.id.desc())]


@router.post("/me/documents")
async def add_document(file: UploadFile = File(...), kind: str = Form("license"), title: str = Form(""),
                       license_id: int | None = Form(None), payload: dict = Depends(get_auth_payload),
                       p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    _require_editable(db, p, "licenses")
    if license_id is not None:
        lic = _my_license(db, p, license_id)
        if lic.status == "approved":
            _err(409, "به مجوز تأییدشده نمی‌توان مدرک افزود؛ مجوز جدید ثبت کنید", "license_locked")
    if db.query(VendorDocument).filter(VendorDocument.profile_id == p.id).count() >= MAX_DOCS:
        _err(400, f"حداکثر {MAX_DOCS} مدرک", "too_many")
    data = await files.read_limited(file, settings.vendor_doc_max_mb)
    meta = files.store(data, f"docs/{p.id}", files.DOC_TYPES)
    d = VendorDocument(profile_id=p.id, kind=(kind or "license")[:32], title=(title or file.filename or "")[:255],
                       license_id=license_id, status="submitted", original_name=(file.filename or "")[:255], **meta)
    db.add(d)
    db.flush()
    selling.audit(db, p.id, "document_uploaded", actor=payload, entity="document", entity_id=d.id,
                  diff={"license_id": license_id, "mime": d.mime, "size": d.size_bytes})
    db.commit()
    return onboarding_state(db, p)


def _my_doc(db: Session, p: VendorProfile, did: int) -> VendorDocument:
    d = db.get(VendorDocument, did)
    if not d or d.profile_id != p.id:
        _err(404, "مدرک پیدا نشد", "not_found")
    return d


@router.get("/me/documents/{did}/file")
def my_document_file(did: int, p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    d = _my_doc(db, p, did)
    return files.serve(d.file_path, d.mime, d.original_name)


@router.delete("/me/documents/{did}")
def delete_document(did: int, payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile),
                    db: Session = Depends(get_db)):
    _require_editable(db, p, "licenses")
    d = _my_doc(db, p, did)
    if d.status == "approved":
        _err(409, "مدرک تأییدشده قابل حذف نیست", "document_locked")
    files.remove(d.file_path)
    selling.audit(db, p.id, "document_deleted", actor=payload, entity="document", entity_id=d.id)
    db.delete(d)
    db.commit()
    return onboarding_state(db, p)


@router.post("/me/onboarding/submit")
def submit(payload: dict = Depends(get_auth_payload), p: VendorProfile = Depends(require_profile), db: Session = Depends(get_db)):
    if p.status not in ("draft", "needs_changes"):
        _err(409, "در این وضعیت امکان ارسال نیست", "bad_state")
    missing = _missing(db, p)
    gaps = [f"{SECTION_FA[s]}: {'، '.join(v)}" for s, v in missing.items() if v]
    if gaps:
        _err(422, "اطلاعات ناقص است — " + " | ".join(gaps), "incomplete")
    reviews = _reviews(db, p)
    for s in SECTIONS:
        r = reviews.get(s)
        if r is None:
            db.add(VendorReviewItem(profile_id=p.id, section=s, status="pending"))
        elif r.status != "approved":
            r.status, r.reason, r.decided_by, r.decided_at = "pending", "", None, None
    before = p.status
    p.status, p.submitted_at, p.review_round = "submitted", _now(), (p.review_round or 0) + 1
    selling.audit(db, p.id, "submitted", actor=payload, diff={"from": before, "round": p.review_round})
    db.commit()
    selling.notify_vendor(p, "vendor_onboarding_status", {"status_fa": STATUS_FA["submitted"], "reason": "",
                                                          "panel_url": selling.panel_url("/onboarding")},
                          key=f"vendor_status:{p.id}:submitted:{p.review_round}")
    from app.notify import notify_staff
    notify_staff("staff_vendor_application", {
        "shop_name_vendor": p.shop_name_fa,
        "vendor_id": p.catalog_vendor_id or p.id,
        "admin_url": f"/vendors/{p.id}",
    }, key=f"vendor-application:{p.id}:submitted:{p.review_round}")
    return onboarding_state(db, p)


# ------------------------------------------------------------------ admin review
def _profile_or_404(db: Session, vid: int) -> VendorProfile:
    p = db.get(VendorProfile, vid)
    if not p:
        _err(404, "فروشنده پیدا نشد", "not_found")
    return p


def audit_out(a: VendorAuditLog) -> dict:
    try:
        diff = json.loads(a.diff_json or "{}")
    except ValueError:
        diff = {}
    return {"id": a.id, "action": a.action, "entity": a.entity, "entity_id": a.entity_id, "actor_user_id": a.actor_user_id,
            "actor_role": a.actor_role, "diff": diff, "created_at": _iso(a.created_at)}


@router.get("/admin/vendors/{vid}/onboarding")
def admin_onboarding(vid: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    p = _profile_or_404(db, vid)
    out = onboarding_state(db, p, admin=True)
    out["store"]["logo_url"] = f"/vendor/admin/vendors/{p.id}/logo" if p.logo_path else None
    out["audit"] = [audit_out(a) for a in db.query(VendorAuditLog).filter(VendorAuditLog.profile_id == p.id)
                    .order_by(VendorAuditLog.id.desc()).limit(200)]
    return out


@router.get("/admin/vendors/{vid}/audit")
def admin_audit(vid: int, limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db), _=Depends(require_admin)):
    _profile_or_404(db, vid)
    return [audit_out(a) for a in db.query(VendorAuditLog).filter(VendorAuditLog.profile_id == vid)
            .order_by(VendorAuditLog.id.desc()).limit(limit)]


@router.get("/admin/vendors/{vid}/logo")
def admin_logo(vid: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    p = _profile_or_404(db, vid)
    return files.serve(p.logo_path, files.LOGO_TYPES.get("." + (p.logo_path.rsplit(".", 1)[-1] if p.logo_path else ""), "image/png"))


@router.get("/admin/documents/{did}/file")
def admin_document_file(did: int, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    d = db.get(VendorDocument, did)
    if not d:
        _err(404, "مدرک پیدا نشد", "not_found")
    selling.audit(db, d.profile_id, "document_viewed", actor=payload, entity="document", entity_id=d.id)
    db.commit()
    return files.serve(d.file_path, d.mime, d.original_name)


class RevealIn(BaseModel):
    field: str


@router.post("/admin/vendors/{vid}/reveal")
def admin_reveal(vid: int, body: RevealIn, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    """Show a sensitive value to a super admin; every reveal is audit-logged."""
    p = _profile_or_404(db, vid)
    if body.field == "national_id":
        value = kyc.decrypt(p.national_id_enc)
    elif body.field == "iban":
        acct = _account(db, p)
        value = kyc.decrypt(acct.iban_enc) if acct else ""
    else:
        _err(422, "فیلد نامعتبر", "bad_field")
    selling.audit(db, p.id, f"revealed_{body.field}", actor=payload)
    db.commit()
    return {"field": body.field, "value": value}


class DecisionIn(BaseModel):
    decision: str
    reason: str = Field(default="", max_length=2000)


def _decision(body: DecisionIn) -> str:
    if body.decision not in ("approved", "rejected"):
        _err(422, "تصمیم نامعتبر است", "bad_decision")
    if body.decision == "rejected" and not body.reason.strip():
        _err(422, "دلیل رد را بنویسید", "reason_required")
    return body.decision


def _require_reviewable(p: VendorProfile) -> None:
    if p.status not in ("submitted", "approved"):
        _err(409, "این درخواست در وضعیت قابل بررسی نیست", "bad_state")


@router.post("/admin/vendors/{vid}/sections/{section}")
def admin_section(vid: int, section: str, body: DecisionIn, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    p = _profile_or_404(db, vid)
    if section not in SECTIONS:
        _err(404, "بخش نامعتبر", "bad_section")
    if p.status != "submitted":
        _err(409, "فقط درخواست ارسال‌شده بخش‌به‌بخش بررسی می‌شود", "bad_state")
    d = _decision(body)
    r = _reviews(db, p).get(section)
    if r is None:
        r = VendorReviewItem(profile_id=p.id, section=section)
        db.add(r)
    r.status, r.reason, r.decided_by, r.decided_at = d, body.reason.strip(), int(payload["sub"]), _now()
    selling.audit(db, p.id, f"section_{d}", actor=payload, entity="section", diff={"section": section, "reason": r.reason})
    db.commit()
    return admin_onboarding(vid, db)


def _after_license_change(db: Session, p: VendorProfile) -> None:
    if p.status == "approved":
        selling.evaluate_block(db, p)
        selling.sync_catalog(db, p)


@router.post("/admin/documents/{did}/decision")
def admin_document(did: int, body: DecisionIn, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    doc = db.get(VendorDocument, did)
    if not doc:
        _err(404, "مدرک پیدا نشد", "not_found")
    p = _profile_or_404(db, doc.profile_id)
    _require_reviewable(p)
    d = _decision(body)
    doc.status, doc.reject_reason = d, body.reason.strip() if d == "rejected" else ""
    doc.reviewed_by, doc.reviewed_at = int(payload["sub"]), _now()
    selling.audit(db, p.id, f"document_{d}", actor=payload, entity="document", entity_id=doc.id, diff={"reason": doc.reject_reason})
    db.commit()
    return admin_onboarding(p.id, db)


@router.post("/admin/licenses/{lid}/decision")
def admin_license(lid: int, body: DecisionIn, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    lic = db.get(VendorLicense, lid)
    if not lic:
        _err(404, "مجوز پیدا نشد", "not_found")
    p = _profile_or_404(db, lic.profile_id)
    _require_reviewable(p)
    d = _decision(body)
    lic.status, lic.reject_reason = d, body.reason.strip() if d == "rejected" else ""
    lic.reviewed_by, lic.reviewed_at = int(payload["sub"]), _now()
    if d == "approved":
        lic.reminders_sent = ""
    selling.audit(db, p.id, f"license_{d}", actor=payload, entity="license", entity_id=lic.id,
                  diff={"type": lic.type, "reason": lic.reject_reason})
    _after_license_change(db, p)
    db.commit()
    return admin_onboarding(p.id, db)


class LicensePatch(BaseModel):
    number: str | None = Field(default=None, max_length=64)
    expires_at: date | None = None


@router.patch("/admin/licenses/{lid}")
def admin_patch_license(lid: int, body: LicensePatch, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    """Data correction by a super admin (e.g. a mistyped expiry date). Audit-logged."""
    lic = db.get(VendorLicense, lid)
    if not lic:
        _err(404, "مجوز پیدا نشد", "not_found")
    p = _profile_or_404(db, lic.profile_id)
    diff = {}
    if body.number is not None:
        diff["number"] = [lic.number, body.number]
        lic.number = body.number.strip()
    if body.expires_at is not None:
        diff["expires_at"] = [_iso(lic.expires_at), body.expires_at.isoformat()]
        lic.expires_at = body.expires_at
        lic.reminders_sent = ""
    selling.audit(db, p.id, "license_corrected", actor=payload, entity="license", entity_id=lic.id, diff=diff)
    _after_license_change(db, p)
    db.commit()
    return admin_onboarding(p.id, db)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


def _notify_status(p: VendorProfile, reason: str = "") -> None:
    selling.notify_vendor(p, "vendor_onboarding_status", {"status_fa": STATUS_FA.get(p.status, p.status), "reason": reason,
                                                          "panel_url": selling.panel_url("/onboarding")},
                          key=f"vendor_status:{p.id}:{p.status}:{p.review_round}:{int(_now().timestamp())}")


@router.post("/admin/vendors/{vid}/request-changes")
def admin_request_changes(vid: int, body: NoteIn, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    p = _profile_or_404(db, vid)
    if p.status != "submitted":
        _err(409, "فقط درخواست ارسال‌شده قابل بازگرداندن است", "bad_state")
    rejected = [SECTION_FA[s] for s, r in _reviews(db, p).items() if r.status == "rejected"]
    if not rejected and not _has_rejected_license_items(db, p):
        _err(422, "ابتدا بخش یا مدرکی را که باید اصلاح شود «رد» کنید و دلیلش را بنویسید", "nothing_rejected")
    p.status, p.admin_note = "needs_changes", body.note.strip()
    selling.audit(db, p.id, "changes_requested", actor=payload, diff={"sections": rejected, "note": p.admin_note})
    db.commit()
    _notify_status(p, p.admin_note or ("بخش‌ها: " + "، ".join(rejected)))
    return admin_onboarding(vid, db)


@router.post("/admin/vendors/{vid}/approve")
def admin_approve(vid: int, body: NoteIn | None = None, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    p = _profile_or_404(db, vid)
    if p.status != "submitted":
        _err(409, "فقط درخواست ارسال‌شده و کامل تأیید می‌شود", "bad_state")
    reviews = _reviews(db, p)
    bad = [SECTION_FA[s] for s, r in reviews.items() if r.status == "rejected"]
    if bad:
        _err(409, "این بخش‌ها رد شده‌اند؛ «درخواست اصلاح» بفرستید: " + "، ".join(bad), "sections_rejected")
    missing = _missing(db, p)
    if any(missing.values()):
        _err(409, "اطلاعات ناقص است", "incomplete")
    now, uid = _now(), int(payload["sub"])
    # Final approval accepts every item not explicitly rejected.
    for s in SECTIONS:
        r = reviews.get(s) or VendorReviewItem(profile_id=p.id, section=s)
        if r.id is None:
            db.add(r)
        if r.status != "approved":
            r.status, r.decided_by, r.decided_at = "approved", uid, now
    for lic in db.query(VendorLicense).filter(VendorLicense.profile_id == p.id, VendorLicense.status == "submitted"):
        lic.status, lic.reviewed_by, lic.reviewed_at = "approved", uid, now
    for d in db.query(VendorDocument).filter(VendorDocument.profile_id == p.id, VendorDocument.status == "submitted"):
        d.status, d.reviewed_by, d.reviewed_at = "approved", uid, now
    db.flush()
    lacking = selling.missing_required(db, p)
    if lacking:
        db.rollback()
        _err(409, "مجوز الزامی معتبر وجود ندارد: " + "، ".join(selling.license_label(t) for t in lacking), "license_missing")
    p.catalog_vendor_id = _catalog_sync(p, "active")
    core.auth("POST", f"/internal/users/{p.user_id}/role", json={"role": "vendor"})
    p.status, p.selling_blocked_reason, p.catalog_status = "approved", "", "active"
    p.approved_at = p.approved_at or now
    if body and body.note:
        p.admin_note = body.note.strip()
    p.logo_synced = False
    push_logo(db, p)
    selling.audit(db, p.id, "approved", actor=payload, diff={"catalog_vendor_id": p.catalog_vendor_id})
    db.commit()
    _notify_status(p)
    return admin_onboarding(vid, db)


@router.post("/admin/vendors/{vid}/reject")
def admin_reject(vid: int, body: NoteIn, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    p = _profile_or_404(db, vid)
    if p.status not in ("submitted", "needs_changes"):
        _err(409, "فقط درخواست در حال بررسی رد می‌شود", "bad_state")
    if not body.note.strip():
        _err(422, "دلیل رد را بنویسید", "reason_required")
    p.status, p.admin_note = "rejected", body.note.strip()
    selling.audit(db, p.id, "rejected", actor=payload, diff={"note": p.admin_note})
    db.commit()
    _notify_status(p, p.admin_note)
    return admin_onboarding(vid, db)


@router.post("/admin/vendors/{vid}/suspend")
def admin_suspend(vid: int, body: NoteIn | None = None, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    p = _profile_or_404(db, vid)
    if p.status != "approved":
        _err(409, "فقط فروشنده تأییدشده تعلیق می‌شود", "bad_state")
    if p.catalog_vendor_id:
        core.catalog("PATCH", f"/internal/vendors/{p.catalog_vendor_id}", json={"status": "suspended"})
        p.catalog_status = "suspended"
    core.auth("POST", f"/internal/users/{p.user_id}/role", json={"role": "customer"})
    p.status = "suspended"
    p.admin_note = (body.note.strip() if body else "") or p.admin_note
    selling.audit(db, p.id, "suspended", actor=payload, diff={"note": p.admin_note})
    db.commit()
    _notify_status(p, p.admin_note)
    return admin_onboarding(vid, db)


@router.post("/admin/vendors/{vid}/reactivate")
def admin_reactivate(vid: int, payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    p = _profile_or_404(db, vid)
    if p.status != "suspended":
        _err(409, "این فروشنده تعلیق نیست", "bad_state")
    p.status = "approved"
    selling.evaluate_block(db, p)
    p.catalog_vendor_id = _catalog_sync(p, selling.desired_catalog_status(p))
    p.catalog_status = selling.desired_catalog_status(p)
    core.auth("POST", f"/internal/users/{p.user_id}/role", json={"role": "vendor"})
    push_logo(db, p)
    selling.audit(db, p.id, "reactivated", actor=payload)
    db.commit()
    _notify_status(p)
    return admin_onboarding(vid, db)


@router.post("/admin/maintenance/license-sweep")
def admin_sweep(payload: dict = Depends(require_admin), db: Session = Depends(get_db)):
    """Run the daily licence job now (reminders, expiry blocks, catalog reconcile)."""
    return selling.sweep(db)

