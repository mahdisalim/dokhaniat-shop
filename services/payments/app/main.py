import os as _os
from app.roles import is_super_admin
from app.cors import cors_kwargs
from app.internal_auth import install as install_internal_guard
from app.api_docs import docs_kwargs
import json
import hashlib
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import Gateway, Payment
from app.schemas import GatewayOut, StartPaymentIn, StartPaymentOut, PaymentOut, GatewayToggle, WalletOrderPayIn
from app.security import get_auth_payload, require_admin
from app.gateways import get_gateway
from app.config import settings
from app.internal_auth import internal_headers

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    from app import recon, ledger
    recon.start()  # Phase 3a: daily reconciliation (single runner, advisory lock)
    ledger.start()  # Phase 3b: seller ledger from the orders settlement feed (single runner)
    yield
    ledger.stop()
    recon.stop()


app = FastAPI(title=f"{_os.environ.get('BRAND_NAME', 'Marketplace')} Payments Service", version="0.1.0", lifespan=lifespan, **docs_kwargs())
install_internal_guard(app)
from app.finance import router as finance_router  # noqa: E402  (Phase 3b)
app.include_router(finance_router)
from app.ledger_export import router as ledger_export_router  # noqa: E402
app.include_router(ledger_export_router)
app.add_middleware(CORSMiddleware, **cors_kwargs())


@app.middleware("http")
async def wallet_payout_cutover(request: Request, call_next):
    path = request.url.path
    wallet_payouts_enabled = settings.feature_wallet and settings.feature_wallet_vendor
    old_payout_write = request.method == "POST" and (
        path == "/admin/payouts"
        or path.startswith("/admin/payouts/") and (path.endswith("/cancel") or "/items/" in path and path.endswith("/paid"))
    )
    if wallet_payouts_enabled and old_payout_write:
        return JSONResponse({"detail": {
            "code": "wallet_payouts_only",
            "message_fa": "واریزها از بخش کیف پول انجام می‌شود.",
        }}, status_code=409)
    return await call_next(request)

@app.get("/health")
def health():
    return {"status": "ok", "service": "payments"}

@app.get("/gateways", response_model=list[GatewayOut])
def list_gateways(db: Session = Depends(get_db)):
    return db.query(Gateway).filter(Gateway.is_enabled.is_(True)).all()

@app.get("/admin/gateways", response_model=list[GatewayOut])
def admin_gateways(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return db.query(Gateway).all()

@app.patch("/admin/gateways/{code}", response_model=GatewayOut)
def toggle_gateway(code: str, body: GatewayToggle, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    gw = db.query(Gateway).filter(Gateway.code == code).first()
    if not gw:
        raise HTTPException(404)
    gw.is_enabled = body.is_enabled
    db.commit()
    db.refresh(gw)
    return gw

# ---------------------------------------------------------------- Phase 3a: hardened payment flow
PAID_LIKE = ("paid", "paid_order_sync_failed", "paid_club_sync_failed", "paid_wallet_sync_failed", "paid_needs_refund")
PAYMENT_REALM_BY_PURPOSE = {
    "order": "customer",
    "club_subscription": "customer",
    "wallet_topup": "customer",
    "vendor_deposit": "seller",
    "vendor_plan": "seller",
}
PAYMENT_ROLE_BY_REALM = {"customer": "customer", "seller": "vendor"}
NOT_PAYABLE_FA = {
    "paid": "این سفارش قبلاً پرداخت شده است.",
    "expired": "مهلت پرداخت این سفارش تمام شده است؛ سفارش را دوباره ثبت کنید.",
    "not_pending": "این سفارش دیگر قابل پرداخت نیست.",
}


def _fa_err(code: int, c: str, msg: str):
    raise HTTPException(code, detail={"code": c, "message_fa": msg})


def _require_payment_owner(payload: dict, purpose: str) -> str:
    """Only the realm that owns a purchase flow may initiate its payment."""
    expected_realm = PAYMENT_REALM_BY_PURPOSE[purpose]
    expected_role = PAYMENT_ROLE_BY_REALM[expected_realm]
    actual_realm = payload.get("realm")
    if not actual_realm:  # compatibility for legacy unit tokens; production Compose is strict
        actual_realm = "seller" if payload.get("role") == "vendor" else "customer" if payload.get("role") == "customer" else None
    if actual_realm != expected_realm or payload.get("role") != expected_role:
        raise HTTPException(403, detail={"code": "payment_realm_mismatch"})
    return expected_realm


def _payable(order_id: int) -> dict | None:
    with httpx.Client(timeout=10.0) as client:
        r = client.get(f"{settings.orders_service_url}/internal/orders/{int(order_id)}/payable", headers=internal_headers())
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        _fa_err(502, "orders_unavailable", "ارتباط با سرویس سفارش برقرار نشد؛ دوباره تلاش کنید.")
    return r.json()


def _club_purchase_payable(purchase_id: int, purpose: str = "club_subscription") -> dict:
    base = settings.club_service_url.strip().rstrip("/")
    if not base:
        _fa_err(400, "club_payments_disabled", "پرداخت اشتراک در حال حاضر فعال نیست.")
    with httpx.Client(timeout=10.0) as client:
        resource = "vendor-purchases" if purpose == "vendor_plan" else "purchases"
        r = client.get(f"{base}/internal/club/{resource}/{int(purchase_id)}/payable", headers=internal_headers())
    if r.status_code == 404:
        return {"payable": False, "reason": "not_found"}
    if r.status_code != 200:
        _fa_err(502, "club_unavailable", "ارتباط با سرویس باشگاه برقرار نشد؛ دوباره تلاش کنید.")
    return r.json()


def _vendor_deposit_payable(vendor_id: int, user_id: int) -> dict:
    """Authorize a seller deposit against the vendor service's profile ownership record."""
    base = (settings.vendor_service_url or "").strip().rstrip("/")
    if not base:
        _fa_err(503, "vendor_deposits_disabled", "واریز فروشنده فعلاً در دسترس نیست.")
    try:
        with httpx.Client(timeout=10.0) as client:
            r = client.get(f"{base}/internal/vendors/{int(vendor_id)}/deposit-payable",
                           headers=internal_headers(), params={"user_id": int(user_id)})
    except Exception:
        _fa_err(502, "vendor_unavailable", "ارتباط با سرویس فروشندگان برقرار نشد؛ دوباره تلاش کنید.")
    if r.status_code == 404:
        return {"payable": False, "reason": "not_found"}
    if r.status_code != 200:
        _fa_err(502, "vendor_unavailable", "اطلاعات فروشگاه برای واریز در دسترس نیست.")
    return r.json()


def _payment_back(payment: Payment, kind: str, extra: str = "") -> RedirectResponse:
    if payment.purpose == "vendor_deposit":
        status = "paid" if kind == "paid" else "failed"
        suffix = f"&{extra}" if extra else ""
        base = settings.vendor_panel_url.strip().rstrip("/") or settings.public_base_url.rstrip("/")
        return RedirectResponse(f"{base}/finance?deposit={status}{suffix}", status_code=302)
    if payment.purpose in ("club_subscription", "vendor_plan"):
        status = "paid" if kind == "paid" else "failed"
        suffix = f"&{extra}" if extra else ""
        if payment.purpose == "vendor_plan":
            base = settings.vendor_panel_url.strip().rstrip("/") or settings.public_base_url.rstrip("/")
            destination = f"{base}/club"
        else:
            destination = f"{settings.public_base_url.rstrip('/')}/club"
        return RedirectResponse(f"{destination}?{status}={payment.subject_id}{suffix}", status_code=302)
    if payment.purpose == "wallet_topup":
        status = "paid" if kind == "paid" else "failed"
        suffix = f"&{extra}" if extra else ""
        return RedirectResponse(f"{settings.public_base_url.rstrip('/')}/account/wallet?topup={status}{suffix}", status_code=302)
    return _back(kind, payment.order_id, extra)


def _alert(title: str, body: str, entity_id: str) -> None:
    try:
        with httpx.Client(timeout=5.0) as client:
            client.post(f"{settings.orders_service_url}/internal/admin-alert", headers=internal_headers(),
                        json={"kind": "payment_issue", "title": title, "body": body, "entity_type": "payment", "entity_id": entity_id})
    except Exception:  # alerts are best effort; the payment row keeps the state
        pass


WALLET_TOPUP_NOTIFICATION_PENDING = "wallet_topup_notification_pending"


def _lock_wallet_topup_user(db: Session, user_id: int) -> None:
    """Serialize customer top-up starts so two simultaneous requests cannot both pass the balance cap."""
    if db.get_bind().dialect.name != "postgresql":
        return
    raw = hashlib.sha256(f"wallet-topup:{int(user_id)}".encode("ascii")).digest()[:8]
    lock_key = int.from_bytes(raw, byteorder="big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})


def _authorize_wallet_topup(user_id: int, amount_toman: int) -> None:
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base:
        _fa_err(503, "wallet_unavailable", "کیف پول برای شروع شارژ در دسترس نیست.")
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{base}/internal/holders/customer/{int(user_id)}/topup-policy",
                headers=internal_headers(),
                json={"amount_toman": int(amount_toman)},
            )
    except Exception:
        _fa_err(503, "wallet_unavailable", "امکان بررسی سقف شارژ کیف پول وجود ندارد؛ دوباره تلاش کنید.")
    if response.status_code == 200:
        return
    if 400 <= response.status_code < 500:
        try:
            detail = response.json().get("detail")
        except Exception:
            detail = None
        if detail:
            raise HTTPException(response.status_code, detail=detail)
    _fa_err(503, "wallet_unavailable", "امکان بررسی سقف شارژ کیف پول وجود ندارد؛ دوباره تلاش کنید.")


def _notify_wallet_topup(payment: Payment) -> bool:
    base = (settings.notifications_service_url or "").strip().rstrip("/")
    if not base:
        return False
    amount = f"{int(payment.verified_amount_toman or payment.amount_toman):,}".translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{base}/internal/send",
                headers=internal_headers(),
                json={
                    "event": "wallet_topup",
                    "data": {"amount": amount,
                             "wallet_url": f"{settings.public_base_url.rstrip('/')}/account/wallet"},
                    "user_id": int(payment.user_id),
                    "idempotency_key": f"wallet-topup:{int(payment.id)}",
                },
            )
        return response.status_code == 200
    except Exception:
        return False


def _ensure_wallet_topup_notification(payment: Payment, db: Session) -> None:
    if _notify_wallet_topup(payment):
        if payment.note == WALLET_TOPUP_NOTIFICATION_PENDING:
            payment.note = ""
            db.commit()
    else:
        payment.note = WALLET_TOPUP_NOTIFICATION_PENDING
        db.commit()


WALLET_ORDER_PENDING = "wallet_order_sync_pending"
WALLET_ORDER_HOLD_NOTE = "wallet_order_hold_created"


def _wallet_order_location(payment: Payment, *, paid: bool = False) -> str:
    state = f"paid={int(payment.order_id)}" if paid else f"payment_pending={int(payment.order_id)}"
    return f"{settings.public_base_url.rstrip('/')}/account/orders?{state}"


def _wallet_service_post(path: str, payload: dict):
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base:
        raise RuntimeError("wallet service URL is not configured")
    with httpx.Client(timeout=15.0) as client:
        return client.post(f"{base}{path}", headers=internal_headers(), json=payload)


def _wallet_payment_out(payment: Payment, *, paid: bool = False) -> StartPaymentOut:
    return StartPaymentOut(payment_id=int(payment.id), authority="", redirect_url=_wallet_order_location(payment, paid=paid),
                           gateway_code="wallet")


def _release_wallet_order(payment: Payment) -> bool:
    try:
        response = _wallet_service_post(
            f"/internal/holders/customer/{int(payment.user_id)}/order-holds/{int(payment.id)}/release", {})
        return response.status_code == 200
    except Exception:
        return False


def _capture_wallet_order(payment: Payment, *, recover: bool = False) -> tuple[bool, int]:
    action = "recover-capture" if recover else "capture"
    payload = {"amount_toman": int(payment.amount_toman)} if recover else {}
    try:
        response = _wallet_service_post(
            f"/internal/holders/customer/{int(payment.user_id)}/order-holds/{int(payment.id)}/{action}", payload)
    except Exception:
        return False, 0
    if response.status_code != 200:
        return False, 0
    try:
        return True, int(response.json().get("recovery_debt_toman") or 0)
    except Exception:
        return True, 0


def _wallet_mark_paid(payment: Payment, db: Session, target: dict) -> StartPaymentOut:
    """Settle a wallet order without entering the gateway callback/verification path."""
    if target.get("reason") == "paid":
        if not payment.note.startswith(WALLET_ORDER_HOLD_NOTE):
            payment.status = "failed"
            payment.note = "order was paid before this wallet attempt reserved funds"
            db.commit()
            _fa_err(409, "order_paid", NOT_PAYABLE_FA["paid"])
        if payment.verified_at is None:
            payment.verified_at = datetime.now(timezone.utc)
            payment.verified_amount_toman = int(payment.amount_toman)
            db.commit()
        captured, recovery_debt = _capture_wallet_order(payment, recover=True)
        if not captured:
            payment.status = WALLET_ORDER_PENDING
            payment.note = f"{WALLET_ORDER_HOLD_NOTE}: paid order awaits wallet hold recovery"
            db.commit()
            return _wallet_payment_out(payment)
        payment.status = "paid"
        payment.verified_at = datetime.now(timezone.utc)
        payment.verified_amount_toman = int(payment.amount_toman)
        payment.note = "wallet recovery debt recorded" if recovery_debt else ""
        db.commit()
        if recovery_debt:
            _alert("کسری رزرو پرداخت کیف", f"پرداخت کیف #{payment.id} انجام شده و بدهی موقت {recovery_debt:,} تومان برای بررسی ثبت شد.", str(payment.id))
        return _wallet_payment_out(payment, paid=True)

    if not target.get("payable"):
        if target.get("reason") in {"expired", "not_pending"} and payment.note.startswith(WALLET_ORDER_HOLD_NOTE):
            if not _release_wallet_order(payment):
                payment.status = WALLET_ORDER_PENDING
                payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order is not payable; wallet release pending"
                db.commit()
                return _wallet_payment_out(payment)
        payment.status = "failed"
        payment.note = "order is not payable"
        db.commit()
        reason = target.get("reason") or "not_pending"
        _fa_err(409, f"order_{reason}", NOT_PAYABLE_FA.get(reason, NOT_PAYABLE_FA["not_pending"]))

    if int(target.get("user_id") or 0) != int(payment.user_id):
        _fa_err(403, "order_owner_mismatch", "این سفارش به حساب کاربری شما تعلق ندارد.")
    if int(target.get("total_toman") or 0) != int(payment.amount_toman):
        if payment.note.startswith(WALLET_ORDER_HOLD_NOTE) and not _release_wallet_order(payment):
            payment.status = WALLET_ORDER_PENDING
            payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order amount changed; wallet release pending"
            db.commit()
            return _wallet_payment_out(payment)
        payment.status = "failed"
        payment.note = "order amount changed after wallet payment started"
        db.commit()
        _fa_err(409, "order_amount_changed", "مبلغ سفارش تغییر کرده است؛ سفارش را دوباره بررسی کنید.")

    expiry = target.get("payment_expires_at")
    if not expiry:
        if payment.note.startswith(WALLET_ORDER_HOLD_NOTE) and not _release_wallet_order(payment):
            payment.status = WALLET_ORDER_PENDING
            payment.note = f"{WALLET_ORDER_HOLD_NOTE}: payment expiry missing; wallet release pending"
            db.commit()
            return _wallet_payment_out(payment)
        payment.status = "failed"
        payment.note = "order payment expiry is missing"
        db.commit()
        _fa_err(503, "wallet_hold_expiry_unavailable", "مهلت رزرو پرداخت سفارش مشخص نیست؛ از درگاه استفاده کنید.")
    hold_key = f"payment:{int(payment.id)}:hold"
    try:
        response = _wallet_service_post(
            f"/internal/holders/customer/{int(payment.user_id)}/order-holds",
            {"payment_id": int(payment.id), "amount_toman": int(payment.amount_toman),
             "expires_at": expiry, "idempotency_key": hold_key},
        )
    except Exception:
        response = None
    if response is None or response.status_code != 200:
        if response is not None and 400 <= response.status_code < 500:
            try:
                detail = response.json().get("detail")
            except Exception:
                detail = None
            if detail:
                payment.status = "failed"
                payment.note = "wallet hold rejected"
                db.commit()
                raise HTTPException(response.status_code, detail=detail)
        payment.status = WALLET_ORDER_PENDING
        payment.note = "wallet hold creation pending"
        db.commit()
        return _wallet_payment_out(payment)

    payment.status = WALLET_ORDER_PENDING
    payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order payment pending"
    db.commit()
    try:
        with httpx.Client(timeout=15.0) as client:
            marked = client.post(f"{settings.orders_service_url}/internal/mark-paid/{int(payment.order_id)}",
                                 headers=internal_headers())
    except Exception:
        payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order mark-paid pending"
        db.commit()
        return _wallet_payment_out(payment)
    if marked.status_code == 409:
        if _release_wallet_order(payment):
            payment.status = "failed"
            payment.note = "order was not payable; wallet hold released"
            db.commit()
            _fa_err(409, "order_not_payable", NOT_PAYABLE_FA["not_pending"])
        payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order is not payable; wallet release pending"
        db.commit()
        return _wallet_payment_out(payment)
    if marked.status_code != 200:
        payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order mark-paid pending"
        db.commit()
        return _wallet_payment_out(payment)

    payment.verified_at = datetime.now(timezone.utc)
    payment.verified_amount_toman = int(payment.amount_toman)
    db.commit()
    captured, recovery_debt = _capture_wallet_order(payment)
    if not captured:
        payment.note = f"{WALLET_ORDER_HOLD_NOTE}: order paid; wallet capture pending"
        db.commit()
        return _wallet_payment_out(payment)
    payment.status = "paid"
    payment.verified_at = datetime.now(timezone.utc)
    payment.verified_amount_toman = int(payment.amount_toman)
    payment.note = "wallet recovery debt recorded" if recovery_debt else ""
    db.commit()
    if recovery_debt:
        _alert("کسری رزرو پرداخت کیف", f"پرداخت کیف #{payment.id} انجام شده و بدهی موقت {recovery_debt:,} تومان برای بررسی ثبت شد.", str(payment.id))
    return _wallet_payment_out(payment, paid=True)


def _start_wallet_order(body: StartPaymentIn, db: Session, user_id: int, role: str = "customer") -> StartPaymentOut:
    if body.purpose != "order":
        _fa_err(422, "invalid_payment_target", "کیف پول فقط برای پرداخت سفارش فعال است.")
    if not (settings.feature_wallet and settings.feature_wallet_pay_orders):
        _fa_err(503, "wallet_order_payments_unavailable", "پرداخت سفارش با کیف پول فعلاً فعال نیست.")
    key = body.idempotency_key or f"wallet-order-{int(body.order_id)}-{int(user_id)}"
    same = db.query(Payment).filter(Payment.order_id == int(body.order_id), Payment.user_realm == "customer", Payment.purpose == "order",
                                    Payment.idempotency_key == key).order_by(Payment.id.desc()).first()
    if same:
        if same.user_id != int(user_id) or same.gateway_code != "wallet":
            _fa_err(409, "idempotency_conflict", "این کلید قبلاً برای روش پرداخت دیگری استفاده شده است.")
        if same.status == "paid":
            return _wallet_payment_out(same, paid=True)
        target = _payable(int(body.order_id))
        if not target:
            _fa_err(404, "order_not_found", "سفارش پیدا نشد.")
        if target.get("user_realm", "customer") != "customer" or int(target.get("user_id") or 0) != int(user_id):
            raise HTTPException(403)
        return _wallet_mark_paid(same, db, target)

    target = _payable(int(body.order_id))
    if not target:
        _fa_err(404, "order_not_found", "سفارش پیدا نشد.")
    if target.get("user_realm", "customer") != "customer" or int(target.get("user_id") or 0) != int(user_id):
        raise HTTPException(403)
    if not target.get("payable"):
        reason = target.get("reason") or "not_pending"
        _fa_err(409, f"order_{reason}", NOT_PAYABLE_FA.get(reason, NOT_PAYABLE_FA["not_pending"]))
    payment = Payment(order_id=int(target["id"]), purpose="order", subject_id=None, user_id=int(user_id), user_realm="customer",
                      amount_toman=int(target["total_toman"]), gateway_code="wallet", status=WALLET_ORDER_PENDING,
                      idempotency_key=key)
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        same = db.query(Payment).filter(Payment.order_id == int(body.order_id), Payment.user_realm == "customer", Payment.purpose == "order",
                                        Payment.idempotency_key == key).order_by(Payment.id.desc()).first()
        if not same or same.gateway_code != "wallet" or same.user_id != int(user_id):
            _fa_err(409, "payment_in_progress", "درخواست پرداخت سفارش هم‌زمان در حال انجام است؛ کمی بعد دوباره تلاش کنید.")
        return _wallet_payment_out(same, paid=same.status == "paid")
    db.refresh(payment)
    return _wallet_mark_paid(payment, db, target)


@app.post("/pay", response_model=StartPaymentOut)
def pay(body: StartPaymentIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    uid = int(payload["sub"])
    user_realm = _require_payment_owner(payload, body.purpose)
    if body.gateway_code == "wallet":
        return _start_wallet_order(body, db, uid, str(payload.get("role") or "customer"))
    gw_row = db.query(Gateway).filter(Gateway.code == body.gateway_code, Gateway.is_enabled.is_(True)).first()
    if not gw_row:
        _fa_err(400, "gateway_unavailable", "این درگاه پرداخت در دسترس نیست.")
    if body.purpose == "wallet_topup":
        _lock_wallet_topup_user(db, uid)
    if body.purpose == "order":
        if body.order_id <= 0 or body.subject_id is not None:
            _fa_err(422, "invalid_payment_target", "سفارش پرداخت معتبر نیست.")
        target = _payable(body.order_id)
        if not target:
            _fa_err(404, "order_not_found", "سفارش پیدا نشد.")
        if target.get("user_realm", "customer") != user_realm or int(target["user_id"]) != uid:
            raise HTTPException(403)
        if not target.get("payable"):
            reason = target.get("reason") or "not_pending"
            _fa_err(409, f"order_{reason}", NOT_PAYABLE_FA.get(reason, NOT_PAYABLE_FA["not_pending"]))
        payment_order_id, subject_id = int(target["id"]), None
        amount = int(target["total_toman"])
        description = f"Order {target['id']}"
    elif body.purpose == "vendor_deposit":
        if not (settings.feature_wallet and settings.feature_wallet_vendor):
            _fa_err(503, "wallet_unavailable", "واریز فروشنده فعلاً فعال نیست.")
        if body.order_id not in (0, None) or not body.subject_id or body.amount_toman is None:
            _fa_err(422, "invalid_payment_target", "مبلغ یا حساب فروشگاه برای واریز معتبر نیست.")
        target = _vendor_deposit_payable(body.subject_id, uid)
        if not target.get("payable"):
            _fa_err(409, "vendor_deposit_not_payable", "این حساب فروشندگی برای واریز آماده نیست.")
        payment_order_id, subject_id = 0, int(body.subject_id)
        amount = int(body.amount_toman)
        description = f"Vendor deposit {subject_id}"
    elif body.purpose == "wallet_topup":
        if not (settings.feature_wallet and settings.feature_wallet_customer_topup):
            _fa_err(503, "wallet_unavailable", "شارژ کیف پول مشتری فعلاً فعال نیست.")
        if body.order_id not in (0, None) or body.subject_id is not None or body.amount_toman is None:
            _fa_err(422, "invalid_payment_target", "مبلغ شارژ کیف پول معتبر نیست.")
        payment_order_id, subject_id = 0, None
        amount = int(body.amount_toman)
        description = f"Customer wallet top-up {uid}"
    else:
        if body.purpose not in ("club_subscription", "vendor_plan") or body.order_id not in (0, None) or not body.subject_id:
            _fa_err(422, "invalid_payment_target", "نوع پرداخت اشتراک معتبر نیست.")
        target = _club_purchase_payable(body.subject_id, body.purpose)
        if not target.get("payable"):
            _fa_err(409, f"subscription_{target.get('reason') or 'not_payable'}", "این خرید اشتراک دیگر قابل پرداخت نیست.")
        if target.get("user_realm", "seller" if body.purpose == "vendor_plan" else "customer") != user_realm or int(target["user_id"]) != uid:
            raise HTTPException(403)
        payment_order_id, subject_id = 0, int(body.subject_id)
        amount = int(target["amount_toman"])
        description = f"Club subscription {subject_id}"
    if body.idempotency_key:
        same = (db.query(Payment).filter(Payment.idempotency_key == body.idempotency_key,
                                         Payment.purpose == body.purpose, Payment.subject_id == subject_id,
                                         Payment.order_id == payment_order_id, Payment.user_id == uid,
                                         Payment.user_realm == user_realm)
                .order_by(Payment.id.desc()).first())
        if same and body.purpose in ("vendor_deposit", "wallet_topup") and same.amount_toman != amount:
            _fa_err(409, "idempotency_conflict", "این کلید قبلاً برای مبلغ دیگری استفاده شده است.")
        if same and same.status in ("initiated", "redirected") and same.amount_toman == amount and same.redirect_url:
            return StartPaymentOut(payment_id=same.id, authority=same.authority or "", redirect_url=same.redirect_url, gateway_code=same.gateway_code)
        if same and body.purpose == "vendor_deposit":
            _fa_err(409, "vendor_deposit_payment_finalized", "این درخواست واریز قبلاً نهایی شده است؛ برای واریز جدید کلید تازه بسازید.")
        if same and body.purpose == "wallet_topup":
            if same.status in ("initiated", "redirected"):
                _fa_err(409, "payment_in_progress", "درخواست شارژ در حال آماده‌سازی است؛ کمی بعد دوباره تلاش کنید.")
            _fa_err(409, "wallet_topup_payment_finalized", "این درخواست شارژ قبلاً نهایی شده است؛ برای شارژ جدید کلید تازه بسازید.")
    if body.purpose == "wallet_topup":
        active = (db.query(Payment).filter(Payment.purpose == "wallet_topup", Payment.user_realm == "customer", Payment.user_id == uid,
                 Payment.status.in_(("initiated", "redirected"))).order_by(Payment.id.desc()).first())
        if active:
            if active.amount_toman != amount:
                _fa_err(409, "wallet_topup_in_progress", "یک درخواست شارژ با مبلغ دیگری هنوز نهایی نشده است.")
            if active.redirect_url:
                return StartPaymentOut(payment_id=active.id, authority=active.authority or "",
                                       redirect_url=active.redirect_url, gateway_code=active.gateway_code)
            _fa_err(409, "payment_in_progress", "درخواست شارژ در حال آماده‌سازی است؛ کمی بعد دوباره تلاش کنید.")
        _authorize_wallet_topup(uid, amount)
    # One live gateway attempt per purchase, even if a client retries with a new key.
    if body.purpose not in ("order", "vendor_deposit"):
        same = (db.query(Payment).filter(Payment.purpose == body.purpose, Payment.subject_id == subject_id,
                Payment.user_id == uid, Payment.user_realm == user_realm,
                Payment.status.in_(("initiated", "redirected"))).order_by(Payment.id.desc()).first())
        if same and same.redirect_url:
            return StartPaymentOut(payment_id=same.id, authority=same.authority or "", redirect_url=same.redirect_url, gateway_code=same.gateway_code)
    callback_url = f"{settings.public_base_url.rstrip('/')}/api/payments/callback"
    gateway = get_gateway(body.gateway_code)
    payment = Payment(order_id=payment_order_id, purpose=body.purpose, subject_id=subject_id, user_id=uid, user_realm=user_realm,
                      amount_toman=amount, gateway_code=body.gateway_code,
                      status="initiated",
                      idempotency_key=body.idempotency_key)
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        # a concurrent click with the same key won the race → hand back that attempt
        db.rollback()
        same = (db.query(Payment).filter(Payment.idempotency_key == body.idempotency_key,
                    Payment.order_id == payment_order_id, Payment.purpose == body.purpose,
                    Payment.subject_id == subject_id, Payment.user_id == uid,
                    Payment.user_realm == user_realm)
                .order_by(Payment.id.desc()).first())
        if body.purpose == "vendor_deposit" and same and same.amount_toman != amount:
            _fa_err(409, "idempotency_conflict", "این کلید قبلاً برای مبلغ دیگری استفاده شده است.")
        if not same or not same.redirect_url:
            _fa_err(409, "payment_in_progress", "پرداخت این سفارش در حال انجام است؛ چند لحظه بعد دوباره تلاش کنید.")
        return StartPaymentOut(payment_id=same.id, authority=same.authority or "", redirect_url=same.redirect_url, gateway_code=same.gateway_code)
    db.refresh(payment)
    gateway_order_id = payment.id if body.purpose != "order" else payment_order_id
    started = gateway.start(amount_toman=amount, order_id=gateway_order_id, callback_url=callback_url, description=description)
    payment.status = "redirected"
    payment.authority = started.authority
    payment.redirect_url = started.redirect_url
    db.commit()
    return StartPaymentOut(payment_id=payment.id, authority=started.authority, redirect_url=started.redirect_url, gateway_code=body.gateway_code)


@app.post("/internal/wallet/pay-order", response_model=StartPaymentOut)
def internal_wallet_pay_order(body: WalletOrderPayIn, db: Session = Depends(get_db)):
    request = StartPaymentIn(order_id=body.order_id, purpose="order", gateway_code="wallet",
                             idempotency_key=body.idempotency_key)
    return _start_wallet_order(request, db, int(body.user_id), "internal")


def _back(kind: str, order_id: int, extra: str = "") -> RedirectResponse:
    return RedirectResponse(f"{settings.public_base_url}/account/orders?{kind}={order_id}{extra}", status_code=302)


def _mark_paid(payment: Payment, db: Session) -> RedirectResponse:
    if payment.purpose == "vendor_deposit":
        try:
            with httpx.Client(timeout=15.0) as client:
                r = client.post(
                    f"{settings.wallet_service_url.rstrip('/')}/internal/holders/vendor/{int(payment.subject_id)}/deposits",
                    headers=internal_headers(),
                    json={"payment_id": int(payment.id), "amount_toman": int(payment.amount_toman)},
                )
        except Exception as exc:
            payment.status = "paid_wallet_sync_failed"
            payment.note = f"wallet deposit sync error: {type(exc).__name__}"[:255]
            db.commit()
            return _payment_back(payment, "paid", "pending=1")
        if r.status_code == 200:
            payment.status = "paid"
            payment.note = ""
            db.commit()
            return _payment_back(payment, "paid")
        payment.status = "paid_wallet_sync_failed"
        payment.note = f"wallet deposit sync HTTP {r.status_code}"
        db.commit()
        _alert("واریز فروشنده در کیف پول همگام نشد", f"پرداخت #{payment.id} تأیید شد اما ثبت واریز کیف پول نیاز به تلاش دوباره دارد.", str(payment.id))
        return _payment_back(payment, "paid", "pending=1")
    if payment.purpose == "wallet_topup":
        try:
            with httpx.Client(timeout=15.0) as client:
                r = client.post(
                    f"{settings.wallet_service_url.rstrip('/')}/internal/holders/customer/{int(payment.user_id)}/topups",
                    headers=internal_headers(),
                    json={"payment_id": int(payment.id),
                          "amount_toman": int(payment.verified_amount_toman or payment.amount_toman)},
                )
        except Exception as exc:
            payment.status = "paid_wallet_sync_failed"
            payment.note = f"wallet customer topup sync error: {type(exc).__name__}"[:255]
            db.commit()
            _alert("شارژ کیف پول پس از پرداخت ثبت نشد", f"پرداخت #{payment.id} تأیید شد اما ثبت شارژ کیف پول نیاز به تلاش دوباره دارد.", str(payment.id))
            return _payment_back(payment, "paid", "pending=1")
        if r.status_code == 200:
            result = r.json()
            payment.status = "paid"
            payment.note = ""
            db.commit()
            if result.get("max_balance_exceeded"):
                _alert("سقف موجودی کیف پول پس از پرداخت رد شد",
                       f"پرداخت تأییدشدهٔ #{payment.id} به کیف پول مشتری افزوده شد و موجودی از سقف تنظیم‌شده بیشتر است.",
                       str(payment.id))
            _ensure_wallet_topup_notification(payment, db)
            return _payment_back(payment, "paid")
        payment.status = "paid_wallet_sync_failed"
        payment.note = f"wallet customer topup sync HTTP {r.status_code}"
        db.commit()
        _alert("شارژ کیف پول پس از پرداخت ثبت نشد", f"پرداخت #{payment.id} تأیید شد اما ثبت شارژ کیف پول نیاز به تلاش دوباره دارد.", str(payment.id))
        return _payment_back(payment, "paid", "pending=1")
    if payment.purpose in ("club_subscription", "vendor_plan"):
        base = settings.club_service_url.strip().rstrip("/")
        verified_at = payment.verified_at
        if verified_at is None:
            payment.status = "paid_club_sync_failed"
            payment.note = "verified_at missing for club activation"
            db.commit()
            return _payment_back(payment, "paid", "pending=1")
        if verified_at.tzinfo is None:
            verified_at = verified_at.replace(tzinfo=timezone.utc)
        try:
            resource = "vendor-purchases" if payment.purpose == "vendor_plan" else "purchases"
            with httpx.Client(timeout=15.0) as client:
                r = client.post(f"{base}/internal/club/{resource}/{int(payment.subject_id)}/mark-paid",
                                headers=internal_headers(), json={"verified_at": verified_at.isoformat()})
        except Exception as exc:
            payment.status = "paid_club_sync_failed"
            payment.note = f"club mark-paid error: {type(exc).__name__}"[:255]
            db.commit()
            return _payment_back(payment, "paid", "pending=1")
        if r.status_code == 200:
            payment.status = "paid"
            payment.note = ""
            db.commit()
            return _payment_back(payment, "paid")
        if r.status_code == 409:
            payment.status = "paid_needs_refund"
            payment.note = "club purchase no longer payable"
            db.commit()
            _alert("پرداخت اشتراک نیازمند بازپرداخت", f"پرداخت #{payment.id} برای خرید اشتراک #{payment.subject_id} نیازمند بررسی است.", str(payment.id))
            return _payment_back(payment, "failed", "refund=1")
        payment.status = "paid_club_sync_failed"
        payment.note = f"club mark-paid HTTP {r.status_code}"
        db.commit()
        return _payment_back(payment, "paid", "pending=1")
    with httpx.Client(timeout=15.0) as client:
        r = client.post(f"{settings.orders_service_url}/internal/mark-paid/{payment.order_id}", headers=internal_headers())
    if r.status_code == 200:
        payment.status = "paid"
        payment.note = ""
        db.commit()
        return _payment_back(payment, "paid")
    if r.status_code == 409:
        # money captured but the order expired / was cancelled meanwhile → refund (Phase 3b ledger)
        payment.status = "paid_needs_refund"
        payment.note = "سفارش پیش از تأیید پرداخت لغو یا منقضی شده بود"
        db.commit()
        _alert("پرداخت نیازمند بازپرداخت", f"پرداخت #{payment.id} برای سفارش #{payment.order_id} پس از لغو/انقضای سفارش انجام شد.", str(payment.id))
        return _payment_back(payment, "failed", "refund=1")
    payment.status = "paid_order_sync_failed"
    payment.note = f"mark-paid HTTP {r.status_code}"
    db.commit()
    return _payment_back(payment, "paid", "pending=1")


@app.get("/callback")
def payment_callback(request: Request, db: Session = Depends(get_db)):
    params = dict(request.query_params)
    authority = params.get("Authority") or params.get("authority")
    if not authority:
        raise HTTPException(404, "Payment not found")
    payment = db.query(Payment).filter(Payment.authority == authority).with_for_update().first()
    if not payment:
        raise HTTPException(404, "Payment not found")
    # Idempotent: a repeated callback never verifies or books the money twice.
    if payment.status == "paid":
        if payment.purpose == "wallet_topup" and payment.note == WALLET_TOPUP_NOTIFICATION_PENDING:
            _ensure_wallet_topup_notification(payment, db)
        return _payment_back(payment, "paid")
    if payment.status in ("paid_order_sync_failed", "paid_club_sync_failed", "paid_wallet_sync_failed"):
        return _mark_paid(payment, db)
    if payment.status not in ("initiated", "redirected") and not (
        payment.purpose == "wallet_topup" and payment.status == "failed"
    ):
        return _payment_back(payment, "failed", "refund=1" if payment.status == "paid_needs_refund" else "")
    gateway = get_gateway(payment.gateway_code)
    result = gateway.verify(amount_toman=payment.amount_toman, authority=authority, callback_data=params)
    payment.raw_callback = json.dumps(params, ensure_ascii=False)
    if not result.success:
        payment.status = "failed"
        db.commit()
        return _payment_back(payment, "failed")
    payment.ref_id = result.ref_id
    payment.verified_at = datetime.now(timezone.utc)
    payment.verified_amount_toman = int(result.amount_toman) if result.amount_toman is not None else int(payment.amount_toman)
    if payment.verified_amount_toman != int(payment.amount_toman):
        payment.status = "amount_mismatch"
        payment.note = f"expected {payment.amount_toman} got {payment.verified_amount_toman}"
        db.commit()
        _alert("مغایرت مبلغ پرداخت", f"پرداخت #{payment.id} سفارش #{payment.order_id}: مبلغ تأییدشده با مبلغ سفارش یکی نیست.", str(payment.id))
        return _payment_back(payment, "failed")
    if payment.purpose in ("club_subscription", "vendor_plan"):
        try:
            purchase = _club_purchase_payable(int(payment.subject_id), payment.purpose)
        except HTTPException:
            payment.status = "paid_club_sync_failed"
            payment.note = "club payable state unavailable after gateway verification"
            db.commit()
            _alert("بررسی پرداخت اشتراک ناموفق", f"پرداخت #{payment.id} تأیید شد اما سرویس باشگاه در دسترس نبود.", str(payment.id))
            return _payment_back(payment, "paid", "pending=1")
        if not purchase.get("payable") and purchase.get("reason") != "expired":
            payment.status = "paid_needs_refund"
            payment.note = f"club purchase is not payable: {purchase.get('reason') or 'unknown'}"[:255]
            db.commit()
            _alert("پرداخت اشتراک نیازمند بازپرداخت", f"پرداخت #{payment.id} برای خرید اشتراک #{payment.subject_id} نیازمند بازپرداخت است.", str(payment.id))
            return _payment_back(payment, "failed", "refund=1")
        if int(purchase.get("amount_toman") or 0) != int(payment.amount_toman):
            payment.status = "amount_mismatch"
            payment.note = f"club amount {purchase.get('amount_toman')} != {payment.amount_toman}"[:255]
            db.commit()
            _alert("مغایرت مبلغ پرداخت اشتراک", f"پرداخت #{payment.id} با مبلغ خرید اشتراک برابر نیست.", str(payment.id))
            return _payment_back(payment, "failed")
        db.commit()
        return _mark_paid(payment, db)
    if payment.purpose == "vendor_deposit":
        # A deposit has already been checked against its owner before gateway
        # hand-off, and the callback above verifies the gateway amount. It is
        # not an order, so do not query Orders with order_id=0 here.
        db.commit()
        return _mark_paid(payment, db)
    order = _payable(payment.order_id) or {}
    if order.get("reason") == "paid":
        other = db.query(Payment).filter(Payment.order_id == payment.order_id, Payment.id != payment.id,
                                         Payment.status.in_(PAID_LIKE)).first()
        if other:  # a second successful payment for the same order
            payment.status = "paid_needs_refund"
            payment.note = f"پرداخت تکراری؛ سفارش قبلاً با پرداخت #{other.id} پرداخت شده بود"
            db.commit()
            _alert("پرداخت تکراری", f"سفارش #{payment.order_id} دو بار پرداخت شد (#{other.id} و #{payment.id}).", str(payment.id))
            return _payment_back(payment, "paid", "refund=1")
    if order and int(order.get("total_toman") or 0) != int(payment.amount_toman) and order.get("reason") != "paid":
        payment.status = "amount_mismatch"
        payment.note = f"order total {order.get('total_toman')} != {payment.amount_toman}"
        db.commit()
        _alert("مغایرت مبلغ سفارش", f"مبلغ سفارش #{payment.order_id} پس از شروع پرداخت تغییر کرده است.", str(payment.id))
        return _payment_back(payment, "failed")
    db.commit()
    return _mark_paid(payment, db)


@app.get("/admin/payments", response_model=list[PaymentOut])
def admin_payments(q: str | None = None, status: str | None = None, order_id: int | None = None, limit: int = 200, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    query = db.query(Payment).order_by(Payment.id.desc())
    if status:
        query = query.filter(Payment.status == status)
    if order_id is not None:
        query = query.filter(Payment.order_id == order_id)
    if q and q.strip():
        term = q.strip()
        like = f"%{term}%"
        clauses = [Payment.authority.ilike(like), Payment.ref_id.ilike(like), Payment.gateway_code.ilike(like)]
        if term.isdigit():
            clauses.append(Payment.order_id == int(term))
            clauses.append(Payment.id == int(term))
        from sqlalchemy import or_
        query = query.filter(or_(*clauses))
    return query.limit(max(1, min(limit, 500))).all()


# ---------------------------------------------------------------- Phase 3a: reconciliation (admin)
@app.get("/admin/reconciliation")
def admin_recon_runs(limit: int = 30, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    from app.models import ReconciliationRun
    from app.recon import run_out
    rows = db.query(ReconciliationRun).order_by(ReconciliationRun.day.desc()).limit(max(1, min(limit, 120))).all()
    return {"runs": [run_out(r) for r in rows]}


@app.post("/admin/reconciliation/run")
def admin_recon_run(day: str | None = None, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    from datetime import date as _date
    from app.recon import reconcile, run_out, tz
    try:
        d = _date.fromisoformat(day) if day else datetime.now(tz()).date()
    except ValueError:
        _fa_err(422, "bad_day", "تاریخ نامعتبر است (YYYY-MM-DD).")
    try:
        run = reconcile(db, d, run_by=str(admin.get("name") or admin.get("sub") or "admin"))
    except RuntimeError:
        _fa_err(502, "orders_unavailable", "ارتباط با سرویس سفارش برقرار نشد.")
    return run_out(run)
