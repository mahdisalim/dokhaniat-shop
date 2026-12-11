"""Vendor (seller) signup and SMS login — phone-first.

Sellers register with a mobile number + SMS code only; email is not a signup identifier for them
(they can add a notification email later in the vendor panel). Customers are untouched: their
routes (/register, /otp/*) keep using PHONE_SIGNUP_MODE, while these routes use
VENDOR_PHONE_SIGNUP_MODE. Only the vendor gateway exposes /vendor/*; the shop/admin gateway returns 404.

The OTP machinery (hashing, cooldown, rate limits, delivery) is the shared one in otp.py — unchanged.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.identity import register_core, register_resend_core, register_verify
from app.otp import (
    OtpRequestIn,
    OtpVerifyIn,
    dev_echo_enabled,
    normalize_phone,
    otp_request_core,
    otp_verify_core,
    phone_signup_enabled,
    sms_delivery_live,
    MSG_BAD_PHONE,
)
from app.schemas import RegisterIn, RegisterPendingOut, ResendIn, TokenOut, VerifyIn
from app.terms import record_terms_acceptance, require_terms_acceptance

router = APIRouter(prefix="/vendor", tags=["vendor-signup"])

MSG_VENDOR_PHONE_OFF = "ثبت‌نام و ورود فروشندگان با پیامک موقتاً در دسترس نیست؛ لطفاً بعداً تلاش کنید."
MSG_PHONE_ONLY = "ثبت‌نام فروشنده فقط با شماره موبایل انجام می‌شود؛ ایمیل را بعداً در پنل اضافه کنید."


def vendor_phone_signup_enabled() -> bool:
    """VENDOR_PHONE_SIGNUP_MODE: on | off | auto (default: follows the customer switch, i.e. on once a real
    SMS provider is configured). `on` without an SMS provider is only for demo/QA with OTP_DEV_ECHO."""
    mode = (os.environ.get("VENDOR_PHONE_SIGNUP_MODE") or "auto").strip().lower()
    if mode in ("on", "1", "true", "yes"):
        return True
    if mode in ("off", "0", "false", "no"):
        return False
    return phone_signup_enabled()


def _gate() -> None:
    if not vendor_phone_signup_enabled():
        raise HTTPException(422, {"message": MSG_VENDOR_PHONE_OFF, "message_fa": MSG_VENDOR_PHONE_OFF,
                                  "code": "vendor_phone_signup_disabled"})


def _phone(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except ValueError:
        raise HTTPException(422, MSG_BAD_PHONE)


class VendorRegisterIn(BaseModel):
    phone: str
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=255)
    email: str | None = None  # rejected: sellers sign up by phone only
    accept_terms: bool = False
    terms_version: str | None = Field(default=None, max_length=64)


class PhoneIn(BaseModel):
    phone: str


class PhoneCodeIn(BaseModel):
    phone: str
    code: str
    full_name: str = ""


@router.get("/signup-config")
def vendor_signup_config():
    """Public, no secrets. demo_codes=true means codes are shown on screen (OTP_DEV_ECHO, no SMS provider)."""
    on = vendor_phone_signup_enabled()
    return {"phone_signup_enabled": on, "email_signup_enabled": False,
            "sms_live": sms_delivery_live(), "demo_codes": bool(on and dev_echo_enabled() and not sms_delivery_live()),
            "message_fa": "" if on else MSG_VENDOR_PHONE_OFF}


@router.post("/register", response_model=RegisterPendingOut)
def vendor_register(body: VendorRegisterIn, request: Request, db: Session = Depends(get_db)):
    terms_version = require_terms_acceptance(body.accept_terms, body.terms_version)
    if body.email and body.email.strip():
        raise HTTPException(422, {"message": MSG_PHONE_ONLY, "message_fa": MSG_PHONE_ONLY, "code": "vendor_phone_only"})
    _gate()
    phone = _phone(body.phone)
    return register_core(RegisterIn(phone=phone, password=body.password, full_name=body.full_name), request, db,
                         phone_enabled=True,
                         terms_acceptance={"persona": "vendor", "terms_version": terms_version})


@router.post("/register/resend", response_model=RegisterPendingOut)
def vendor_register_resend(body: PhoneIn, request: Request, db: Session = Depends(get_db)):
    _gate()
    return register_resend_core(ResendIn(phone=_phone(body.phone)), request, db, phone_enabled=True)


@router.post("/register/verify", response_model=TokenOut)
def vendor_register_verify(body: PhoneCodeIn, request: Request, db: Session = Depends(get_db)):
    _gate()
    return register_verify(VerifyIn(phone=_phone(body.phone), code=body.code, full_name=body.full_name), request, db)


@router.post("/otp/request")
def vendor_otp_request(body: PhoneIn, request: Request, db: Session = Depends(get_db)):
    _gate()
    return otp_request_core(OtpRequestIn(phone=body.phone), request, db, enabled=True)


@router.post("/otp/verify")
def vendor_otp_verify(body: PhoneCodeIn, request: Request, db: Session = Depends(get_db)):
    _gate()
    return otp_verify_core(OtpVerifyIn(phone=body.phone, code=body.code, full_name=body.full_name), request, db,
                           enabled=True)
