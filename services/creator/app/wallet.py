"""Creator wallet proxy and encrypted payout-account management."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.completion import require_verified_email
from app.config import settings
from app.db import get_db
from app.models import CreatorPayoutAccount, Decision, Profile
from app import notify_client
from app.security import require_roles

router = APIRouter(tags=["creator wallet"])
creator = require_roles("content_creator")


class PayoutAccountIn(BaseModel):
    iban: str = Field(min_length=24, max_length=34)
    holder_name: str = Field(min_length=2, max_length=255)
    bank_name: str = Field(default="", max_length=128)


class WithdrawalIn(BaseModel):
    amount_toman: int = Field(gt=0)
    idempotency_key: str = Field(min_length=8, max_length=200)


class InternalWithdrawalStatusIn(BaseModel):
    holder_id: int = Field(gt=0)
    withdrawal_id: int = Field(gt=0)
    amount_toman: int = Field(gt=0)
    status: str = Field(min_length=1, max_length=24)
    status_fa: str = Field(min_length=1, max_length=160)
    reason_fa: str = Field(default="", max_length=1000)
    variant: str = Field(default="", max_length=32)
    idempotency_key: str = Field(min_length=8, max_length=160)


def _profile(db: Session, user: dict) -> Profile:
    user_id = int(user["sub"])
    require_verified_email(user_id)
    row = db.scalar(select(Profile).where(Profile.user_id == user_id))
    if not row or row.status != "approved":
        raise HTTPException(403, detail={"code": "creator_not_approved", "message_fa": "ابتدا پروفایل تولیدکننده باید تأیید شود."})
    return row


def _key() -> Fernet:
    secret = (settings.creator_data_key or "").strip()
    if len(secret) < 16:
        raise HTTPException(503, detail={"code": "creator_data_key_missing", "message_fa": "ذخیرهٔ امن اطلاعات بانکی فعلاً در دسترس نیست."})
    derived = base64.urlsafe_b64encode(hashlib.sha256(b"creator-payout-v1:" + secret.encode()).digest())
    return Fernet(derived)


def _normalize_iban(raw: str) -> str:
    digit_translation = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    value = re.sub(r"[\s-]", "", (raw or "").translate(digit_translation)).upper()
    if value and not value.startswith("IR"):
        value = "IR" + value
    return value


def _valid_iban(value: str) -> bool:
    if not re.fullmatch(r"IR\d{24}", value or ""):
        return False
    moved = value[4:] + value[:4]
    digits = "".join(str(int(char, 36)) for char in moved)
    return int(digits) % 97 == 1


def _mask_iban(last4: str) -> str:
    return f"IR•••• •••• •••• •••• •••• {last4}" if last4 else ""


def _account_out(row: CreatorPayoutAccount | None) -> dict:
    return {"iban_masked": _mask_iban(row.iban_last4) if row else "",
            "holder_name": row.holder_name if row else "", "bank_name": row.bank_name if row else ""}


def _wallet_call(method: str, path: str, *, params: dict | None = None, body: dict | None = None,
                 extra_headers: dict[str, str] | None = None):
    base = (settings.wallet_service_url or "").strip().rstrip("/")
    if not base or not settings.internal_api_token:
        raise HTTPException(503, detail={"code": "wallet_unavailable", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست."})
    try:
        response = httpx.request(method, base + path,
                                 headers={**(extra_headers or {}), "X-Internal-Token": settings.internal_api_token},
                                 params=params, json=body, timeout=10)
    except httpx.RequestError as exc:
        raise HTTPException(503, detail={"code": "wallet_unavailable", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست."}) from exc
    try:
        data = response.json()
    except ValueError:
        data = None
    if not response.is_success:
        detail = data.get("detail") if isinstance(data, dict) else None
        raise HTTPException(response.status_code if response.status_code < 500 else 503,
                            detail=detail or {"code": "wallet_request_failed", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست."})
    return data


def _wallet_enabled():
    if not settings.feature_wallet or not settings.feature_wallet_creator:
        raise HTTPException(503, detail={"code": "wallet_unavailable", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست."})


def _wallet_offers_enabled():
    if not (settings.feature_wallet and settings.feature_wallet_creator and settings.feature_wallet_offers):
        raise HTTPException(503, detail={"code": "wallet_offers_unavailable", "message_fa": "خدمات کیف پول فعلاً در دسترس نیست."})


@router.get("/me/wallet")
def my_wallet(db: Session = Depends(get_db), user=Depends(creator)):
    profile = _profile(db, user)
    _wallet_enabled()
    result = _wallet_call("GET", f"/internal/holders/creator/{profile.user_id}/finance")
    account = db.query(CreatorPayoutAccount).filter_by(profile_id=profile.id).first()
    result["payout_account"] = _account_out(account)
    return result


@router.get("/me/wallet/statement")
def my_wallet_statement(
    year: int = Query(..., ge=1300, le=1600),
    month: int = Query(..., ge=1, le=12),
    db: Session = Depends(get_db),
    user=Depends(creator),
):
    profile = _profile(db, user)
    _wallet_enabled()
    return _wallet_call(
        "GET", f"/internal/holders/creator/{profile.user_id}/statement",
        params={"year": year, "month": month},
    )


@router.get("/me/wallet/offers")
def my_platform_offers(db: Session = Depends(get_db), user=Depends(creator)):
    profile = _profile(db, user)
    _wallet_offers_enabled()
    return _wallet_call("GET", f"/internal/holders/creator/{profile.user_id}/offers")


@router.post("/me/wallet/offers/{offer_id}/purchase")
def buy_platform_offer(offer_id: int,
                       idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
                       db: Session = Depends(get_db), user=Depends(creator)):
    profile = _profile(db, user)
    _wallet_offers_enabled()
    return _wallet_call("POST", f"/internal/holders/creator/{profile.user_id}/offers/{offer_id}/purchase",
                        extra_headers={"Idempotency-Key": idempotency_key})


@router.post("/me/wallet/withdrawals")
def request_withdrawal(body: WithdrawalIn, db: Session = Depends(get_db), user=Depends(creator)):
    profile = _profile(db, user)
    _wallet_enabled()
    return _wallet_call("POST", f"/internal/holders/creator/{profile.user_id}/withdrawals", body={
        "amount_toman": body.amount_toman,
        "requested_by": str(user.get("sub") or ""),
        "idempotency_key": body.idempotency_key,
    })


@router.get("/me/wallet/payout-account")
def get_payout_account(db: Session = Depends(get_db), user=Depends(creator)):
    profile = _profile(db, user)
    _wallet_enabled()
    return _account_out(db.query(CreatorPayoutAccount).filter_by(profile_id=profile.id).first())


@router.put("/me/wallet/payout-account")
def put_payout_account(body: PayoutAccountIn, db: Session = Depends(get_db), user=Depends(creator)):
    profile = _profile(db, user)
    _wallet_enabled()
    iban = _normalize_iban(body.iban)
    if not _valid_iban(iban):
        raise HTTPException(422, detail={"code": "invalid_iban", "message_fa": "شمارهٔ شبا معتبر نیست."})
    crypto = _key()
    row = db.query(CreatorPayoutAccount).filter_by(profile_id=profile.id).first()
    if row is None:
        row = CreatorPayoutAccount(profile_id=profile.id)
        db.add(row)
    row.iban_enc = crypto.encrypt(iban.encode()).decode()
    row.iban_last4 = iban[-4:]
    row.holder_name = body.holder_name.strip()
    row.bank_name = body.bank_name.strip()
    db.add(Decision(entity="payout_account", entity_id=profile.id, actor=int(user["sub"]),
                    action="updated", reason="Creator payout account updated"))
    db.commit()
    return _account_out(row)


@router.get("/internal/payout-accounts")
def internal_payout_accounts(request: Request, creator_ids: str = Query(..., max_length=2000),
                             db: Session = Depends(get_db)):
    _wallet_enabled()
    expected = (settings.internal_api_token or "").strip()
    presented = (request.headers.get("X-Internal-Token") or "").strip() if request else ""
    if not expected or not presented or not hmac.compare_digest(expected.encode(), presented.encode()):
        raise HTTPException(403)
    try:
        ids = sorted({int(value) for value in creator_ids.split(",") if value.strip()})[:500]
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "bad_ids"}) from exc
    profiles = db.query(Profile).filter(Profile.user_id.in_(ids)).all()
    out = {}
    for profile in profiles:
        row = db.query(CreatorPayoutAccount).filter_by(profile_id=profile.id).first()
        iban = ""
        if row and row.iban_enc:
            try:
                iban = _key().decrypt(row.iban_enc.encode()).decode()
            except (InvalidToken, HTTPException):
                iban = ""
        out[str(profile.user_id)] = {"holder_name": row.holder_name if row else "",
                                     "bank_name": row.bank_name if row else "", "iban": iban}
        db.add(Decision(entity="payout_account", entity_id=profile.id, actor=0,
                        action="read_for_payout", reason="Wallet payout CSV"))
    db.commit()
    return {"accounts": out}


@router.post("/internal/wallet/withdrawal-status")
def internal_wallet_withdrawal_status(body: InternalWithdrawalStatusIn, request: Request,
                                      db: Session = Depends(get_db)):
    expected = (settings.internal_api_token or "").strip()
    presented = (request.headers.get("X-Internal-Token") or "").strip()
    if not expected or not presented or not hmac.compare_digest(expected.encode(), presented.encode()):
        raise HTTPException(403)
    existing = db.query(Decision).filter(Decision.idempotency_key == body.idempotency_key).first()
    if existing:
        return {"ok": True, "duplicate": True}
    profile = db.scalar(select(Profile).where(Profile.user_id == body.holder_id).with_for_update())
    if profile is None:
        raise HTTPException(404, detail={"code": "creator_not_found"})
    summary = f"برداشت #{body.withdrawal_id}، {body.amount_toman} تومان: {body.status_fa}"
    if body.reason_fa.strip():
        summary += f"؛ {body.reason_fa.strip()}"
    db.add(Decision(entity=Profile.__tablename__, entity_id=profile.id, actor=0,
                    action="withdrawal_status", reason=summary[:4000],
                    idempotency_key=body.idempotency_key))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"ok": True, "duplicate": True}
    notify_client.withdrawal_status(user_id=int(profile.user_id), data={
        "withdrawal_id": body.withdrawal_id,
        "amount_toman": body.amount_toman,
        "status_fa": body.status_fa,
        "reason": body.reason_fa,
        "variant": body.variant or body.status,
    }, key=body.idempotency_key)
    return {"ok": True}
