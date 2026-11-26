import os as _os
from app.roles import is_super_admin
from app.cors import cors_kwargs
from app.internal_auth import install as install_internal_guard
from app.api_docs import docs_kwargs
import json
import httpx
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import Gateway, Payment
from app.schemas import GatewayOut, StartPaymentIn, StartPaymentOut, PaymentOut, GatewayToggle
from app.security import get_auth_payload, require_admin
from app.gateways import get_gateway
from app.config import settings
from app.internal_auth import internal_headers

app = FastAPI(title=f"{_os.environ.get('BRAND_NAME', 'Marketplace')} Payments Service", version="0.1.0", **docs_kwargs())
install_internal_guard(app)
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

@app.post("/pay", response_model=StartPaymentOut)
async def pay(body: StartPaymentIn, request: Request, db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    gw_row = db.query(Gateway).filter(Gateway.code == body.gateway_code, Gateway.is_enabled.is_(True)).first()
    if not gw_row:
        raise HTTPException(400, "Gateway unavailable")
    auth_header = request.headers.get("Authorization", "")
    with httpx.Client(timeout=10.0) as client:
        r = client.get(
            f"{settings.orders_service_url}/orders/{body.order_id}",
            headers={"Authorization": auth_header},
        )
        if r.status_code != 200:
            raise HTTPException(400, "Order not found")
        order = r.json()
    if order["user_id"] != int(payload["sub"]) and not is_super_admin(payload.get("role")):
        raise HTTPException(403)
    # Fulfillment status is "pending" after checkout (legacy: pending_payment).
    # Payment is tracked on paid_at; paid orders still await acceptance.
    status = order.get("status") or ""
    if order.get("paid_at") or status not in {"pending", "pending_payment"}:
        raise HTTPException(400, "Order not payable")
    callback_url = f"{settings.public_base_url}/api/payments/callback"
    gateway = get_gateway(body.gateway_code)
    started = gateway.start(
        amount_toman=order["total_toman"],
        order_id=order["id"],
        callback_url=callback_url,
        description=f"Order {order['id']}",
    )
    payment = Payment(
        order_id=order["id"],
        user_id=int(payload["sub"]),
        amount_toman=order["total_toman"],
        gateway_code=body.gateway_code,
        status="redirected",
        authority=started.authority,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return StartPaymentOut(
        payment_id=payment.id,
        authority=started.authority,
        redirect_url=started.redirect_url,
        gateway_code=body.gateway_code,
    )

@app.get("/callback")
def payment_callback(request: Request, db: Session = Depends(get_db)):
    params = dict(request.query_params)
    authority = params.get("Authority") or params.get("authority")
    payment = db.query(Payment).filter(Payment.authority == authority).first()
    if not payment:
        raise HTTPException(404, "Payment not found")
    gateway = get_gateway(payment.gateway_code)
    result = gateway.verify(amount_toman=payment.amount_toman, authority=authority or "", callback_data=params)
    payment.raw_callback = json.dumps(params, ensure_ascii=False)
    if result.success:
        payment.status = "paid"
        payment.ref_id = result.ref_id
        db.commit()
        with httpx.Client(timeout=15.0) as client:
            r = client.post(f"{settings.orders_service_url}/internal/mark-paid/{payment.order_id}", headers=internal_headers())
            if r.status_code != 200:
                payment.status = "paid_order_sync_failed"
                db.commit()
        return RedirectResponse(f"{settings.public_base_url}/account/orders?paid={payment.order_id}", status_code=302)
    payment.status = "failed"
    db.commit()
    return RedirectResponse(f"{settings.public_base_url}/account/orders?failed={payment.order_id}", status_code=302)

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
