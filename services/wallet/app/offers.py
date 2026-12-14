"""Manually priced platform offers purchased through the wallet ledger."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.ledger import (
    IdempotencyConflict,
    InsufficientBalance,
    InvalidHoldState,
    InvalidTransaction,
    PostingSpec,
    capture_hold,
    create_hold,
    post_txn,
    release_hold,
    write_audit,
)
from app.order_payments import refund_destination_for_allocation
from app.models import OfferPurchase, OfferPurchaseDecision, PlatformOffer, WalletHold, WalletTransaction
from app.security import get_auth_payload, require_admin, require_customer


router = APIRouter(tags=["wallet platform offers"])
HOLDING_STATUSES = ("held", "paid", "fulfilling", "fulfilled")
HOLDER_TYPES = {"customer", "vendor", "creator"}


class OfferCreateIn(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z0-9][A-Z0-9_-]+$")
    title_fa: str = Field(min_length=2, max_length=180)
    description_fa: str = Field(default="", max_length=4000)
    holder_types: list[Literal["customer", "vendor", "creator"]] = Field(min_length=1, max_length=3)
    price_toman: int = Field(gt=0)
    starts_at: datetime
    ends_at: datetime
    capacity: int | None = Field(default=None, gt=0)
    per_holder_limit: int | None = Field(default=None, gt=0)
    fulfillment_type: Literal["manual"] = "manual"
    fulfillment_config_json: dict = Field(default_factory=dict)
    requires_approval: bool = True
    active: bool = False

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("تاریخ‌ها باید همراه منطقهٔ زمانی باشند.")
        return value.astimezone(timezone.utc)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("title_fa", "description_fa")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class OfferActiveIn(BaseModel):
    active: bool


class OfferDecisionIn(BaseModel):
    action: Literal["start", "fulfill", "reject"]
    fulfillment_ref: str | None = Field(default=None, max_length=160)
    reason_fa: str = Field(default="", max_length=1000)


class OfferError(Exception):
    def __init__(self, status_code: int, code: str, message_fa: str):
        self.status_code = status_code
        self.code = code
        self.message_fa = message_fa
        super().__init__(message_fa)


def _fail(status_code: int, code: str, message_fa: str) -> None:
    raise OfferError(status_code, code, message_fa)


def _offers_enabled(holder_type: str | None = None) -> None:
    if not settings.feature_wallet or not settings.feature_wallet_offers:
        raise HTTPException(503, detail={"code": "wallet_offers_unavailable", "message_fa": "خدمات کیف پول فعلاً در دسترس نیست."})
    if holder_type == "vendor" and not settings.feature_wallet_vendor:
        raise HTTPException(503, detail={"code": "wallet_offers_unavailable", "message_fa": "خدمات کیف پول فروشنده فعلاً در دسترس نیست."})
    if holder_type == "creator" and not settings.feature_wallet_creator:
        raise HTTPException(503, detail={"code": "wallet_offers_unavailable", "message_fa": "خدمات کیف پول تولیدکننده فعلاً در دسترس نیست."})


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _active_at(offer: PlatformOffer, now: datetime) -> bool:
    current = _as_utc(now)
    return bool(offer.active and _as_utc(offer.starts_at) <= current < _as_utc(offer.ends_at))


def _offer_out(offer: PlatformOffer, *, sold: int = 0) -> dict:
    return {
        "id": int(offer.id),
        "code": offer.code,
        "title_fa": offer.title_fa,
        "description_fa": offer.description_fa,
        "holder_types": list(offer.holder_types or []),
        "price_toman": int(offer.price_toman),
        "starts_at": _as_utc(offer.starts_at).isoformat(),
        "ends_at": _as_utc(offer.ends_at).isoformat(),
        "capacity": offer.capacity,
        "sold": int(sold),
        "remaining_capacity": None if offer.capacity is None else max(0, int(offer.capacity) - int(sold)),
        "per_holder_limit": offer.per_holder_limit,
        "fulfillment_type": offer.fulfillment_type,
        "requires_approval": bool(offer.requires_approval),
        "active": bool(offer.active),
        "created_at": _as_utc(offer.created_at).isoformat() if offer.created_at else None,
    }


def _purchase_out(db: Session, row: OfferPurchase) -> dict:
    offer = db.get(PlatformOffer, row.offer_id)
    return {
        "id": int(row.id),
        "offer_id": int(row.offer_id),
        "offer_code": offer.code if offer else "",
        "offer_title_fa": offer.title_fa if offer else "",
        "holder_type": row.holder_type,
        "holder_id": row.holder_id,
        "price_toman": int(row.price_toman_snapshot),
        "status": row.status,
        "fulfillment_ref": row.fulfillment_ref,
        "decision_note_fa": row.decision_note_fa,
        "created_at": _as_utc(row.created_at).isoformat() if row.created_at else None,
        "decided_at": _as_utc(row.decided_at).isoformat() if row.decided_at else None,
    }


def _used_capacity(db: Session, offer_id: int) -> int:
    return int(db.scalar(select(func.count(OfferPurchase.id)).where(
        OfferPurchase.offer_id == offer_id,
        OfferPurchase.status.in_(HOLDING_STATUSES),
    )) or 0)


def _list_holder_offers(db: Session, holder_type: str, holder_id: str) -> dict:
    _offers_enabled(holder_type)
    if holder_type not in HOLDER_TYPES:
        raise HTTPException(422, detail={"code": "invalid_offer_holder", "message_fa": "نوع دارندهٔ پیشنهاد معتبر نیست."})
    now = datetime.now(timezone.utc)
    rows = db.execute(select(PlatformOffer).where(PlatformOffer.active.is_(True))
                      .order_by(PlatformOffer.starts_at.asc(), PlatformOffer.id.asc()).limit(250)).scalars().all()
    offers = []
    for offer in rows:
        if holder_type not in (offer.holder_types or []) or not _active_at(offer, now):
            continue
        sold = _used_capacity(db, offer.id)
        if offer.capacity is not None and sold >= int(offer.capacity):
            continue
        offers.append(_offer_out(offer, sold=sold))
    purchases = db.execute(select(OfferPurchase).where(
        OfferPurchase.holder_type == holder_type,
        OfferPurchase.holder_id == str(holder_id),
    ).order_by(OfferPurchase.id.desc()).limit(100)).scalars().all()
    return {"offers": offers, "purchases": [_purchase_out(db, row) for row in purchases]}


def _request_hash(offer_id: int, holder_type: str, holder_id: str) -> str:
    payload = {"offer_id": int(offer_id), "holder_type": holder_type, "holder_id": holder_id}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def buy_offer(
    db: Session,
    *,
    offer_id: int,
    holder_type: str,
    holder_id: str,
    idempotency_key: str,
    now: datetime | None = None,
) -> OfferPurchase:
    _offers_enabled(holder_type)
    if holder_type not in HOLDER_TYPES or not holder_id or len(holder_id) > 128:
        _fail(422, "invalid_offer_holder", "مشخصات دارندهٔ کیف معتبر نیست.")
    if not idempotency_key or len(idempotency_key) > 200:
        _fail(422, "idempotency_key_required", "کلید تکرارنشدن درخواست الزامی است.")
    now = now or datetime.now(timezone.utc)
    request_hash = _request_hash(offer_id, holder_type, holder_id)

    with db.begin_nested():
        offer = db.execute(select(PlatformOffer).where(PlatformOffer.id == offer_id).with_for_update()).scalar_one_or_none()
        if offer is None:
            _fail(404, "platform_offer_not_found", "این پیشنهاد پیدا نشد.")

        previous = db.execute(select(OfferPurchase).where(
            OfferPurchase.holder_type == holder_type,
            OfferPurchase.holder_id == str(holder_id),
            OfferPurchase.idempotency_key == idempotency_key,
        ).with_for_update()).scalar_one_or_none()
        if previous is not None:
            if previous.request_hash != request_hash:
                _fail(409, "idempotency_conflict", "این کلید قبلاً برای خرید دیگری استفاده شده است.")
            return previous

        if holder_type not in (offer.holder_types or []):
            _fail(404, "platform_offer_not_found", "این پیشنهاد برای حساب شما در دسترس نیست.")
        if not _active_at(offer, now):
            _fail(409, "platform_offer_inactive", "مهلت خرید این پیشنهاد تمام شده یا هنوز شروع نشده است.")
        if offer.per_holder_limit is not None:
            holder_count = int(db.scalar(select(func.count(OfferPurchase.id)).where(
                OfferPurchase.offer_id == offer.id,
                OfferPurchase.holder_type == holder_type,
                OfferPurchase.holder_id == str(holder_id),
                OfferPurchase.status.in_(HOLDING_STATUSES),
            )) or 0)
            if holder_count >= int(offer.per_holder_limit):
                _fail(409, "platform_offer_holder_limit", "سقف خرید این پیشنهاد برای حساب شما تکمیل شده است.")
        sold = _used_capacity(db, offer.id)
        if offer.capacity is not None and sold >= int(offer.capacity):
            _fail(409, "platform_offer_sold_out", "ظرفیت این پیشنهاد تکمیل شده است.")

        request_digest = hashlib.sha256(f"{holder_type}:{holder_id}:{idempotency_key}".encode()).hexdigest()
        hold_key = "platform-offer-hold:" + hashlib.sha256(
            f"{holder_type}:{holder_id}:{idempotency_key}".encode()
        ).hexdigest()
        hold = create_hold(
            db,
            holder_type=holder_type,
            holder_id=holder_id,
            purpose="offer",
            amount_toman=int(offer.price_toman),
            idempotency_key=hold_key,
            expires_at=now + timedelta(minutes=5),
            ref_id=f"offer:{offer.id}:purchase:{request_digest}",
            actor=f"wallet:{holder_type}:{holder_id}",
        )
        capture_hold(db, hold.id)
        sale_txn = post_txn(
            db,
            "platform_offer_sale",
            [
                PostingSpec("system", "order_clearing", "clearing", -int(offer.price_toman)),
                PostingSpec("system", "platform_revenue", "revenue", int(offer.price_toman)),
            ],
            f"platform-offer-sale:{request_digest}",
            ref_type="offer_purchase",
            ref_id=f"{offer.id}:{request_digest}",
            holder_type=holder_type,
            holder_id=holder_id,
            actor=f"system:platform-offer:{holder_type}",
        )
        purchase = OfferPurchase(
            offer_id=offer.id,
            holder_type=holder_type,
            holder_id=str(holder_id),
            price_toman_snapshot=int(offer.price_toman),
            hold_id=hold.id,
            txn_id=sale_txn.id,
            status="paid",
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        db.add(purchase)
        db.flush()
        write_audit(db, actor_type="user", actor_id=holder_id, action="platform_offer.purchased",
                    entity="offer_purchase", entity_id=purchase.id,
                    after={"offer_id": offer.id, "holder_type": holder_type,
                           "price_toman": int(offer.price_toman), "status": purchase.status})
        return purchase


def _refund_purchase(db: Session, row: OfferPurchase, *, actor: str, reason_fa: str) -> WalletTransaction:
    hold = db.execute(select(WalletHold).where(WalletHold.id == row.hold_id).with_for_update()).scalar_one()
    if hold.status == "active":
        txn = release_hold(db, hold.id)
    elif hold.status == "captured":
        now = datetime.now(timezone.utc)
        postings = []
        for item in hold.allocation_json:
            destination = refund_destination_for_allocation(
                db, holder_type=row.holder_type, holder_id=row.holder_id,
                account_id=int(item["account_id"]),
                source_lot_id=int(item["lot_id"]) if item.get("lot_id") is not None else None,
                amount_toman=int(item["amount_toman"]), now=now,
            )
            postings.append(PostingSpec(
                destination["holder_type"], destination["holder_id"], destination["bucket"],
                int(item["amount_toman"]), destination.get("lot_id"),
            ))
        postings.append(PostingSpec("system", "platform_revenue", "revenue", -int(row.price_toman_snapshot)))
        txn = post_txn(
            db,
            "platform_offer_refund",
            postings,
            f"platform-offer-refund:{row.id}",
            ref_type="offer_purchase",
            ref_id=row.id,
            holder_type=row.holder_type,
            holder_id=row.holder_id,
            actor=actor,
            note_fa=reason_fa,
        )
    else:
        _fail(409, "offer_purchase_not_refundable", "وضعیت رزرو خرید اجازهٔ بازپرداخت نمی‌دهد.")
    return txn


def _decision_hash(purchase_id: int, action: str, fulfillment_ref: str | None, reason_fa: str) -> str:
    payload = {
        "purchase_id": int(purchase_id),
        "action": action,
        "fulfillment_ref": fulfillment_ref,
        "reason_fa": reason_fa.strip(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def decide_purchase(db: Session, *, purchase_id: int, action: str, actor: str,
                    idempotency_key: str, fulfillment_ref: str | None = None,
                    reason_fa: str = "") -> OfferPurchase:
    _offers_enabled()
    if not idempotency_key or len(idempotency_key) < 8 or len(idempotency_key) > 200:
        _fail(422, "idempotency_key_required", "کلید تکرارنشدن درخواست الزامی است.")
    request_hash = _decision_hash(purchase_id, action, fulfillment_ref, reason_fa)
    with db.begin_nested():
        row = db.execute(select(OfferPurchase).where(OfferPurchase.id == purchase_id).with_for_update()).scalar_one_or_none()
        if row is None:
            _fail(404, "offer_purchase_not_found", "درخواست خرید پیدا نشد.")
        replay = db.execute(select(OfferPurchaseDecision).where(
            OfferPurchaseDecision.purchase_id == purchase_id,
            OfferPurchaseDecision.idempotency_key == idempotency_key,
        ).with_for_update()).scalar_one_or_none()
        if replay is not None:
            if replay.request_hash != request_hash:
                _fail(409, "idempotency_conflict", "این کلید قبلاً برای تصمیم دیگری استفاده شده است.")
            return row
        before = {"status": row.status, "fulfillment_ref": row.fulfillment_ref}
        if action == "start":
            if row.status != "paid":
                _fail(409, "invalid_offer_purchase_state", "فقط خرید پرداخت‌شده را می‌توان وارد صف اجرا کرد.")
            row.status = "fulfilling"
        elif action == "fulfill":
            if row.status not in {"paid", "fulfilling"}:
                _fail(409, "invalid_offer_purchase_state", "این خرید آمادهٔ تکمیل نیست.")
            row.status = "fulfilled"
            row.fulfillment_ref = fulfillment_ref or row.fulfillment_ref
            row.decided_at = datetime.now(timezone.utc)
        elif action == "reject":
            if row.status not in {"held", "paid", "fulfilling"}:
                _fail(409, "invalid_offer_purchase_state", "این خرید قبلاً نهایی شده است.")
            refund = _refund_purchase(db, row, actor=actor, reason_fa=reason_fa)
            row.status = "refunded"
            row.refund_txn_id = refund.id
            row.decision_note_fa = reason_fa.strip()
            row.decided_at = datetime.now(timezone.utc)
        else:
            _fail(422, "invalid_offer_purchase_action", "عملیات درخواست معتبر نیست.")
        if action != "reject" and reason_fa.strip():
            row.decision_note_fa = reason_fa.strip()
        db.add(OfferPurchaseDecision(
            purchase_id=purchase_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            action=action,
        ))
        write_audit(db, actor_type="admin", actor_id=actor, action=f"platform_offer_purchase.{action}",
                    entity="offer_purchase", entity_id=row.id, before=before,
                    after={"status": row.status, "fulfillment_ref": row.fulfillment_ref,
                           "refund_txn_id": row.refund_txn_id})
        db.flush()
        return row


def _offer_http_error(exc: OfferError) -> None:
    raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": exc.message_fa})


def _customer_id(payload: dict) -> str:
    try:
        return str(int(payload.get("sub")))
    except (TypeError, ValueError):
        raise HTTPException(401, detail="Invalid customer identity")


@router.get("/me/offers")
def customer_offers(db: Session = Depends(get_db), payload: dict = Depends(require_customer)):
    return _list_holder_offers(db, "customer", _customer_id(payload))


@router.post("/me/offers/{offer_id}/purchase")
def customer_purchase_offer(offer_id: int,
                            idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
                            db: Session = Depends(get_db), payload: dict = Depends(require_customer)):
    holder_id = _customer_id(payload)
    try:
        row = buy_offer(db, offer_id=offer_id, holder_type="customer", holder_id=holder_id,
                        idempotency_key=idempotency_key)
        db.commit()
        db.refresh(row)
        return _purchase_out(db, row)
    except OfferError as exc:
        db.rollback()
        _offer_http_error(exc)
    except (IdempotencyConflict, InsufficientBalance, InvalidHoldState, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": str(exc)}) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "offer_purchase_conflict", "message_fa": "خرید هم‌زمان دیگری ثبت شده است؛ دوباره تلاش کنید."}) from exc


@router.get("/internal/holders/{holder_type}/{holder_id}/offers")
def internal_holder_offers(holder_type: str, holder_id: str, db: Session = Depends(get_db)):
    return _list_holder_offers(db, holder_type, holder_id)


@router.post("/internal/holders/{holder_type}/{holder_id}/offers/{offer_id}/purchase")
def internal_holder_purchase_offer(holder_type: str, holder_id: str, offer_id: int,
                                   idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
                                  db: Session = Depends(get_db)):
    try:
        row = buy_offer(db, offer_id=offer_id, holder_type=holder_type, holder_id=holder_id,
                        idempotency_key=idempotency_key)
        db.commit()
        db.refresh(row)
        return _purchase_out(db, row)
    except OfferError as exc:
        db.rollback()
        _offer_http_error(exc)
    except (IdempotencyConflict, InsufficientBalance, InvalidHoldState, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": str(exc)}) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "offer_purchase_conflict", "message_fa": "خرید هم‌زمان دیگری ثبت شده است؛ دوباره تلاش کنید."}) from exc


@router.get("/admin/platform-offers")
def admin_platform_offers(db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    _offers_enabled()
    rows = db.execute(select(PlatformOffer).order_by(PlatformOffer.id.desc()).limit(250)).scalars().all()
    return {"offers": [_offer_out(row, sold=_used_capacity(db, row.id)) for row in rows]}


@router.post("/admin/platform-offers")
def admin_create_platform_offer(body: OfferCreateIn, db: Session = Depends(get_db),
                                admin: dict = Depends(require_admin)):
    _offers_enabled()
    if len(set(body.holder_types)) != len(body.holder_types):
        raise HTTPException(422, detail={"code": "duplicate_offer_holder", "message_fa": "نوع دارنده نباید تکراری باشد."})
    if body.ends_at <= body.starts_at:
        raise HTTPException(422, detail={"code": "invalid_offer_window", "message_fa": "پایان مهلت باید بعد از شروع آن باشد."})
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    row = PlatformOffer(
        code=body.code,
        title_fa=body.title_fa,
        description_fa=body.description_fa,
        holder_types=body.holder_types,
        price_toman=body.price_toman,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        capacity=body.capacity,
        per_holder_limit=body.per_holder_limit,
        fulfillment_type=body.fulfillment_type,
        fulfillment_config_json=body.fulfillment_config_json,
        requires_approval=body.requires_approval,
        active=body.active,
        created_by=actor,
    )
    try:
        db.add(row)
        db.flush()
        write_audit(db, actor_type="admin", actor_id=actor, action="platform_offer.created",
                    entity="platform_offer", entity_id=row.id,
                    after={"code": row.code, "holder_types": row.holder_types,
                           "price_toman": row.price_toman, "active": row.active})
        db.commit()
        db.refresh(row)
        return _offer_out(row)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "platform_offer_code_conflict", "message_fa": "این کد پیشنهاد قبلاً ثبت شده است."}) from exc


@router.put("/admin/platform-offers/{offer_id}/active")
def admin_set_platform_offer_active(offer_id: int, body: OfferActiveIn,
                                    db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    _offers_enabled()
    row = db.execute(select(PlatformOffer).where(PlatformOffer.id == offer_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, detail={"code": "platform_offer_not_found", "message_fa": "این پیشنهاد پیدا نشد."})
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    before = {"active": bool(row.active)}
    row.active = body.active
    write_audit(db, actor_type="admin", actor_id=actor,
                action="platform_offer.activated" if row.active else "platform_offer.deactivated",
                entity="platform_offer", entity_id=row.id, before=before, after={"active": row.active})
    db.commit()
    db.refresh(row)
    return _offer_out(row, sold=_used_capacity(db, row.id))


@router.get("/admin/offer-purchases")
def admin_offer_purchases(status: str | None = Query(default=None, pattern="^(held|paid|fulfilling|fulfilled|rejected|refunded)$"),
                          limit: int = Query(default=100, ge=1, le=500),
                          db: Session = Depends(get_db), _admin: dict = Depends(require_admin)):
    _offers_enabled()
    query = select(OfferPurchase).order_by(OfferPurchase.id.desc()).limit(limit)
    if status:
        query = query.where(OfferPurchase.status == status)
    rows = db.execute(query).scalars().all()
    return {"purchases": [_purchase_out(db, row) for row in rows]}


@router.put("/admin/offer-purchases/{purchase_id}/decision")
def admin_decide_offer_purchase(purchase_id: int, body: OfferDecisionIn,
                                idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
                                db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    actor = str(admin.get("sub") or admin.get("email") or "admin")[:128]
    try:
        row = decide_purchase(db, purchase_id=purchase_id, action=body.action, actor=actor,
                              idempotency_key=idempotency_key,
                              fulfillment_ref=body.fulfillment_ref, reason_fa=body.reason_fa)
        db.commit()
        db.refresh(row)
        return _purchase_out(db, row)
    except OfferError as exc:
        db.rollback()
        _offer_http_error(exc)
    except (IdempotencyConflict, InsufficientBalance, InvalidHoldState, InvalidTransaction) as exc:
        db.rollback()
        raise HTTPException(exc.status_code, detail={"code": exc.code, "message_fa": str(exc)}) from exc
