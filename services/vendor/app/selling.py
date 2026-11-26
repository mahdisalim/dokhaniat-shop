"""Selling gate (Phase 2a): who may sell, licence expiry, reminders and catalog reconcile.

A vendor sells only when its profile is ``approved`` AND it has no ``selling_blocked_reason``
(today: a mandatory licence expired). The catalog vendor status mirrors that (``active`` /
``suspended``); the catalog already hides offers of non-active vendors, so the storefront and the
checkout stop selling them. The platform vendor exists only in the catalog and is never touched.
"""
from __future__ import annotations

import json
import logging
from datetime import date

from sqlalchemy.orm import Session

from app import core, kyc
from app.config import settings
from app.models import VendorAuditLog, VendorLicense, VendorProfile

log = logging.getLogger("vendor.selling")
BLOCK_FA = {"license_expired": "مجوز الزامی منقضی شده است؛ تا تأیید مجوز جدید، فروش متوقف است"}


def audit(db: Session, profile_id: int, action: str, *, actor: dict | None = None, entity: str = "profile",
          entity_id: int | None = None, diff: dict | None = None) -> None:
    uid = None
    role = "system"
    if actor:
        try:
            uid = int(actor.get("sub"))
        except (TypeError, ValueError):
            uid = None
        role = str(actor.get("role") or "")[:32]
    db.add(VendorAuditLog(profile_id=profile_id, actor_user_id=uid, actor_role=role, action=action[:64],
                          entity=entity[:32], entity_id=entity_id, diff_json=json.dumps(diff or {}, ensure_ascii=False)))


def panel_url(path: str = "/onboarding") -> str:
    return f"{settings.vendor_panel_url.rstrip('/')}{path}"


def notify_vendor(p: VendorProfile, event: str, data: dict, key: str) -> None:
    to = []
    if p.email:
        to.append({"channel": "email", "address": p.email})
    if p.phone:
        to.append({"channel": "sms", "address": p.phone})
    if to:
        core.notify({"event": event, "idempotency_key": key, "to": to,
                     "data": {"shop_name_vendor": p.shop_name_fa, **data}})


def license_label(key: str) -> str:
    return next((t["label_fa"] for t in kyc.license_types() if t["key"] == key), key)


def valid_licenses(db: Session, p: VendorProfile, today: date | None = None) -> dict[str, VendorLicense]:
    """Best approved, unexpired licence per type."""
    today = today or kyc.today()
    db.flush()  # sessions run with autoflush off: make pending licence changes visible to the query
    out: dict[str, VendorLicense] = {}
    rows = db.query(VendorLicense).filter(VendorLicense.profile_id == p.id, VendorLicense.status == "approved").all()
    for lic in rows:
        if lic.expires_at and lic.expires_at >= today:
            cur = out.get(lic.type)
            if cur is None or lic.expires_at > cur.expires_at:
                out[lic.type] = lic
    return out


def missing_required(db: Session, p: VendorProfile, today: date | None = None) -> list[str]:
    have = valid_licenses(db, p, today)
    return [t for t in kyc.required_license_types() if t not in have]


def can_sell(p: VendorProfile) -> bool:
    return p.status == "approved" and not p.selling_blocked_reason and bool(p.catalog_vendor_id)


def desired_catalog_status(p: VendorProfile) -> str:
    return "active" if p.status == "approved" and not p.selling_blocked_reason else "suspended"


def sync_catalog(db: Session, p: VendorProfile, *, force: bool = False) -> bool:
    """Push the selling state to the catalog (idempotent; the worker retries what failed)."""
    if not p.catalog_vendor_id:
        return True
    want = desired_catalog_status(p)
    if not force and p.catalog_status == want:
        return True
    code, _ = core.request("PATCH", settings.catalog_service_url, f"/internal/vendors/{p.catalog_vendor_id}", json={"status": want})
    if code != 200:
        log.warning("catalog status sync failed for profile %s: http %s", p.id, code)
        return False
    if want == "suspended" and p.status != "approved":
        # demoted / not approved: the panel works off our own records, the role is only informative
        core.request("POST", settings.auth_service_url, f"/internal/users/{p.user_id}/role", json={"role": "customer"})
    p.catalog_status = want
    return True


def evaluate_block(db: Session, p: VendorProfile, today: date | None = None) -> bool:
    """Set / clear the licence block of an approved vendor. Returns True when it changed."""
    if p.status != "approved":
        return False
    reason = "license_expired" if missing_required(db, p, today) else ""
    if reason == (p.selling_blocked_reason or ""):
        return False
    before = p.selling_blocked_reason
    p.selling_blocked_reason = reason
    audit(db, p.id, "selling_blocked" if reason else "selling_unblocked", diff={"from": before, "to": reason})
    if reason:
        notify_vendor(p, "vendor_onboarding_status", {"status_fa": "فروش متوقف شد", "reason": BLOCK_FA[reason],
                                                      "panel_url": panel_url("/onboarding?step=licenses")},
                      key=f"vendor_block:{p.id}:{kyc.today().isoformat()}")
    return True


def send_reminders(db: Session, p: VendorProfile, today: date | None = None) -> int:
    today = today or kyc.today()
    sent = 0
    days = kyc.reminder_days()
    for lic in db.query(VendorLicense).filter(VendorLicense.profile_id == p.id, VendorLicense.status == "approved").all():
        done = set(filter(None, (lic.reminders_sent or "").split(",")))
        left = (lic.expires_at - today).days
        if left < 0:
            if "expired" not in done:
                notify_vendor(p, "vendor_license_expired", {"license_fa": license_label(lic.type),
                                                            "expires_at": lic.expires_at.isoformat(),
                                                            "panel_url": panel_url("/onboarding?step=licenses")},
                              key=f"vendor_license_expired:{lic.id}")
                done.add("expired")
                sent += 1
        else:
            crossed = [d for d in days if left <= d and str(d) not in done]
            if crossed:
                notify_vendor(p, "vendor_license_expiring", {"license_fa": license_label(lic.type),
                                                             "expires_at": lic.expires_at.isoformat(), "days_left": str(left),
                                                             "panel_url": panel_url("/onboarding?step=licenses")},
                              key=f"vendor_license_expiring:{lic.id}:{min(crossed)}")
                done.update(str(d) for d in days if d >= left)
                sent += 1
        lic.reminders_sent = ",".join(sorted(done))[:64]
    return sent


def sweep(db: Session, today: date | None = None) -> dict:
    """Daily job: reminders, licence blocks, catalog reconcile. Safe to run any time."""
    out = {"blocked": 0, "unblocked": 0, "reminders": 0, "synced": 0, "sync_failed": 0}
    for p in db.query(VendorProfile).all():
        if p.status == "approved":
            out["reminders"] += send_reminders(db, p, today)
            if evaluate_block(db, p, today):
                out["blocked" if p.selling_blocked_reason else "unblocked"] += 1
        if p.catalog_vendor_id and p.catalog_status != desired_catalog_status(p):
            if sync_catalog(db, p):
                out["synced"] += 1
            else:
                out["sync_failed"] += 1
        db.commit()
    return out
