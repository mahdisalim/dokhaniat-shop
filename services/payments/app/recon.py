"""Phase 3a: daily reconciliation — verified gateway payments vs orders marked paid.

For a business day (``RECON_TIMEZONE``, dev default Asia/Tehran) it lists:
- payment_without_order: a payment verified that day whose order is not marked paid
- order_without_payment: an order marked paid that day without a verified payment
- amount_mismatch: verified amount differs from the order total
- duplicates: more than one successful payment for one order
- needs_refund: payments captured for an expired / cancelled / already paid order
The run is stored (one row per day, re-run overwrites) and shown in the admin; problems also raise
an admin alert. A background loop (single runner via a Postgres advisory lock) runs yesterday once.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import date, datetime, time, timedelta, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.internal_auth import internal_headers
from app.models import Payment, ReconciliationRun

log = logging.getLogger("payments.recon")
PAID_LIKE = ("paid", "paid_order_sync_failed", "paid_club_sync_failed", "paid_wallet_sync_failed",
             "paid_needs_refund", "amount_mismatch", "wallet_order_sync_pending")
LOCK_KEY = 730301


def tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(settings.recon_timezone)
    except Exception:
        return timezone(timedelta(hours=3, minutes=30)) if settings.recon_timezone == "Asia/Tehran" else timezone.utc


def day_bounds(day: date) -> tuple[datetime, datetime]:
    a = datetime.combine(day, time.min, tzinfo=tz()).astimezone(timezone.utc)
    return a, a + timedelta(days=1)


def fetch_paid_orders(a: datetime, b: datetime) -> list[dict]:
    with httpx.Client(timeout=20.0) as client:
        r = client.get(f"{settings.orders_service_url}/internal/payments-recon", headers=internal_headers(),
                       params={"date_from": a.isoformat(), "date_to": b.isoformat()})
    if r.status_code != 200:
        raise RuntimeError(f"orders recon HTTP {r.status_code}")
    return (r.json() or {}).get("orders") or []


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def retry_pending_club_payments(db: Session) -> int:
    """Retry club activation after a gateway confirmed payment but club was unavailable."""
    base = (settings.club_service_url or "").strip().rstrip("/")
    if not base:
        return 0
    rows = db.query(Payment).filter(Payment.purpose.in_(("club_subscription", "vendor_plan")),
                                    Payment.status == "paid_club_sync_failed").all()
    recovered = 0
    for payment in rows:
        if payment.verified_at is None:
            log.error("club payment %s has no verified_at; activation retry skipped", payment.id)
            continue
        resource = "vendor-purchases" if payment.purpose == "vendor_plan" else "purchases"
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(f"{base}/internal/club/{resource}/{int(payment.subject_id)}/mark-paid",
                                       headers=internal_headers(),
                                       json={"verified_at": _aware(payment.verified_at).isoformat()})
        except Exception:
            log.warning("club payment activation retry failed for payment %s", payment.id)
            continue
        if response.status_code == 200:
            payment.status = "paid"
            payment.note = ""
            db.commit()
            recovered += 1
        elif response.status_code == 409:
            payment.status = "paid_needs_refund"
            payment.note = "club purchase no longer payable"
            db.commit()
            try:
                from app.main import _alert
                _alert("پرداخت باشگاه نیازمند بازپرداخت", f"پرداخت #{payment.id} برای خرید #{payment.subject_id} نیازمند بررسی است.", str(payment.id))
            except Exception:
                log.exception("could not alert about club payment %s", payment.id)
    return recovered


def retry_pending_wallet_deposits(db: Session) -> int:
    """Retry already verified seller deposits without revisiting gateway verification."""
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base:
        return 0
    rows = db.query(Payment).filter(Payment.purpose == "vendor_deposit",
                                    Payment.status == "paid_wallet_sync_failed").all()
    recovered = 0
    for payment in rows:
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(
                    f"{base}/internal/holders/vendor/{int(payment.subject_id)}/deposits",
                    headers=internal_headers(),
                    json={"payment_id": int(payment.id), "amount_toman": int(payment.amount_toman)},
                )
        except Exception:
            log.warning("wallet deposit retry failed for payment %s", payment.id)
            continue
        if response.status_code == 200:
            payment.status = "paid"
            payment.note = ""
            db.commit()
            recovered += 1
    return recovered


def retry_pending_customer_topups(db: Session) -> int:
    """Retry already verified customer wallet credits without revisiting gateway verification."""
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base:
        return 0
    rows = db.query(Payment).filter(Payment.purpose == "wallet_topup",
                                    Payment.status == "paid_wallet_sync_failed").all()
    recovered = 0
    for payment in rows:
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(
                    f"{base}/internal/holders/customer/{int(payment.user_id)}/topups",
                    headers=internal_headers(),
                    json={"payment_id": int(payment.id),
                          "amount_toman": int(payment.verified_amount_toman or payment.amount_toman)},
                )
        except Exception:
            log.warning("wallet customer topup retry failed for payment %s", payment.id)
            continue
        if response.status_code == 200:
            payment.status = "paid"
            payment.note = ""
            db.commit()
            from app.main import _ensure_wallet_topup_notification
            _ensure_wallet_topup_notification(payment, db)
            recovered += 1
    return recovered


def retry_pending_customer_topup_notifications(db: Session) -> int:
    """Retry notices independently after the wallet credit is already recorded."""
    from app.main import WALLET_TOPUP_NOTIFICATION_PENDING, _notify_wallet_topup

    rows = db.query(Payment).filter(Payment.purpose == "wallet_topup", Payment.status == "paid",
                                    Payment.note == WALLET_TOPUP_NOTIFICATION_PENDING).all()
    sent = 0
    for payment in rows:
        if _notify_wallet_topup(payment):
            payment.note = ""
            db.commit()
            sent += 1
    return sent


def retry_pending_wallet_order_payments(db: Session) -> int:
    """Resolve ambiguous wallet-order holds from the authoritative Orders state."""
    if not (settings.feature_wallet and settings.feature_wallet_pay_orders):
        return 0
    from fastapi import HTTPException
    from app.main import WALLET_ORDER_PENDING, _payable, _release_wallet_order, _wallet_mark_paid

    rows = (db.query(Payment).filter(Payment.purpose == "order", Payment.gateway_code == "wallet",
                                     Payment.status == WALLET_ORDER_PENDING)
            .order_by(Payment.id.asc()).limit(200).all())
    recovered = 0
    for payment in rows:
        try:
            target = _payable(int(payment.order_id))
            if target is None:
                if _release_wallet_order(payment):
                    payment.status = "failed"
                    payment.note = "order missing; wallet hold released"
                    db.commit()
                continue
            previous = payment.status
            _wallet_mark_paid(payment, db, target)
            if payment.status == "paid" and previous != "paid":
                recovered += 1
        except HTTPException:
            db.rollback()
        except Exception:
            db.rollback()
            log.exception("wallet order payment retry failed for payment %s", payment.id)
    return recovered


def reconcile(db: Session, day: date, run_by: str = "system") -> ReconciliationRun:
    a, b = day_bounds(day)
    orders = {int(o["id"]): o for o in fetch_paid_orders(a, b)}
    pays = [p for p in db.query(Payment).filter(Payment.status.in_(PAID_LIKE)).all()
            if p.verified_at is not None and a <= _aware(p.verified_at) < b]
    order_pays = [p for p in pays if p.purpose == "order"]
    club_pays = [p for p in pays if p.purpose in ("club_subscription", "vendor_plan")]
    vendor_deposits = [p for p in pays if p.purpose == "vendor_deposit"]
    wallet_topups = [p for p in pays if p.purpose == "wallet_topup"]
    other_pays = [p for p in pays if p.purpose not in ("order", "club_subscription", "vendor_plan", "vendor_deposit", "wallet_topup")]
    by_order: dict[int, list[Payment]] = {}
    for p in order_pays:
        by_order.setdefault(int(p.order_id), []).append(p)
    out = {"day": day.isoformat(), "timezone": settings.recon_timezone, "payments": len(pays), "orders": len(orders),
           "payments_toman": sum(int(p.verified_amount_toman or p.amount_toman or 0) for p in order_pays if p.status == "paid"),
           "orders_toman": sum(int(o.get("total_toman") or 0) for o in orders.values()),
           "club_payments": [{"payment_id": p.id, "purpose": p.purpose, "subject_id": p.subject_id,
                              "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman or 0)}
                             for p in club_pays],
           "club_payments_attention": [{"payment_id": p.id, "purpose": p.purpose, "subject_id": p.subject_id,
                                        "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman or 0)}
                                       for p in club_pays if p.status != "paid"],
           "vendor_deposits": [{"payment_id": p.id, "purpose": p.purpose, "subject_id": p.subject_id,
                                "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman or 0)}
                               for p in vendor_deposits],
           "vendor_deposits_attention": [{"payment_id": p.id, "purpose": p.purpose, "subject_id": p.subject_id,
                                          "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman or 0)}
                                         for p in vendor_deposits if p.status != "paid"],
           "other_non_order_payments": [{"payment_id": p.id, "purpose": p.purpose, "subject_id": p.subject_id,
                                         "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman or 0)}
                                        for p in other_pays],
           "wallet_topups": [{"payment_id": p.id, "purpose": p.purpose, "customer_id": p.user_id,
                              "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman)}
                             for p in wallet_topups],
           "wallet_topups_attention": [{"payment_id": p.id, "purpose": p.purpose, "customer_id": p.user_id,
                                        "status": p.status, "amount_toman": int(p.verified_amount_toman or p.amount_toman)}
                                       for p in wallet_topups if p.status != "paid"],
           "wallet_order_payments_attention": [], "payment_without_order": [], "order_without_payment": [],
           "amount_mismatch": [], "duplicates": [], "needs_refund": []}
    for oid, ps in by_order.items():
        good = [p for p in ps if p.status in ("paid", "paid_order_sync_failed", "wallet_order_sync_pending")]
        if len(good) > 1 or (good and any(p.status == "paid_needs_refund" for p in ps)):
            out["duplicates"].append({"order_id": oid, "payment_ids": [p.id for p in ps]})
        for p in ps:
            if p.status == "wallet_order_sync_pending":
                out["wallet_order_payments_attention"].append({
                    "payment_id": p.id, "order_id": p.order_id,
                    "amount_toman": int(p.amount_toman), "note": p.note or "",
                })
            if p.status == "paid_needs_refund":
                out["needs_refund"].append({"payment_id": p.id, "order_id": oid, "amount_toman": int(p.amount_toman), "note": p.note or ""})
            elif p.status == "amount_mismatch":
                out["amount_mismatch"].append({"payment_id": p.id, "order_id": oid, "expected": int(p.amount_toman), "verified": p.verified_amount_toman})
        if good and oid not in orders:
            out["payment_without_order"].append({"order_id": oid, "payment_ids": [p.id for p in good]})
        o = orders.get(oid)
        if o and good and int(o.get("total_toman") or 0) != int(good[0].verified_amount_toman or good[0].amount_toman):
            out["amount_mismatch"].append({"payment_id": good[0].id, "order_id": oid, "expected": int(o.get("total_toman") or 0),
                                           "verified": good[0].verified_amount_toman})
    for oid in orders:
        if oid not in by_order and not db.query(Payment.id).filter(Payment.order_id == oid, Payment.purpose == "order",
                Payment.status.in_(("paid", "paid_order_sync_failed"))).first():
            out["order_without_payment"].append({"order_id": oid, "total_toman": int(orders[oid].get("total_toman") or 0)})
    problems = sum(len(out[k]) for k in ("payment_without_order", "order_without_payment", "amount_mismatch", "duplicates", "needs_refund", "club_payments_attention", "vendor_deposits_attention", "wallet_topups_attention", "wallet_order_payments_attention"))
    out["problems"] = problems
    run = db.query(ReconciliationRun).filter(ReconciliationRun.day == day).first()
    if not run:
        run = ReconciliationRun(day=day)
        db.add(run)
    run.ok = problems == 0
    run.summary_json = json.dumps(out, ensure_ascii=False)
    run.run_by = run_by[:64]
    db.commit()
    db.refresh(run)
    if problems:
        try:
            with httpx.Client(timeout=5.0) as client:
                client.post(f"{settings.orders_service_url}/internal/admin-alert", headers=internal_headers(),
                            json={"kind": "payment_recon", "title": "مغایرت در تطبیق روزانهٔ پرداخت‌ها",
                                  "body": f"{problems} مورد برای روز {day.isoformat()}", "entity_type": "payment", "entity_id": f"recon:{day.isoformat()}",
                                  "dedupe_minutes": 1440})
        except Exception:
            pass
    return run


def run_out(r: ReconciliationRun) -> dict:
    try:
        s = json.loads(r.summary_json or "{}")
    except ValueError:
        s = {}
    return {"id": r.id, "day": r.day.isoformat(), "ok": bool(r.ok), "run_by": r.run_by,
            "updated_at": (r.updated_at or r.created_at).isoformat() if (r.updated_at or r.created_at) else None, "summary": s}


# ---------------------------------------------------------------- background (one runner)
_stop = threading.Event()


def _tick() -> None:
    from app.db import SessionLocal, engine
    try:
        with engine.connect() as lock_conn:
            pg = engine.dialect.name == "postgresql"
            if pg and not lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
                return
            db = SessionLocal()
            try:
                retried = retry_pending_club_payments(db)
                if retried:
                    log.info("recovered %s club payments", retried)
                retried_wallet = retry_pending_wallet_deposits(db)
                if retried_wallet:
                    log.info("recovered %s wallet deposits", retried_wallet)
                retried_topups = retry_pending_customer_topups(db)
                if retried_topups:
                    log.info("recovered %s customer wallet topups", retried_topups)
                notified_topups = retry_pending_customer_topup_notifications(db)
                if notified_topups:
                    log.info("sent %s pending customer wallet topup notifications", notified_topups)
                wallet_orders = retry_pending_wallet_order_payments(db)
                if wallet_orders:
                    log.info("recovered %s wallet order payments", wallet_orders)
                yesterday = datetime.now(tz()).date() - timedelta(days=1)
                if not db.query(ReconciliationRun.id).filter(ReconciliationRun.day == yesterday).first():
                    reconcile(db, yesterday)
                    log.info("reconciliation done for %s", yesterday)
            finally:
                db.close()
                if pg:
                    lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    except Exception:
        log.exception("reconciliation tick failed")


def loop() -> None:
    if _stop.wait(60):
        return
    while True:
        _tick()
        if _stop.wait(max(60, int(settings.recon_check_interval_sec))):
            return


def start() -> None:
    if settings.recon_auto:
        threading.Thread(target=loop, name="payments-recon", daemon=True).start()


def stop() -> None:
    _stop.set()
