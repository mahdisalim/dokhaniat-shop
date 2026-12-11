"""Selling gate (Phase 2a): who may sell, licence expiry, reminders and catalog reconcile.

A vendor sells only when its profile is ``approved`` AND it has no ``selling_blocked_reason``
(today: a mandatory licence expired). The catalog vendor status mirrors that (``active`` /
``suspended``); the catalog already hides offers of non-active vendors, so the storefront and the
checkout stop selling them. The platform vendor exists only in the catalog and is never touched.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app import core, kyc
from app.config import settings
from app.models import VendorAuditLog, VendorLicense, VendorProfile

log = logging.getLogger("vendor.selling")
_TEHRAN = ZoneInfo("Asia/Tehran")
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
    """In-app always; SMS to the store mobile; email only if enabled + verified + opted in (app.notify)."""
    from app import notify
    notify.dispatch(p, event, data, key)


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


def sync_wallet_debt(db: Session, p: VendorProfile, now: datetime | None = None) -> dict[str, int]:
    """Mirror configured Wallet product visibility and send due debt reminders."""
    if not p.catalog_vendor_id:
        return {"hidden": 0, "reminders": 0, "failed": 0}
    if not (settings.feature_wallet and settings.feature_wallet_vendor):
        code, _ = core.request(
            "PATCH", settings.catalog_service_url,
            f"/internal/vendors/{p.catalog_vendor_id}", json={"wallet_hidden": False},
        )
        if code != 200:
            log.warning("catalog wallet visibility reset failed for profile %s: http %s", p.id, code)
            return {"hidden": 0, "reminders": 0, "failed": 1}
        return {"hidden": 0, "reminders": 0, "failed": 0}

    code, data = core.request(
        "GET", settings.wallet_service_url,
        f"/internal/holders/vendor/{p.catalog_vendor_id}/debt-status",
    )
    debt = data.get("debt_toman") if isinstance(data, dict) else None
    reminder_days = data.get("reminder_days") if isinstance(data, dict) else None
    hide_products = data.get("hide_products") if isinstance(data, dict) else None
    if (code != 200 or not isinstance(debt, int) or isinstance(debt, bool) or debt < 0
            or not isinstance(hide_products, bool)
            or (reminder_days is not None and (not isinstance(reminder_days, int)
                                                or isinstance(reminder_days, bool) or reminder_days <= 0))):
        log.warning("wallet debt status unavailable for profile %s: http %s", p.id, code)
        return {"hidden": 0, "reminders": 0, "failed": 1}

    catalog_code, _ = core.request(
        "PATCH", settings.catalog_service_url,
        f"/internal/vendors/{p.catalog_vendor_id}", json={"wallet_hidden": hide_products},
    )
    failed = int(catalog_code != 200)
    if failed:
        log.warning("catalog wallet visibility sync failed for profile %s: http %s", p.id, catalog_code)

    now = now or datetime.now(_TEHRAN)
    if now.tzinfo is None:
        raise ValueError("wallet debt reminder time must be timezone-aware")
    tehran_now = now.astimezone(_TEHRAN)
    reminders = 0
    if debt > 0 and isinstance(reminder_days, int) and not isinstance(reminder_days, bool) and reminder_days > 0 \
            and 8 <= tehran_now.hour < 24:
        last = p.wallet_debt_reminder_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        due = last is None or tehran_now.astimezone(timezone.utc) - last >= timedelta(days=reminder_days)
        if due:
            p.wallet_debt_reminder_at = tehran_now.astimezone(timezone.utc)
            notify_vendor(
                p,
                "vendor_wallet_debt_reminder",
                {"shop_name_vendor": p.shop_name_fa, "debt_toman": str(debt), "panel_url": panel_url("/finance")},
                key=f"vendor_wallet_debt:{p.id}:{tehran_now.date().isoformat()}",
            )
            reminders = 1
    return {"hidden": int(hide_products and catalog_code == 200), "reminders": reminders, "failed": failed}


def sweep(db: Session, today: date | None = None) -> dict:
    """Daily job: reminders, licence blocks, catalog reconcile. Safe to run any time."""
    out = {"blocked": 0, "unblocked": 0, "reminders": 0, "synced": 0, "sync_failed": 0,
           "wallet_hidden": 0, "wallet_reminders": 0, "wallet_sync_failed": 0}
    for p in db.query(VendorProfile).all():
        if p.status == "approved":
            out["reminders"] += send_reminders(db, p, today)
            if evaluate_block(db, p, today):
                out["blocked" if p.selling_blocked_reason else "unblocked"] += 1
            wallet = sync_wallet_debt(db, p)
            out["wallet_hidden"] += wallet["hidden"]
            out["wallet_reminders"] += wallet["reminders"]
            out["wallet_sync_failed"] += wallet["failed"]
        if p.catalog_vendor_id and p.catalog_status != desired_catalog_status(p):
            if sync_catalog(db, p):
                out["synced"] += 1
            else:
                out["sync_failed"] += 1
        db.commit()
    return out
