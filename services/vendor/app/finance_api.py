"""Phase 3b: seller «مالی» (proxied from the payments ledger) + payout accounts for the payout CSV."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import core, kyc, notify, selling
from app.config import settings
from app.db import get_db
from app.main import require_approved
from app.models import VendorPayoutAccount, VendorProfile
from app.security import get_auth_payload

router = APIRouter()


def _wallet_enabled() -> bool:
    return bool(settings.feature_wallet and settings.feature_wallet_vendor)


class WithdrawalIn(BaseModel):
    amount_toman: int = Field(gt=0)
    idempotency_key: str = Field(min_length=8, max_length=200)


class WalletWithdrawalStatusIn(BaseModel):
    holder_id: str = Field(min_length=1, max_length=64)
    withdrawal_id: int = Field(gt=0)
    amount_toman: int = Field(gt=0)
    status: str = Field(min_length=1, max_length=24)
    status_fa: str = Field(min_length=1, max_length=160)
    reason_fa: str = Field(default="", max_length=1000)
    variant: str = Field(default="", max_length=32)
    idempotency_key: str = Field(min_length=8, max_length=160)


def _wallet_offers_enabled() -> None:
    if not (settings.feature_wallet and settings.feature_wallet_vendor and settings.feature_wallet_offers):
        raise HTTPException(503, detail={"code": "wallet_offers_unavailable", "message_fa": "خدمات کیف پول فعلاً در دسترس نیست."})


@router.get("/finance")
def my_finance(channel: Literal["retail", "wholesale"] | None = None, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    if not p.catalog_vendor_id:
        raise HTTPException(409, detail={"code": "not_synced", "message_fa": "حساب فروشندگی هنوز در فروشگاه ثبت نشده است."})
    params = {"channel": channel} if channel else {}
    if _wallet_enabled():
        code, data = core.request("GET", settings.wallet_service_url,
            f"/internal/holders/vendor/{p.catalog_vendor_id}/finance")
        if channel and code == 200 and isinstance(data, dict):
            data["entries"] = [x for x in data.get("entries") or [] if x.get("channel") in (None, channel)]
    else:
        path = f"/internal/vendors/{p.catalog_vendor_id}/finance"
        code, data = core.request("GET", settings.payments_service_url, path, **({"params": params} if params else {}))
    if code != 200 or not isinstance(data, dict):
        raise HTTPException(502, detail={"code": "core_error", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست؛ کمی بعد دوباره تلاش کنید."})
    acct = db.query(VendorPayoutAccount).filter(VendorPayoutAccount.profile_id == p.id).first()
    data["payout_account"] = {"iban_masked": kyc.mask_iban(acct.iban_last4) if acct and acct.iban_last4 else "",
                              "holder_name": acct.holder_name if acct else "", "bank_name": acct.bank_name if acct else ""}
    return data


@router.get("/finance/statement")
def my_wallet_statement(
    year: int = Query(..., ge=1300, le=1600),
    month: int = Query(..., ge=1, le=12),
    p: VendorProfile = Depends(require_approved),
):
    if not _wallet_enabled():
        raise HTTPException(503, detail={"code": "wallet_unavailable", "message_fa": "صورت‌حساب کیف پول فعلاً در دسترس نیست."})
    if not p.catalog_vendor_id:
        raise HTTPException(409, detail={"code": "not_synced", "message_fa": "حساب فروشندگی هنوز آماده نیست."})
    code, data = core.request(
        "GET", settings.wallet_service_url,
        f"/internal/holders/vendor/{p.catalog_vendor_id}/statement",
        params={"year": year, "month": month},
    )
    if code != 200 or not isinstance(data, dict):
        detail = data.get("detail") if isinstance(data, dict) else None
        raise HTTPException(code if code < 500 else 503, detail=detail or {
            "code": "wallet_statement_unavailable", "message_fa": "صورت‌حساب فعلاً در دسترس نیست."
        })
    return data


@router.get("/internal/vendors/{vendor_id}/deposit-payable")
def vendor_deposit_payable(vendor_id: int, user_id: int = Query(..., gt=0), db: Session = Depends(get_db)):
    """Only the approved owner may start a gateway deposit for this catalog vendor account."""
    p = db.query(VendorProfile).filter(VendorProfile.catalog_vendor_id == vendor_id).first()
    if not p or p.user_id != user_id or p.status != "approved":
        raise HTTPException(404, detail={"code": "vendor_deposit_not_found"})
    return {"payable": True, "vendor_id": int(vendor_id), "user_id": int(user_id)}


@router.post("/finance/withdrawals")
def request_withdrawal(body: WithdrawalIn, p: VendorProfile = Depends(require_approved),
                       user: dict = Depends(get_auth_payload)):
    if not p.catalog_vendor_id:
        raise HTTPException(409, detail={"code": "not_synced", "message_fa": "حساب فروشندگی هنوز آماده نیست."})
    if not _wallet_enabled():
        raise HTTPException(503, detail={"code": "wallet_unavailable", "message_fa": "درخواست برداشت کیف پول فعلاً در دسترس نیست."})
    code, data = core.request("POST", settings.wallet_service_url,
        f"/internal/holders/vendor/{p.catalog_vendor_id}/withdrawals",
        json={"amount_toman": body.amount_toman, "requested_by": str(user.get("sub") or ""),
              "idempotency_key": body.idempotency_key})
    if code not in (200, 201) or not isinstance(data, dict):
        detail = data.get("detail") if isinstance(data, dict) else None
        raise HTTPException(code if code < 500 else 503, detail=detail or {
            "code": "wallet_unavailable", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست."
        })
    return data


@router.post("/internal/wallet/withdrawal-status")
def wallet_withdrawal_status(body: WalletWithdrawalStatusIn, db: Session = Depends(get_db)):
    """The wallet sends only its holder ID; this service owns vendor contact data."""
    try:
        catalog_vendor_id = int(body.holder_id)
    except ValueError as exc:
        raise HTTPException(422, detail={"code": "invalid_vendor_id"}) from exc
    profile = db.query(VendorProfile).filter(VendorProfile.catalog_vendor_id == catalog_vendor_id).first()
    if not profile:
        raise HTTPException(404, detail={"code": "vendor_not_found"})
    notify.dispatch(profile, "withdrawal_status", {
        "withdrawal_id": body.withdrawal_id,
        "amount_toman": body.amount_toman,
        "status_fa": body.status_fa,
        "reason_fa": body.reason_fa,
        "variant": body.variant or body.status,
        "panel_url": selling.panel_url("/finance"),
    }, key=body.idempotency_key, db=db)
    return {"ok": True}


@router.get("/finance/platform-offers")
def my_platform_offers(p: VendorProfile = Depends(require_approved)):
    _wallet_offers_enabled()
    if not p.catalog_vendor_id:
        raise HTTPException(409, detail={"code": "not_synced", "message_fa": "حساب فروشندگی هنوز آماده نیست."})
    code, data = core.request("GET", settings.wallet_service_url,
        f"/internal/holders/vendor/{p.catalog_vendor_id}/offers")
    if code != 200 or not isinstance(data, dict):
        detail = data.get("detail") if isinstance(data, dict) else None
        raise HTTPException(code if code < 500 else 503, detail=detail or {
            "code": "wallet_unavailable", "message_fa": "پیشنهادهای کیف پول فعلاً در دسترس نیست."
        })
    return data


@router.post("/finance/platform-offers/{offer_id}/purchase")
def buy_platform_offer(offer_id: int,
                       idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
                       p: VendorProfile = Depends(require_approved)):
    _wallet_offers_enabled()
    if not p.catalog_vendor_id:
        raise HTTPException(409, detail={"code": "not_synced", "message_fa": "حساب فروشندگی هنوز آماده نیست."})
    code, data = core.request("POST", settings.wallet_service_url,
        f"/internal/holders/vendor/{p.catalog_vendor_id}/offers/{offer_id}/purchase",
        headers={"Idempotency-Key": idempotency_key})
    if code not in (200, 201) or not isinstance(data, dict):
        detail = data.get("detail") if isinstance(data, dict) else None
        raise HTTPException(code if code < 500 else 503, detail=detail or {
            "code": "wallet_unavailable", "message_fa": "خرید پیشنهاد انجام نشد."
        })
    return data


@router.get("/internal/payout-accounts")
def payout_accounts(catalog_vendor_ids: str = Query(..., max_length=2000), db: Session = Depends(get_db)):
    """For the payments payout CSV only (internal token). Every read is written to the vendor audit log."""
    try:
        ids = sorted({int(x) for x in catalog_vendor_ids.split(",") if x.strip()})[:500]
    except ValueError:
        raise HTTPException(422, detail={"code": "bad_ids"})
    out = {}
    for p in db.query(VendorProfile).filter(VendorProfile.catalog_vendor_id.in_(ids)).all():
        acct = db.query(VendorPayoutAccount).filter(VendorPayoutAccount.profile_id == p.id).first()
        iban = ""
        if acct and acct.iban_enc:
            try:
                iban = kyc.decrypt(acct.iban_enc)
            except Exception:
                iban = ""
        out[str(p.catalog_vendor_id)] = {"shop_name_fa": p.shop_name_fa, "holder_name": acct.holder_name if acct else "",
                                         "bank_name": acct.bank_name if acct else "", "iban": iban}
        selling.audit(db, p.id, "iban_read_for_payout", actor={"sub": None, "role": "payments-service"})
    db.commit()
    return {"accounts": out}
