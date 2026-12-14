"""Back-in-stock alerts «موجود شد خبرم کن» (#38 subset).

Customers leave an email or mobile number on an out-of-stock product. When the product's
available stock (on_hand - reserved) becomes > 0 through *any* path (admin edit, import,
order release/restock, quote hold release), pending alerts are queued through notifications.
Only accepted email notices are marked notified; skipped SMS alerts remain pending for later.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import event, func
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Category, CategoryStockAlert, Offer, Product, ProductSubcategoryLink, StockAlert, Subcategory, Vendor
from app.security import optional_auth, require_admin

log = logging.getLogger("catalog.stock_alerts")
if not log.handlers:  # uvicorn only configures its own loggers; make the devlog line reach `docker logs`
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False
router = APIRouter()

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MAX_PENDING_PER_CONTACT = 20
_stock_alert_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="catalog-stock-alert")


def _norm_phone(raw: str) -> str | None:
    d = re.sub(r"\D", "", (raw or "").translate(_DIGITS))
    if d.startswith("0098"):
        d = "0" + d[4:]
    elif d.startswith("98") and len(d) == 12:
        d = "0" + d[2:]
    elif len(d) == 10 and d.startswith("9"):
        d = "0" + d
    return d if re.fullmatch(r"09\d{9}", d) else None


def _mask(contact: str) -> str:
    if "@" in contact:
        name, _, dom = contact.partition("@")
        return (name[:2] + "***@" + dom) if name else "***@" + dom
    return contact[:4] + "****" + contact[-3:]


# ---- tiny per-IP limiter (single catalog process; enough to stop scripted spam) ----
_HITS: dict[str, deque] = {}
_LOCK = threading.Lock()


def _ip_limit(ip: str, limit: int = 20, window: int = 3600) -> None:
    now = time.monotonic()
    with _LOCK:
        q = _HITS.setdefault(ip, deque())
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "تعداد درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید.")
        q.append(now)
        if len(_HITS) > 5000:
            _HITS.clear()


class NotifyIn(BaseModel):
    email: str | None = Field(None, max_length=254)
    phone: str | None = Field(None, max_length=20)


def alert_contact(body: NotifyIn, user: dict | None) -> tuple[str, str]:
    email = (body.email or "").strip().lower() or None
    phone = (body.phone or "").strip() or None
    if not email and not phone and user and user.get("email"):
        email = str(user["email"]).lower()
    if email:
        if not _EMAIL_RE.match(email):
            raise HTTPException(422, "ایمیل نامعتبر است")
        contact, channel = email, "email"
    elif phone:
        norm = _norm_phone(phone)
        if not norm:
            raise HTTPException(422, "شماره موبایل نامعتبر است (مثل ۰۹۱۲۱۲۳۴۵۶۷)")
        contact, channel = norm, "sms"
    else:
        raise HTTPException(422, "ایمیل یا شماره موبایل را وارد کنید")
    return contact, channel


def available_category_product(db: Session, category_id: int) -> Product | None:
    from app.sections import product_ids_in_subs
    from app.marketplace import sellable_in_stock_clause

    sub_ids = [row.id for row in db.query(Subcategory.id).filter_by(category_id=category_id, is_active=True)]
    return db.query(Product).filter(
        Product.is_active.is_(True), Product.deleted_at.is_(None), product_ids_in_subs(sub_ids),
        ((Product.stock - Product.reserved) > 0) | sellable_in_stock_clause(),
    ).first()


@router.post("/categories/{category_id}/notify-me")
def notify_category(category_id: int, body: NotifyIn, request: Request,
                    db: Session = Depends(get_db), user: dict | None = Depends(optional_auth)):
    _ip_limit(request.headers.get("x-real-ip") or (request.client.host if request.client else "?"))
    contact, channel = alert_contact(body, user)
    category = db.query(Category).filter_by(id=category_id, is_active=True).with_for_update().first()
    if not category:
        raise HTTPException(404, "دسته پیدا نشد")
    if available_category_product(db, category.id):
        return {"ok": True, "already_in_stock": True, "message_fa": "در این دسته کالا موجود است."}
    pending = db.query(CategoryStockAlert).filter_by(contact=contact)
    if pending.filter_by(category_id=category.id).first():
        return {"ok": True, "duplicate": True, "message_fa": "درخواست شما قبلاً ثبت شده است."}
    if pending.count() >= MAX_PENDING_PER_CONTACT:
        raise HTTPException(429, "برای این تماس، درخواست‌های زیادی ثبت شده است.")
    db.add(CategoryStockAlert(category_id=category.id, contact=contact, channel=channel))
    db.commit()
    message = "با موجود شدن کالا در این دسته خبرتان می‌کنیم."
    if channel == "sms":
        message = "درخواست ثبت شد، اما پیامک اعلان موجودی فعلاً فعال نیست. برای دریافت خبر، ایمیل ثبت کنید."
    return {"ok": True, "message_fa": message}


def notify_categories(db: Session) -> None:
    categories = db.query(Category.id).join(CategoryStockAlert).filter(Category.is_active.is_(True)).distinct()
    for (category_id,) in categories.all():
        product = available_category_product(db, category_id)
        if product is None:
            continue
        pending = db.query(CategoryStockAlert).filter_by(category_id=category_id).with_for_update()
        for alert in pending.all():
            if _send(alert, product):
                db.delete(alert)
    db.commit()


def _available(p: Product) -> int:
    return int(p.stock or 0) - int(getattr(p, "reserved", 0) or 0)


@router.post("/products/{product_id}/notify-me")
def notify_me(product_id: int, body: NotifyIn, request: Request, db: Session = Depends(get_db), user: dict | None = Depends(optional_auth)):
    return subscribe(db, product_id, body.email, body.phone, user, request)


def subscribe(db: Session, product_id: int, email_in: str | None, phone_in: str | None, user: dict | None, request: Request) -> dict:
    _ip_limit(request.headers.get("x-real-ip") or (request.client.host if request.client else "?"))
    body = NotifyIn(email=email_in, phone=phone_in)
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p or not p.is_active or getattr(p, "deleted_at", None):
        raise HTTPException(404, "محصول پیدا نشد")
    contact, channel = alert_contact(body, user)
    if _available(p) > 0:
        return {"ok": True, "already_in_stock": True, "message_fa": "این کالا هم‌اکنون موجود است."}
    existing = (
        db.query(StockAlert)
        .filter(StockAlert.user_realm == "customer", StockAlert.product_id == p.id, StockAlert.contact == contact, StockAlert.notified_at.is_(None))
        .first()
    )
    if existing:
        return {"ok": True, "duplicate": True, "message_fa": "قبلاً ثبت شده است. به‌محض موجود شدن خبرتان می‌کنیم."}
    pending = db.query(func.count(StockAlert.id)).filter(StockAlert.contact == contact, StockAlert.notified_at.is_(None)).scalar() or 0
    if pending >= MAX_PENDING_PER_CONTACT:
        raise HTTPException(429, "برای این تماس، درخواست‌های زیادی ثبت شده است.")
    uid = None
    if user and str(user.get("sub", "")).isdigit():
        uid = int(user["sub"])
    db.add(StockAlert(product_id=p.id, user_id=uid, user_realm="customer", channel=channel, contact=contact))
    db.commit()
    message = "ثبت شد. به‌محض موجود شدن خبرتان می‌کنیم."
    if channel == "sms":
        message = "درخواست ثبت شد، اما پیامک اعلان موجودی فعلاً فعال نیست. برای دریافت خبر، ایمیل ثبت کنید."
    return {"ok": True, "message_fa": message}


@router.get("/admin/stock-alerts")
def admin_list_alerts(status: str = "pending", limit: int = 200, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    q = db.query(StockAlert, Product).join(Product, Product.id == StockAlert.product_id)
    if status == "pending":
        q = q.filter(StockAlert.notified_at.is_(None))
    elif status == "notified":
        q = q.filter(StockAlert.notified_at.is_not(None))
    rows = q.order_by(StockAlert.id.desc()).limit(max(1, min(limit, 1000))).all()
    summary = (
        db.query(StockAlert.product_id, Product.name_fa, func.count(StockAlert.id))
        .join(Product, Product.id == StockAlert.product_id)
        .filter(StockAlert.notified_at.is_(None))
        .group_by(StockAlert.product_id, Product.name_fa)
        .order_by(func.count(StockAlert.id).desc())
        .limit(50)
        .all()
    )
    return {
        "items": [
            {
                "id": a.id, "product_id": a.product_id, "product_name_fa": p.name_fa, "sku": p.sku,
                "channel": a.channel, "contact": a.contact, "user_id": a.user_id,
                "created_at": a.created_at.isoformat() if a.created_at else None,
                "notified_at": a.notified_at.isoformat() if a.notified_at else None,
                "available": _available(p),
            }
            for a, p in rows
        ],
        "pending_by_product": [{"product_id": pid, "name_fa": n, "count": int(c)} for pid, n, c in summary],
    }


@router.delete("/admin/stock-alerts/{alert_id}")
def admin_delete_alert(alert_id: int, db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    row = db.query(StockAlert).filter(StockAlert.id == alert_id).first()
    if not row:
        raise HTTPException(404)
    db.delete(row)
    db.commit()
    return {"ok": True}


# ---------- notifier ----------
def _send(alert: StockAlert | CategoryStockAlert, product: Product) -> bool:
    """Queue an availability notice; only queue acceptance marks the alert complete."""
    from app.config import settings
    from app.internal_auth import internal_headers
    import httpx

    sms_enabled = (
        os.environ.get("NOTIF_SMS_NON_OTP_ENABLED", "false").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    if alert.channel == "sms" and not sms_enabled:
        return False
    base = (settings.notifications_service_url or "").strip().rstrip("/")
    if not base:
        log.info("BACK_IN_STOCK devlog channel=%s to=%s product=%s sku=%s (notifications unavailable)",
                 alert.channel, _mask(alert.contact), product.id, product.sku)
        return False
    contact_hash = hashlib.sha256(alert.contact.encode("utf-8")).hexdigest()[:20]
    enabled_key = ":sms-enabled" if alert.channel == "sms" and sms_enabled else ":sms-disabled" if alert.channel == "sms" else ""
    key = f"back-in-stock:{getattr(alert, 'id', 0) or 'category'}:{product.id}:{contact_hash}{enabled_key}"
    data = {"product_name": product.name_fa, "sku": product.sku or "—",
            "product_url": f"{settings.public_base_url.rstrip('/')}/product/{product.id}"}
    payload = {"event": "back_in_stock", "data": data,
               "to": [{"channel": alert.channel, "address": alert.contact}],
               "idempotency_key": key[:160]}
    try:
        response = httpx.post(f"{base}/internal/send", json=payload, headers=internal_headers(), timeout=3.0)
        if response.status_code != 200:
            log.warning("BACK_IN_STOCK notification service returned HTTP %s", response.status_code)
            return False
        messages = response.json().get("messages") or []
        ok = any(m.get("channel") == alert.channel and m.get("status") in {"queued", "sent"} for m in messages)
        if not ok:
            log.info("BACK_IN_STOCK notification not queued channel=%s product=%s", alert.channel, product.id)
        return ok
    except Exception as exc:  # noqa: BLE001 - availability alerts never break catalog writes
        log.warning("BACK_IN_STOCK notification unavailable: %s", type(exc).__name__)
        return False


def notify_products(db: Session, product_ids) -> int:
    ids = sorted({int(i) for i in product_ids if i})
    if not ids:
        return 0
    sent = 0
    products = {p.id: p for p in db.query(Product).filter(Product.id.in_(ids)).all()}
    for pid, p in products.items():
        if not p.is_active or getattr(p, "deleted_at", None) or _available(p) <= 0:
            continue
        alerts = db.query(StockAlert).filter(StockAlert.product_id == pid, StockAlert.notified_at.is_(None)).limit(1000).all()
        for a in alerts:
            if _send(a, p):
                a.notified_at = datetime.now(timezone.utc)
                sent += 1
    if sent:
        db.commit()
    return sent


_PENDING_KEY = "stock_alert_products"


def _process_pending_alerts(bind, product_ids: tuple[int, ...], check_categories: bool) -> None:
    db = Session(bind=bind, autoflush=False)
    db.info["stock_alert_notifier"] = True
    try:
        if check_categories:
            notify_categories(db)
        if product_ids and db.query(StockAlert.id).filter(
            StockAlert.product_id.in_(product_ids), StockAlert.notified_at.is_(None)
        ).first():
            notify_products(db, product_ids)
    except Exception:
        log.exception("back-in-stock notify failed")
        db.rollback()
    finally:
        db.close()


def install() -> None:
    """Watch stock/reserved changes on any Session; notify after a successful commit."""

    @event.listens_for(Session, "before_flush")
    def _collect(session, _ctx, _inst):
        for obj in list(session.dirty) + list(session.new):
            if isinstance(obj, (Offer, Vendor, Category, Subcategory, ProductSubcategoryLink, CategoryStockAlert)):
                session.info["check_category_stock"] = True
            if isinstance(obj, Product):
                from sqlalchemy import inspect as sa_inspect
                st = sa_inspect(obj)
                is_new = obj in session.new
                changed = is_new
                for attr in ("stock", "reserved", "is_active", "deleted_at"):
                    try:
                        if st.attrs[attr].history.has_changes():
                            changed = True
                    except KeyError:
                        pass
                if changed:
                    def previous(name: str, default):
                        if is_new:
                            return default
                        history = st.attrs[name].history
                        return history.deleted[0] if history.deleted else getattr(obj, name, default)

                    old_stock = int(previous("stock", 0) or 0)
                    old_reserved = int(previous("reserved", 0) or 0)
                    old_active = bool(previous("is_active", False))
                    old_deleted = previous("deleted_at", None)
                    was_available = old_active and old_deleted is None and old_stock - old_reserved > 0
                    is_available = (
                        bool(obj.is_active) and getattr(obj, "deleted_at", None) is None
                        and _available(obj) > 0
                    )
                    if not was_available and is_available:
                        if obj.id:
                            session.info.setdefault(_PENDING_KEY, set()).add(obj.id)
                        session.info["check_category_stock"] = True

    @event.listens_for(Session, "after_flush")
    def _collect_new_ids(session, _ctx):
        for obj in session.new:
            if (isinstance(obj, Product) and obj.id and bool(obj.is_active)
                    and getattr(obj, "deleted_at", None) is None and _available(obj) > 0):
                session.info.setdefault(_PENDING_KEY, set()).add(obj.id)

    @event.listens_for(Session, "after_commit")
    def _after_commit(session):
        ids = session.info.pop(_PENDING_KEY, None)
        categories = session.info.pop("check_category_stock", False)
        if (not ids and not categories) or session.info.get("stock_alert_notifier"):
            return
        bind = session.get_bind()
        try:
            _stock_alert_pool.submit(_process_pending_alerts, bind, tuple(sorted(ids or ())), bool(categories))
        except RuntimeError:  # interpreter shutting down
            log.warning("back-in-stock notifier is shutting down; alerts remain pending")

    @event.listens_for(Session, "after_rollback")
    def _after_rollback(session):
        session.info.pop(_PENDING_KEY, None)
        session.info.pop("check_category_stock", None)
