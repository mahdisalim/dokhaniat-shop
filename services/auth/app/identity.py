"""Register, password login, forgot/reset, and account identifier/password APIs."""
from __future__ import annotations

import logging
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.roles import is_super_admin
from app.db import get_db
from app.models import OtpChallenge, User
from app.otp import (
    CUSTOMER_SIGNUP,
    MSG_BAD_CODE,
    OTP_TTL_MIN,
    PURPOSE_ADD,
    PURPOSE_RESET,
    PURPOSE_SIGNUP,
    find_user_by_target,
    identifier_verified,
    issue_otp,
    now_utc,
    parse_identifier,
    phone_signup_enabled,
    resend_cooldown_sec,
    verify_otp,
)
from app.schemas import (
    ForgotIn,
    IdentifierIn,
    IdentifierVerifyIn,
    LoginIn,
    PasswordChangeIn,
    ProfilePatch,
    RegisterIn,
    RegisterPendingOut,
    ResendIn,
    ResetIn,
    TokenOut,
    UserOut,
    VerifyIn,
)
from app import ratelimit
from app.security import (
    create_token,
    decode_token,
    tokens_pair,
    revoke_all_sessions,
    get_current_user,
    hash_password,
    MSG_NOT_ADMIN,
    MSG_USER_INACTIVE,
    verify_password,
)
from app.terms import record_terms_acceptance, require_terms_acceptance
from app.notify_client import send_security_alert
from app.config import settings
from app.realm import REALM_ROLE, realm_for_role, role_matches_realm

router = APIRouter()
log = logging.getLogger("marketplace.auth.identity")

MSG_PICK_ONE = "یکی از ایمیل یا شماره موبایل را وارد کنید (نه هر دو)."
MSG_ALREADY = "این ایمیل یا شماره قبلاً ثبت شده است"
MSG_TAKEN = "این ایمیل یا شماره برای حساب دیگری ثبت شده است"
MSG_UNVERIFIED = "حساب شما هنوز تأیید نشده است. کد تأیید را وارد کنید."
MSG_INVALID_PHONE_ON = "ورود نامعتبر است. ایمیل، شماره یا رمز را بررسی کنید؛ یا از ورود با پیامک / ثبت‌نام استفاده کنید."
MSG_INVALID_EMAIL_ONLY = "ورود نامعتبر است. ایمیل و رمز عبور را بررسی کنید؛ حساب ندارید؟ ثبت‌نام کنید."


def _msg_invalid() -> str:
    return MSG_INVALID_PHONE_ON if phone_signup_enabled() else MSG_INVALID_EMAIL_ONLY


MSG_INACTIVE = "حساب غیرفعال است"
MSG_FORGOT_GENERIC = "اگر این ایمیل یا شماره در حسابی تأیید شده باشد، کد بازیابی ارسال شد."
MSG_NEED_CURRENT = "برای تغییر رمز، رمز فعلی را وارد کنید"
MSG_BAD_CURRENT = "رمز فعلی نادرست است"
MSG_HAS_IDENT = "این شناسه از قبل روی حساب شما ثبت شده است"
MSG_NEED_OTHER = "فقط شناسه‌ای که هنوز روی حساب نیست را اضافه کنید"


def to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        realm=realm_for_role(user.role),
        created_at=user.created_at,
        email=user.email,
        phone=user.phone,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        email_verified=user.email_verified_at is not None,
        phone_verified=user.phone_verified_at is not None,
        has_password=bool(user.password_hash),
    )


def tokens_for(user: User) -> TokenOut:
    access, refresh = tokens_pair(user)
    return TokenOut(
        access_token=access,
        refresh_token=refresh,
        role=user.role,
        user_id=user.id,
        full_name=user.full_name or "",
    )


def _client_ip(request: Request) -> str:
    return ratelimit.client_ip(request)


# A real bcrypt hash of a random string, so unknown accounts cost the same time (#27).
_DUMMY_HASH = hash_password("isense-timing-equaliser-not-a-password")


MSG_PHONE_SIGNUP_SOON = "ثبت‌نام با موبایل به‌زودی فعال می‌شود؛ لطفاً با ایمیل ثبت‌نام کنید"
MSG_PHONE_RESET_SOON = "بازیابی رمز با موبایل به‌زودی فعال می‌شود؛ لطفاً ایمیل حساب خود را وارد کنید"
MSG_PHONE_VERIFY_SOON = "تأیید شماره موبایل به‌زودی فعال می‌شود"


def _phone_soon(msg: str):
    raise HTTPException(422, {"message": msg, "message_fa": msg, "code": "phone_signup_disabled"})


def _channel_target_from_register(body: RegisterIn, phone_enabled: bool | None = None) -> tuple[str, str, str | None]:
    """Returns (channel, target, optional_phone). While SMS is not live, signup needs an email and a
    phone is only kept as an optional, unverified contact. `phone_enabled` lets the vendor signup routes
    (vendor_signup.py) use their own switch; customer routes always use phone_signup_enabled()."""
    has_email = bool(body.email and str(body.email).strip())
    has_phone = bool(body.phone and str(body.phone).strip())
    if not (phone_signup_enabled() if phone_enabled is None else phone_enabled):
        if not has_email:
            _phone_soon(MSG_PHONE_SIGNUP_SOON)
        channel, target = parse_identifier(None, email=str(body.email))
        extra = None
        if has_phone:
            try:
                _, extra = parse_identifier(None, phone=body.phone)
            except HTTPException:
                extra = None
        return channel, target, extra
    if has_email == has_phone:
        raise HTTPException(422, MSG_PICK_ONE)
    channel, target = parse_identifier(None, email=str(body.email) if has_email else None, phone=body.phone)
    return channel, target, None


@router.get("/signup-config")
def signup_config():
    """Public: which identifiers can be used to sign up / reset (no secrets)."""
    return {"phone_signup_enabled": phone_signup_enabled(), "email_enabled": True,
            "phone_message_fa": "" if phone_signup_enabled() else MSG_PHONE_SIGNUP_SOON}


class VerifiedSignupIn(BaseModel):
    identifier: str


class VerifiedSignupCodeIn(VerifiedSignupIn):
    code: str


class VerifiedSignupCompleteIn(BaseModel):
    ticket: str
    password: str = Field(min_length=8, max_length=128)
    accept_terms: bool = False
    terms_version: str | None = Field(default=None, max_length=64)


@router.post("/register/verified/request", response_model=RegisterPendingOut)
def verified_signup_request(body: VerifiedSignupIn, request: Request, db: Session = Depends(get_db)):
    return signup_request_core(body, request, db, CUSTOMER_SIGNUP)


def signup_request_core(body, request, db, purpose):
    channel, target = _customer_signup_target(body.identifier)
    ratelimit.hit("register", "ip", _client_ip(request))
    ratelimit.hit("register", "id", f"{channel}:{target}")
    if find_user_by_target(db, channel, target):
        raise HTTPException(400, MSG_ALREADY)
    issued = issue_otp(db, channel=channel, target=target, purpose=purpose, ip=_client_ip(request))
    return RegisterPendingOut(**issued, message="کد تأیید ارسال شد")


@router.post("/register/verified/verify")
def verified_signup_verify(body: VerifiedSignupCodeIn, request: Request, db: Session = Depends(get_db)):
    return signup_verify_core(body, request, db, CUSTOMER_SIGNUP, "customer")


def signup_verify_core(body, request, db, purpose, role):
    if settings.auth_realm != "legacy" and not role_matches_realm(role):
        raise HTTPException(404, "Not found")
    channel, target = _customer_signup_target(body.identifier)
    ratelimit.hit("otp_verify", "ip", _client_ip(request))
    ratelimit.hit("otp_verify", "id", f"{channel}:{target}")
    challenge = verify_otp(db, channel=channel, target=target, purpose=purpose, code=body.code)
    return {"ticket": create_token(str(challenge.id), role, purpose)}


@router.post("/register/verified/complete", response_model=TokenOut)
def verified_signup_complete(body: VerifiedSignupCompleteIn, request: Request, db: Session = Depends(get_db)):
    return signup_complete_core(body, db, CUSTOMER_SIGNUP, "customer", request)


def signup_complete_core(body, db, purpose, role, request: Request | None = None):
    if settings.auth_realm != "legacy" and not role_matches_realm(role):
        raise HTTPException(404, "Not found")
    terms_version = require_terms_acceptance(body.accept_terms, body.terms_version)
    payload = decode_token(body.ticket)
    if payload.get("type") != purpose:
        raise HTTPException(400, MSG_BAD_CODE)
    challenge = db.query(OtpChallenge).filter_by(
        id=int(payload["sub"]), purpose=purpose,
    ).with_for_update().first()
    if not challenge or not challenge.consumed_at or challenge.user_id is not None:
        raise HTTPException(400, MSG_BAD_CODE)
    if challenge.consumed_at.replace(tzinfo=timezone.utc) + timedelta(minutes=OTP_TTL_MIN) <= now_utc():
        raise HTTPException(400, MSG_BAD_CODE)
    channel, target = _customer_signup_target(challenge.target)
    if find_user_by_target(db, channel, target):
        raise HTTPException(400, MSG_ALREADY)
    user = User(password_hash=hash_password(body.password), role=role)
    if channel == "sms":
        user.phone, user.phone_verified_at = target, now_utc()
    else:
        user.email, user.email_verified_at = target, now_utc()
    db.add(user)
    try:
        db.flush()
        persona = "creator" if role == "content_creator" else role
        record_terms_acceptance(db, user.id, persona, terms_version, request)
        challenge.user_id = user.id
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, MSG_ALREADY) from exc
    return tokens_for(user)


def _customer_signup_target(identifier: str) -> tuple[str, str]:
    channel, target = parse_identifier(identifier)
    if channel == "sms" and not phone_signup_enabled():
        _phone_soon(MSG_PHONE_SIGNUP_SOON)
    return channel, target


@router.post("/register", response_model=RegisterPendingOut, deprecated=True)
def register(body: RegisterIn):
    message = "ابتدا کد تأیید ایمیل یا شماره موبایل خود را وارد کنید"
    raise HTTPException(422, {"code": "verified_signup_required", "message_fa": message})


def register_core(
    body: RegisterIn,
    request: Request,
    db: Session,
    phone_enabled: bool | None = None,
    terms_acceptance: dict[str, str] | None = None,
    role: str | None = None,
) -> RegisterPendingOut:
    expected_role = role or REALM_ROLE.get(settings.auth_realm, "customer")
    if settings.auth_realm != "legacy" and not role_matches_realm(expected_role):
        raise HTTPException(404, "Not found")
    channel, target, extra_phone = _channel_target_from_register(body, phone_enabled)
    ratelimit.hit("register", "ip", _client_ip(request))
    ratelimit.hit("register", "id", f"{channel}:{target}")
    existing = find_user_by_target(db, channel, target)
    if existing and identifier_verified(existing, channel):
        raise HTTPException(400, MSG_ALREADY)
    if existing:
        if not role_matches_realm(existing.role):
            raise HTTPException(400, MSG_ALREADY)
        # Unverified in-progress signup: refresh password and resend code.
        existing.password_hash = hash_password(body.password)
        if body.full_name:
            existing.full_name = body.full_name
        if terms_acceptance:
            record_terms_acceptance(
                db, existing.id, terms_acceptance["persona"], terms_acceptance["terms_version"], request
            )
        db.commit()
        user = existing
    else:
        user = User(
            email=target if channel == "email" else None,
            phone=target if channel == "sms" else None,
            password_hash=hash_password(body.password),
            full_name=body.full_name or "",
            role=expected_role,
        )
        db.add(user)
        db.flush()
        if terms_acceptance:
            record_terms_acceptance(
                db, user.id, terms_acceptance["persona"], terms_acceptance["terms_version"], request
            )
        db.commit()
        db.refresh(user)
    if extra_phone and not user.phone and not find_user_by_target(db, "sms", extra_phone):
        # optional contact number, unverified until SMS verification goes live
        user.phone = extra_phone
        db.commit()
    issued = issue_otp(
        db,
        channel=channel,
        target=target,
        purpose=PURPOSE_SIGNUP,
        ip=_client_ip(request),
        user_id=user.id,
    )
    return RegisterPendingOut(
        ok=True,
        channel=channel,
        expires_in_sec=issued["expires_in_sec"],
        dev_code=issued.get("dev_code"),
        resend_after_sec=issued.get("resend_after_sec", resend_cooldown_sec()),
        message="کد تأیید ارسال شد",
    )


@router.post("/register/resend", response_model=RegisterPendingOut)
def register_resend(body: ResendIn, request: Request, db: Session = Depends(get_db)):
    return register_resend_core(body, request, db)


def register_resend_core(body: ResendIn, request: Request, db: Session, phone_enabled: bool | None = None) -> RegisterPendingOut:
    channel, target = parse_identifier(body.identifier, body.email, body.phone)
    if channel == "sms" and not (phone_signup_enabled() if phone_enabled is None else phone_enabled):
        _phone_soon(MSG_PHONE_SIGNUP_SOON)
    user = find_user_by_target(db, channel, target)
    # Generic if missing or already verified — except already-verified gets a clear login hint
    if not user:
        raise HTTPException(400, "حسابی با این مشخصات برای تأیید پیدا نشد. ابتدا ثبت‌نام کنید.")
    if not role_matches_realm(user.role):
        raise HTTPException(400, "حسابی با این مشخصات برای تأیید پیدا نشد. ابتدا ثبت‌نام کنید.")
    if identifier_verified(user, channel):
        raise HTTPException(400, "این حساب قبلاً تأیید شده است. وارد شوید.")
    issued = issue_otp(
        db,
        channel=channel,
        target=target,
        purpose=PURPOSE_SIGNUP,
        ip=_client_ip(request),
        user_id=user.id,
    )
    return RegisterPendingOut(
        ok=True,
        channel=channel,
        expires_in_sec=issued["expires_in_sec"],
        dev_code=issued.get("dev_code"),
        resend_after_sec=issued.get("resend_after_sec", resend_cooldown_sec()),
        message="کد تأیید دوباره ارسال شد",
    )


@router.post("/register/verify", response_model=TokenOut)
def register_verify(body: VerifyIn, request: Request, db: Session = Depends(get_db)):
    channel, target = parse_identifier(body.identifier, body.email, body.phone)
    ratelimit.hit("otp_verify", "ip", _client_ip(request))
    ratelimit.hit("otp_verify", "id", f"{channel}:{target}")
    verify_otp(db, channel=channel, target=target, purpose=PURPOSE_SIGNUP, code=body.code)
    user = find_user_by_target(db, channel, target)
    if not user or not user.is_active or not role_matches_realm(user.role):
        raise HTTPException(400, "کد نامعتبر یا منقضی است")
    if channel == "email":
        user.email_verified_at = now_utc()
    else:
        user.phone_verified_at = now_utc()
    if body.full_name and not user.full_name:
        user.full_name = body.full_name
    db.commit()
    db.refresh(user)
    return tokens_for(user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    return _password_login(body, request, db, admin_only=False)


@router.post("/admin/login", response_model=TokenOut)
def admin_login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    """Admin panel login: never issues tokens to a non-admin account (only reachable on the admin host)."""
    return _password_login(body, request, db, admin_only=True)


def _password_login(body: LoginIn, request: Request, db: Session, *, admin_only: bool) -> TokenOut:
    raw = (body.identifier or body.email or "").strip()
    if not raw:
        raise HTTPException(422, "ایمیل یا شماره موبایل لازم است")
    channel, target = parse_identifier(raw)
    ident = f"{channel}:{target}"
    ratelimit.hit("login", "ip", _client_ip(request))
    ratelimit.check("login", "id", ident)
    user = find_user_by_target(db, channel, target)
    if not user or not user.password_hash or not role_matches_realm(user.role):
        verify_password(body.password, _DUMMY_HASH)
        ratelimit.count("login", "id", ident)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=_msg_invalid())
    if not verify_password(body.password, user.password_hash):
        ratelimit.count("login", "id", ident)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=_msg_invalid())
    if (admin_only or settings.auth_realm == "admin") and not is_super_admin(user.role):
        ratelimit.count("login", "id", ident)
        raise HTTPException(status_code=403, detail={"message": MSG_NOT_ADMIN, "message_fa": MSG_NOT_ADMIN, "code": "not_admin"})
    ratelimit.reset("login", "id", ident)
    if not user.is_active:
        raise HTTPException(status_code=403, detail=MSG_INACTIVE)
    if not identifier_verified(user, channel):
        raise HTTPException(
            status_code=403,
            detail={"message": MSG_UNVERIFIED, "code": "unverified", "channel": channel},
        )
    return tokens_for(user)


@router.post("/password/forgot")
def password_forgot(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    # Always generic — do not reveal whether the identifier exists.
    generic = {"ok": True, "message": MSG_FORGOT_GENERIC, "expires_in_sec": 5 * 60,
               "resend_after_sec": resend_cooldown_sec()}
    try:
        channel, target = parse_identifier(body.identifier, body.email, body.phone)
    except HTTPException:
        return generic
    if channel == "sms":
        phone_enabled = phone_signup_enabled()
        legacy_vendor_persona = (
            settings.auth_realm == "legacy"
            and (request.headers.get("X-Auth-Persona") or "").strip().lower() == "vendor"
        )
        if settings.auth_realm == "seller" or legacy_vendor_persona:
            # Isolated seller credentials use their own policy. The legacy branch preserves
            # the old gateway-overwritten persona behavior for the compatibility deployment.
            from app.vendor_signup import vendor_phone_signup_enabled
            phone_enabled = vendor_phone_signup_enabled()
        if not phone_enabled:
            _phone_soon(MSG_PHONE_RESET_SOON)
    user_pre = find_user_by_target(db, channel, target)
    if not (user_pre and user_pre.is_active and identifier_verified(user_pre, channel)):
        # No code is sent, but still count per IP so enumeration is throttled.
        ratelimit.hit("otp_send", "ip", _client_ip(request))
    user = find_user_by_target(db, channel, target)
    if user and user.is_active and identifier_verified(user, channel) and user.password_hash:
        try:
            issued = issue_otp(
                db,
                channel=channel,
                target=target,
                purpose=PURPOSE_RESET,
                ip=_client_ip(request),
                user_id=user.id,
            )
            if issued.get("dev_code"):
                generic["dev_code"] = issued["dev_code"]
                generic["channel"] = channel
        except HTTPException as exc:
            if exc.status_code == 429:
                raise
            if exc.status_code == 503:
                log.warning("OTP delivery failed for generic password recovery request")
    elif user and user.is_active and identifier_verified(user, channel) and not user.password_hash:
        # Legacy OTP user with no password: still allow set-via-reset on verified identifier
        try:
            issued = issue_otp(
                db,
                channel=channel,
                target=target,
                purpose=PURPOSE_RESET,
                ip=_client_ip(request),
                user_id=user.id,
            )
            if issued.get("dev_code"):
                generic["dev_code"] = issued["dev_code"]
                generic["channel"] = channel
        except HTTPException as exc:
            if exc.status_code == 429:
                raise
            if exc.status_code == 503:
                log.warning("OTP delivery failed for generic password recovery request")
    return generic


@router.post("/password/reset")
def password_reset(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    channel, target = parse_identifier(body.identifier, body.email, body.phone)
    ratelimit.hit("otp_verify", "ip", _client_ip(request))
    ratelimit.hit("otp_verify", "id", f"{channel}:{target}")
    ch = verify_otp(db, channel=channel, target=target, purpose=PURPOSE_RESET, code=body.code)
    user = find_user_by_target(db, channel, target)
    if not user or not user.is_active or not identifier_verified(user, channel):
        raise HTTPException(400, "کد نامعتبر یا منقضی است")
    if ch.user_id and ch.user_id != user.id:
        raise HTTPException(400, "کد نامعتبر یا منقضی است")
    user.password_hash = hash_password(body.new_password)
    revoke_all_sessions(user)  # #10: old refresh tokens die with the old password
    db.commit()
    send_security_alert(user_id=user.id, action_fa="بازیابی رمز عبور")
    return {"ok": True, "message": "رمز عبور به‌روز شد. اکنون می‌توانید وارد شوید."}


@router.post("/account/password")
def account_password(
    body: PasswordChangeIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ratelimit.hit("password_change", "user", str(user.id))
    if user.password_hash:
        if not body.current_password:
            raise HTTPException(400, MSG_NEED_CURRENT)
        if not verify_password(body.current_password, user.password_hash):
            raise HTTPException(400, MSG_BAD_CURRENT)
    user.password_hash = hash_password(body.new_password)
    revoke_all_sessions(user)  # #10: sign out other devices
    db.add(user)
    db.commit()
    send_security_alert(user_id=user.id, action_fa="تغییر رمز عبور")
    db.refresh(user)
    out = {"ok": True, "message": "رمز عبور ذخیره شد", "has_password": True}
    out.update(tokens_for(user).model_dump())  # keep this device signed in
    return out


@router.post("/account/identifiers/request", response_model=RegisterPendingOut)
def account_identifier_request(
    body: IdentifierIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    has_email = bool(body.email and str(body.email).strip())
    has_phone = bool(body.phone and str(body.phone).strip())
    if has_email == has_phone:
        raise HTTPException(422, MSG_PICK_ONE)
    channel, target = parse_identifier(None, email=str(body.email) if has_email else None, phone=body.phone)
    if channel == "sms" and not phone_signup_enabled():
        _phone_soon(MSG_PHONE_VERIFY_SOON)
    if channel == "email" and user.email and user.email_verified_at:
        raise HTTPException(400, MSG_HAS_IDENT)
    if channel == "sms" and user.phone and user.phone_verified_at:
        raise HTTPException(400, MSG_HAS_IDENT)
    other = find_user_by_target(db, channel, target)
    if other and other.id != user.id:
        raise HTTPException(400, MSG_TAKEN)
    issued = issue_otp(
        db,
        channel=channel,
        target=target,
        purpose=PURPOSE_ADD,
        ip=_client_ip(request),
        user_id=user.id,
    )
    return RegisterPendingOut(
        ok=True,
        channel=channel,
        expires_in_sec=issued["expires_in_sec"],
        dev_code=issued.get("dev_code"),
        resend_after_sec=issued.get("resend_after_sec", resend_cooldown_sec()),
        message="کد تأیید ارسال شد",
    )


@router.post("/account/identifiers/verify", response_model=UserOut)
def account_identifier_verify(
    body: IdentifierVerifyIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    has_email = bool(body.email and str(body.email).strip())
    has_phone = bool(body.phone and str(body.phone).strip())
    if has_email == has_phone:
        raise HTTPException(422, MSG_PICK_ONE)
    channel, target = parse_identifier(None, email=str(body.email) if has_email else None, phone=body.phone)
    verify_otp(
        db,
        channel=channel,
        target=target,
        purpose=PURPOSE_ADD,
        code=body.code,
        user_id=user.id,
    )
    other = find_user_by_target(db, channel, target)
    if other and other.id != user.id:
        raise HTTPException(400, MSG_TAKEN)
    fresh = db.query(User).filter(User.id == user.id).first()
    if not fresh:
        raise HTTPException(401, MSG_USER_INACTIVE)
    if channel == "email":
        fresh.email = target
        fresh.email_verified_at = now_utc()
    else:
        fresh.phone = target
        fresh.phone_verified_at = now_utc()
    db.commit()
    send_security_alert(user_id=fresh.id, action_fa="افزودن شناسهٔ جدید به حساب")
    db.refresh(fresh)
    return to_user_out(fresh)


@router.patch("/account/profile", response_model=UserOut)
def account_profile_patch(
    body: ProfilePatch,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name = (body.full_name or "").strip()
    if not name:
        raise HTTPException(422, "نام الزامی است")
    fresh = db.query(User).filter(User.id == user.id).first()
    if not fresh:
        raise HTTPException(401, MSG_USER_INACTIVE)
    fresh.full_name = name
    db.commit()
    db.refresh(fresh)
    return to_user_out(fresh)

