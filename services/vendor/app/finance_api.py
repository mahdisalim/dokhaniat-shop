"""Phase 3b: seller «مالی» (proxied from the payments ledger) + payout accounts for the payout CSV."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import core, kyc, selling
from app.config import settings
from app.db import get_db
from app.main import require_approved
from app.models import VendorPayoutAccount, VendorProfile

router = APIRouter()


@router.get("/finance")
def my_finance(channel: Literal["retail", "wholesale"] | None = None, p: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    if not p.catalog_vendor_id:
        raise HTTPException(409, detail={"code": "not_synced", "message_fa": "حساب فروشندگی هنوز در فروشگاه ثبت نشده است."})
    path = f"/internal/vendors/{p.catalog_vendor_id}/finance"
    params = {"channel": channel} if channel else {}
    code, data = core.request("GET", settings.payments_service_url, path, **({"params": params} if params else {}))
    if code != 200 or not isinstance(data, dict):
        raise HTTPException(502, detail={"code": "core_error", "message_fa": "اطلاعات مالی فعلاً در دسترس نیست؛ کمی بعد دوباره تلاش کنید."})
    acct = db.query(VendorPayoutAccount).filter(VendorPayoutAccount.profile_id == p.id).first()
    data["payout_account"] = {"iban_masked": kyc.mask_iban(acct.iban_last4) if acct and acct.iban_last4 else "",
                              "holder_name": acct.holder_name if acct else "", "bank_name": acct.bank_name if acct else ""}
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
