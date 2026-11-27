import os as _os
from app.roles import is_super_admin
from app.cors import cors_kwargs
from app.internal_auth import install as install_internal_guard
from app.api_docs import docs_kwargs
import json
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import Gateway, Payment
from app.schemas import GatewayOut, StartPaymentIn, StartPaymentOut, PaymentOut, GatewayToggle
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
app.add_middleware(CORSMiddleware, **cors_kwargs())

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
PAID_LIKE = ("paid", "paid_order_sync_failed", "paid_needs_refund")
NOT_PAYABLE_FA = {
    "paid": "این سفارش قبلاً پرداخت شده است.",
    "expired": "مهلت پرداخت این سفارش تمام شده است؛ سفارش را دوباره ثبت کنید.",
    "not_pending": "این سفارش دیگر قابل پرداخت نیست.",
}


def _fa_err(code: int, c: str, msg: str):
    raise HTTPException(code, detail={"code": c, "message_fa": msg})


def _payable(order_id: int) -> dict | None:
    with httpx.Client(timeout=10.0) as client:
        r = client.get(f"{settings.orders_service_url}/internal/orders/{int(order_id)}/payable", headers=internal_headers())
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        _fa_err(502, "orders_unavailable", "ارتباط با سرویس سفارش برقرار نشد؛ دوباره تلاش کنید.")
    return r.json()


def _alert(title: str, body: str, entity_id: str) -> None:
    try:
        with httpx.Client(timeout=5.0) as client:
            client.post(f"{settings.orders_service_url}/internal/admin-alert", headers=internal_headers(),
                        json={"kind": "payment_issue", "title": title, "body": body, "entity_type": "payment", "entity_id": entity_id})
    except Exception:  # alerts are best effort; the payment row keeps the state
        pass


@app.post("/pay", response_model=StartPaymentOut)
def pay(body: StartPaymentIn, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    gw_row = db.query(Gateway).filter(Gateway.code == body.gateway_code, Gateway.is_enabled.is_(True)).first()
    if not gw_row:
        _fa_err(400, "gateway_unavailable", "این درگاه پرداخت در دسترس نیست.")
    order = _payable(body.order_id)
    if not order:
        _fa_err(404, "order_not_found", "سفارش پیدا نشد.")
    uid = int(payload["sub"])
    if int(order["user_id"]) != uid and not is_super_admin(payload.get("role")):
        raise HTTPException(403)
    if not order.get("payable"):
        reason = order.get("reason") or "not_pending"
        _fa_err(409, f"order_{reason}", NOT_PAYABLE_FA.get(reason, NOT_PAYABLE_FA["not_pending"]))
    amount = int(order["total_toman"])
    if body.idempotency_key:
        same = (db.query(Payment).filter(Payment.idempotency_key == body.idempotency_key, Payment.order_id == body.order_id,
                                         Payment.user_id == uid).order_by(Payment.id.desc()).first())
        if same and same.status in ("initiated", "redirected") and same.amount_toman == amount and same.redirect_url:
            return StartPaymentOut(payment_id=same.id, authority=same.authority or "", redirect_url=same.redirect_url, gateway_code=same.gateway_code)
    callback_url = f"{settings.public_base_url}/api/payments/callback"
    gateway = get_gateway(body.gateway_code)
    started = gateway.start(amount_toman=amount, order_id=int(order["id"]), callback_url=callback_url, description=f"Order {order['id']}")
    payment = Payment(order_id=int(order["id"]), user_id=uid, amount_toman=amount, gateway_code=body.gateway_code,
                      status="redirected", authority=started.authority, redirect_url=started.redirect_url,
                      idempotency_key=body.idempotency_key)
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        # a concurrent click with the same key won the race → hand back that attempt
        db.rollback()
        same = (db.query(Payment).filter(Payment.idempotency_key == body.idempotency_key, Payment.order_id == body.order_id)
                .order_by(Payment.id.desc()).first())
        if not same or not same.redirect_url:
            _fa_err(409, "payment_in_progress", "پرداخت این سفارش در حال انجام است؛ چند لحظه بعد دوباره تلاش کنید.")
        return StartPaymentOut(payment_id=same.id, authority=same.authority or "", redirect_url=same.redirect_url, gateway_code=same.gateway_code)
    db.refresh(payment)
    return StartPaymentOut(payment_id=payment.id, authority=started.authority, redirect_url=started.redirect_url, gateway_code=body.gateway_code)


def _back(kind: str, order_id: int, extra: str = "") -> RedirectResponse:
    return RedirectResponse(f"{settings.public_base_url}/account/orders?{kind}={order_id}{extra}", status_code=302)


def _mark_paid(payment: Payment, db: Session) -> RedirectResponse:
    with httpx.Client(timeout=15.0) as client:
        r = client.post(f"{settings.orders_service_url}/internal/mark-paid/{payment.order_id}", headers=internal_headers())
    if r.status_code == 200:
        payment.status = "paid"
        payment.note = ""
        db.commit()
        return _back("paid", payment.order_id)
    if r.status_code == 409:
        # money captured but the order expired / was cancelled meanwhile → refund (Phase 3b ledger)
        payment.status = "paid_needs_refund"
        payment.note = "سفارش پیش از تأیید پرداخت لغو یا منقضی شده بود"
        db.commit()
        _alert("پرداخت نیازمند بازپرداخت", f"پرداخت #{payment.id} برای سفارش #{payment.order_id} پس از لغو/انقضای سفارش انجام شد.", str(payment.id))
        return _back("failed", payment.order_id, "&refund=1")
    payment.status = "paid_order_sync_failed"
    payment.note = f"mark-paid HTTP {r.status_code}"
    db.commit()
    return _back("paid", payment.order_id, "&pending=1")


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
        return _back("paid", payment.order_id)
    if payment.status == "paid_order_sync_failed":
        return _mark_paid(payment, db)
    if payment.status not in ("initiated", "redirected"):
        return _back("failed", payment.order_id, "&refund=1" if payment.status == "paid_needs_refund" else "")
    gateway = get_gateway(payment.gateway_code)
    result = gateway.verify(amount_toman=payment.amount_toman, authority=authority, callback_data=params)
    payment.raw_callback = json.dumps(params, ensure_ascii=False)
    if not result.success:
        payment.status = "failed"
        db.commit()
        return _back("failed", payment.order_id)
    payment.ref_id = result.ref_id
    payment.verified_at = datetime.now(timezone.utc)
    payment.verified_amount_toman = int(result.amount_toman) if result.amount_toman is not None else int(payment.amount_toman)
    if payment.verified_amount_toman != int(payment.amount_toman):
        payment.status = "amount_mismatch"
        payment.note = f"expected {payment.amount_toman} got {payment.verified_amount_toman}"
        db.commit()
        _alert("مغایرت مبلغ پرداخت", f"پرداخت #{payment.id} سفارش #{payment.order_id}: مبلغ تأییدشده با مبلغ سفارش یکی نیست.", str(payment.id))
        return _back("failed", payment.order_id)
    order = _payable(payment.order_id) or {}
    if order.get("reason") == "paid":
        other = db.query(Payment).filter(Payment.order_id == payment.order_id, Payment.id != payment.id,
                                         Payment.status.in_(PAID_LIKE)).first()
        if other:  # a second successful payment for the same order
            payment.status = "paid_needs_refund"
            payment.note = f"پرداخت تکراری؛ سفارش قبلاً با پرداخت #{other.id} پرداخت شده بود"
            db.commit()
            _alert("پرداخت تکراری", f"سفارش #{payment.order_id} دو بار پرداخت شد (#{other.id} و #{payment.id}).", str(payment.id))
            return _back("paid", payment.order_id, "&refund=1")
    if order and int(order.get("total_toman") or 0) != int(payment.amount_toman) and order.get("reason") != "paid":
        payment.status = "amount_mismatch"
        payment.note = f"order total {order.get('total_toman')} != {payment.amount_toman}"
        db.commit()
        _alert("مغایرت مبلغ سفارش", f"مبلغ سفارش #{payment.order_id} پس از شروع پرداخت تغییر کرده است.", str(payment.id))
        return _back("failed", payment.order_id)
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
