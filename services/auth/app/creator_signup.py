"""Creator-only phone signup, using the existing OTP delivery and verification flow."""
import os
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.identity import register_core, register_resend_core, register_verify
from app.otp import phone_signup_enabled
from app.schemas import RegisterIn, RegisterPendingOut, ResendIn, TokenOut, VerifyIn
from app.vendor_signup import PhoneCodeIn, PhoneIn, VendorRegisterIn, _phone

router = APIRouter(prefix="/creator", tags=["creator-signup"])


def enabled():
    if os.getenv("FEATURE_CREATORS", "").lower() not in {"on", "1", "true"}:
        raise HTTPException(404)
    if not phone_signup_enabled():
        raise HTTPException(422, "ثبت‌نام پیامکی فعال نیست")


@router.post("/register", response_model=RegisterPendingOut, dependencies=[Depends(enabled)])
def register(body: VendorRegisterIn, request: Request, db: Session = Depends(get_db)):
    if body.email:
        raise HTTPException(422, "ثبت‌نام تولیدکننده با موبایل انجام می‌شود")
    return register_core(RegisterIn(phone=_phone(body.phone), password=body.password, full_name=body.full_name),
                         request, db, phone_enabled=True, signup_role="content_creator")


@router.post("/register/resend", response_model=RegisterPendingOut, dependencies=[Depends(enabled)])
def resend(body: PhoneIn, request: Request, db: Session = Depends(get_db)):
    return register_resend_core(ResendIn(phone=_phone(body.phone)), request, db, phone_enabled=True)


@router.post("/register/verify", response_model=TokenOut, dependencies=[Depends(enabled)])
def verify(body: PhoneCodeIn, request: Request, db: Session = Depends(get_db)):
    return register_verify(VerifyIn(phone=_phone(body.phone), code=body.code), request, db)
