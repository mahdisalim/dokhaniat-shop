"""Mobile proof precedes password selection and account creation."""

import os

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.identity import (
    VerifiedSignupIn,
    VerifiedSignupCodeIn,
    VerifiedSignupCompleteIn,
    signup_request_core,
    signup_verify_core,
    signup_complete_core,
)
from app.otp import phone_signup_enabled
from app.schemas import RegisterPendingOut, TokenOut
from app.vendor_signup import _phone


def enabled():
    if os.getenv("FEATURE_CREATORS", "").lower() not in {"on", "1", "true"}:
        raise HTTPException(404)
    if not phone_signup_enabled():
        raise HTTPException(422, "ثبت‌نام پیامکی فعال نیست")


PURPOSE = "creator_signup"
ROLE = "content_creator"
router = APIRouter(
    prefix="/creator/register", tags=["creator-signup"], dependencies=[Depends(enabled)]
)


@router.post("/request", response_model=RegisterPendingOut)
def request_code(
    body: VerifiedSignupIn, request: Request, db: Session = Depends(get_db)
):
    body.identifier = _phone(body.identifier)
    return signup_request_core(body, request, db, PURPOSE)


@router.post("/verify")
def verify(body: VerifiedSignupCodeIn, request: Request, db: Session = Depends(get_db)):
    body.identifier = _phone(body.identifier)
    return signup_verify_core(body, request, db, PURPOSE, ROLE)


@router.post("/complete", response_model=TokenOut)
def complete(body: VerifiedSignupCompleteIn, request: Request, db: Session = Depends(get_db)):
    return signup_complete_core(body, db, PURPOSE, ROLE, request)
