"""OTP request/verify for SMS and email channels."""
from __future__ import annotations
from app.branding import BRAND_FA
import hashlib
import hmac
import os
import secrets
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User, OtpChallenge
from app.sms import get_sms_provider
from app.mail import get_mail_provider
from app import ratelimit
import fnmatch
from app.realm import role_matches_realm

router = APIRouter(tags=["otp"])
log = logging.getLogger("marketplace.auth.otp")

OTP_TTL_MIN = 5
OTP_MAX_ATTEMPTS = 5
RATE_WINDOW_MIN = 60
RATE_MAX_PER_TARGET = 5

PURPOSE_SIGNUP = "signup"
CUSTOMER_SIGNUP = "customer_verified_signup"
PURPOSE_LOGIN = "login"
PURPOSE_ADD = "add_identifier"
PURPOSE_RESET = "reset"

MSG_BAD_PHONE = "شماره موبایل معتبر نیست"
MSG_BAD_CODE = "کد نامعتبر یا منقضی است"
MSG_TOO_MANY_TRIES = "تعداد تلاش بیش از حد"
MSG_RATE = "تعداد درخواست بیش از حد؛ بعداً تلاش کنید"


def normalize_phone(raw: str) -> str:
    DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    s = (raw or "").translate(DIGITS)
    for ch in " -()":
        s = s.replace(ch, "")
    if s.startswith("0098"):
        s = "+98" + s[4:]
    elif s.startswith("98") and not s.startswith("+"):
        s = "+" + s
    elif s.startswith("09"):
        s = "+98" + s[1:]
    elif s.startswith("9") and len(s) == 10:
        s = "+98" + s
    if not (s.startswith("+989") and len(s) == 13 and s[1:].isdigit()):
        raise ValueError("invalid")
    return s


def normalize_email(raw: str) -> str:
    s = (raw or "").strip().lower()
    if "@" not in s or "." not in s.split("@")[-1] or len(s) < 5:
        raise ValueError("invalid")
    return s


def parse_identifier(raw: str | None, email: str | None = None, phone: str | None = None) -> tuple[str, str]:
    """Return (channel, target) where channel is 'email' or 'sms'."""
    if email and str(email).strip():
        try:
            return "email", normalize_email(str(email))
        except ValueError:
            raise HTTPException(422, "ایمیل معتبر نیست")
    if phone and str(phone).strip():
        try:
            return "sms", normalize_phone(str(phone))
        except ValueError:
            raise HTTPException(422, MSG_BAD_PHONE)
    s = (raw or "").strip()
    if not s:
        raise HTTPException(422, "ایمیل یا شماره موبایل لازم است")
    if "@" in s:
        try:
            return "email", normalize_email(s)
        except ValueError:
            raise HTTPException(422, "ایمیل معتبر نیست")
    try:
        return "sms", normalize_phone(s)
    except ValueError:
        raise HTTPException(422, "ایمیل یا شماره موبایل معتبر نیست")


HASH_PREFIX = "h2$"
MSG_CODE_RENEW = "این کد دیگر معتبر نیست؛ لطفاً کد جدید دریافت کنید"
PEPPER_MIN_LEN = 16
_WEAK_PEPPERS = {"isense-dev-pepper", "change-me", "changeme"}


def otp_pepper() -> str:
    """Server-side secret for OTP hashes. No default: missing/weak -> refuse."""
    p = (os.environ.get("OTP_PEPPER") or "").strip()
    if len(p) < PEPPER_MIN_LEN or p.lower() in _WEAK_PEPPERS:
        raise RuntimeError("OTP_PEPPER is missing or too weak; set a random value in .env")
    return p


def _hash_code(code: str) -> str:
    digest = hmac.new(otp_pepper().encode(), (code or "").encode(), hashlib.sha256).hexdigest()
    return HASH_PREFIX + digest


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def dev_echo_enabled() -> bool:
    return os.environ.get("OTP_DEV_ECHO", "").lower() in ("1", "true", "yes")


def _echo_allowlist() -> list[str]:
    raw = os.environ.get("OTP_DEV_ECHO_ALLOWLIST", "") or ""
    return [p.strip().lower() for p in raw.split(",") if p.strip()]


def email_delivery_live() -> bool:
    """Email codes really go out (Gmail SMTP configured). Only truthiness of the env is checked."""
    return bool((os.environ.get("SMTP_USER") or "").strip() and (os.environ.get("SMTP_PASSWORD") or ""))


def sms_delivery_live() -> bool:
    return bool((os.environ.get("KAVENEGAR_API_KEY") or "").strip())


def channel_live(channel: str) -> bool:
    return email_delivery_live() if channel == "email" else sms_delivery_live()


def sms_provider_off() -> bool:
    return (os.environ.get("SMS_PROVIDER") or "").strip().lower() in ("off", "disabled", "none")


def phone_signup_enabled() -> bool:
    """PHONE_SIGNUP_MODE=auto (default) -> on as soon as KAVENEGAR_API_KEY is set (and SMS_PROVIDER is not
    off); on|off force it."""
    mode = (os.environ.get("PHONE_SIGNUP_MODE") or "auto").strip().lower()
    if mode in ("on", "1", "true", "yes"):
        return True
    if mode in ("off", "0", "false", "no"):
        return False
    return sms_delivery_live() and not sms_provider_off()


def dev_echo_allowed(target: str, purpose: str) -> bool:
    """Echo a code in the API response only for allowlisted QA identifiers, never for reset,
    and never for a channel that really delivers (email once SMTP is set, SMS once Kavenegar is)."""
    if not dev_echo_enabled() or purpose == PURPOSE_RESET:
        return False
    if channel_live("email" if "@" in (target or "") else "sms"):
        return False
    t = (target or "").strip().lower()
    return any(fnmatch.fnmatchcase(t, pat) for pat in _echo_allowlist())


MSG_COOLDOWN = "برای ارسال دوباره کد {sec} ثانیه صبر کنید."


def resend_cooldown_sec() -> int:
    try:
        return max(0, int(os.environ.get("OTP_RESEND_COOLDOWN_SEC", "60")))
    except ValueError:
        return 60


def _resend_cooldown(db: Session, channel: str, target: str) -> None:
    """#4: at most one code per target every OTP_RESEND_COOLDOWN_SEC seconds."""
    cd = resend_cooldown_sec()
    if cd <= 0:
        return
    last = (
        db.query(OtpChallenge.created_at)
        .filter(OtpChallenge.channel == channel, OtpChallenge.target == target)
        .order_by(OtpChallenge.id.desc())
        .first()
    )
    if not last or not last[0]:
        return
    created = last[0]
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    left = int(cd - (now_utc() - created).total_seconds())
    if left > 0:
        msg = MSG_COOLDOWN.format(sec=left)
        raise HTTPException(
            429,
            detail={"message_fa": msg, "message": msg, "code": "otp_cooldown", "retry_after": left},
            headers={"Retry-After": str(left)},
        )


def issue_otp(
    db: Session,
    *,
    channel: str,
    target: str,
    purpose: str,
    ip: str = "",
    user_id: int | None = None,
    send: bool = True,
) -> dict:
    _resend_cooldown(db, channel, target)
    ratelimit.hit("otp_send", "ip", ip or "unknown")
    ratelimit.hit("otp_send", "id", f"{channel}:{target}")
    ratelimit.hit("otp_send_day", "ip", ip or "unknown")
    ratelimit.hit("otp_send_day", "global", "all")
    since = now_utc() - timedelta(minutes=RATE_WINDOW_MIN)
    recent = (
        db.query(OtpChallenge)
        .filter(
            OtpChallenge.channel == channel,
            OtpChallenge.target == target,
            OtpChallenge.created_at >= since,
        )
        .count()
    )
    if recent >= RATE_MAX_PER_TARGET:
        raise HTTPException(429, MSG_RATE)
    code = f"{secrets.randbelow(10**6):06d}"
    ch = OtpChallenge(
        channel=channel,
        target=target,
        purpose=purpose,
        code_hash=_hash_code(code),
        expires_at=now_utc() + timedelta(minutes=OTP_TTL_MIN),
        ip=(ip or "")[:64],
        user_id=user_id,
    )
    db.add(ch)
    db.commit()
    if send:
        if not _deliver(channel, target, code, purpose, challenge_id=ch.id):
            # Keep the challenge for existing cooldown/rate-limit behavior, but retire its
            # undelivered code so it cannot be verified later.
            ch.consumed_at = now_utc()
            db.commit()
            raise HTTPException(
                503,
                detail={
                    "message_fa": "ارسال کد در حال حاضر ممکن نیست؛ چند دقیقه دیگر دوباره تلاش کنید.",
                    "code": "otp_delivery_failed",
                },
            )
    out: dict = {"ok": True, "expires_in_sec": OTP_TTL_MIN * 60, "channel": channel,
                 "resend_after_sec": resend_cooldown_sec()}
    if dev_echo_allowed(target, purpose):
        out["dev_code"] = code
    return out


def _deliver(channel: str, target: str, code: str, purpose: str, challenge_id: int | None = None) -> bool:
    if purpose == CUSTOMER_SIGNUP:
        purpose = PURPOSE_SIGNUP
    try:
        from app.notify_client import send_otp
        if send_otp(channel=channel, target=target, code=code, purpose=purpose,
                    challenge_id=challenge_id, ttl_min=OTP_TTL_MIN):
            return True
    except Exception as exc:
        # Do not log provider response bodies, destination codes or credentials.
        log.warning("OTP delivery failed (%s)", type(exc).__name__)
        if channel == "sms":
            return False
    if channel == "sms":
        # Direct provider delivery already made one attempt; retrying here could
        # send the same code twice when the provider response was ambiguous.
        return False
    # Local fallback succeeds only when its configured provider confirms delivery.
    if purpose == PURPOSE_RESET:
        label = "بازیابی رمز " + BRAND_FA
    elif purpose == PURPOSE_ADD:
        label = "تأیید شناسه " + BRAND_FA
    elif purpose == PURPOSE_SIGNUP:
        label = "تأیید ثبت‌نام " + BRAND_FA
    else:
        label = "ورود " + BRAND_FA
    body = f"کد {label}: {code}"
    try:
        result = (
            get_mail_provider().send(target, label, body)
            if channel == "email"
            else get_sms_provider().send(target, body)
        )
    except Exception as exc:
        log.warning("OTP delivery fallback failed (%s)", type(exc).__name__)
        return False
    return bool(isinstance(result, dict) and result.get("ok") is True)


def verify_otp(
    db: Session,
    *,
    channel: str,
    target: str,
    purpose: str,
    code: str,
    user_id: int | None = None,
) -> OtpChallenge:
    q = db.query(OtpChallenge).filter(
        OtpChallenge.channel == channel,
        OtpChallenge.target == target,
        OtpChallenge.purpose == purpose,
        OtpChallenge.consumed_at.is_(None),
    )
    if user_id is not None:
        q = q.filter(OtpChallenge.user_id == user_id)
    ch = q.order_by(OtpChallenge.id.desc()).with_for_update().first()
    if not ch or _as_utc(ch.expires_at) < now_utc():
        raise HTTPException(400, MSG_BAD_CODE)
    if ch.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(400, MSG_TOO_MANY_TRIES)
    if not (ch.code_hash or "").startswith(HASH_PREFIX):
        # Created before the HMAC pepper change: cannot be checked any more. Retire it.
        ch.consumed_at = now_utc()
        db.commit()
        raise HTTPException(400, MSG_CODE_RENEW)
    ch.attempts += 1
    if not hmac.compare_digest(ch.code_hash, _hash_code((code or "").strip())):
        db.commit()
        raise HTTPException(400, "کد نادرست است")
    ch.consumed_at = now_utc()
    db.commit()
    return ch


def find_user_by_target(db: Session, channel: str, target: str) -> User | None:
    if channel == "email":
        return db.query(User).filter(User.email == target).first()
    return db.query(User).filter(User.phone == target).first()


def identifier_verified(user: User, channel: str) -> bool:
    if channel == "email":
        return user.email_verified_at is not None
    return user.phone_verified_at is not None


class OtpRequestIn(BaseModel):
    phone: str | None = None
    identifier: str | None = None
    purpose: str = PURPOSE_LOGIN


class OtpVerifyIn(OtpRequestIn):
    code: str
    full_name: str = ""


@router.post("/otp/request")
def otp_request(body: OtpRequestIn, request: Request, db: Session = Depends(get_db)):
    """OTP login with a verified identifier. Never auto-creates accounts. Response is generic."""
    return otp_request_core(body, request, db)


def otp_request_core(body: OtpRequestIn, request: Request, db: Session, enabled: bool | None = None) -> dict:
    """`enabled` lets the vendor routes use their own phone switch; None = phone_signup_enabled()."""
    purpose = body.purpose or PURPOSE_LOGIN
    if purpose != PURPOSE_LOGIN:
        # login OTP only on this public endpoint; other purposes have dedicated routes
        raise HTTPException(400, "این مسیر فقط برای ورود با پیامک است")
    channel, target = parse_identifier(body.identifier, phone=body.phone)
    if channel == "sms" and not (phone_signup_enabled() if enabled is None else enabled):
        msg = "ورود با پیامک به‌زودی فعال می‌شود؛ لطفاً با ایمیل و رمز عبور وارد شوید"
        raise HTTPException(422, {"message": msg, "message_fa": msg, "code": "phone_signup_disabled"})
    ip = ratelimit.client_ip(request)
    # Count per IP even when no account exists, so number rotation is throttled too.
    if not (user_exists := find_user_by_target(db, channel, target)) or not role_matches_realm(user_exists.role) or not (
        user_exists.is_active and identifier_verified(user_exists, channel)
    ):
        ratelimit.hit("otp_send", "ip", ip)
    user = user_exists
    out = {
        "ok": True,
        "expires_in_sec": OTP_TTL_MIN * 60,
        "channel": channel,
        "message": "اگر این شناسه در حسابی تأیید شده باشد، کد ارسال می‌شود. حساب ندارید؟ ابتدا ثبت‌نام کنید.",
    }
    if user and role_matches_realm(user.role) and user.is_active and identifier_verified(user, channel):
        try:
            issued = issue_otp(
                db, channel=channel, target=target, purpose=PURPOSE_LOGIN, ip=ip, user_id=user.id
            )
        except HTTPException as exc:
            if exc.status_code != 503:
                raise
            log.warning("OTP delivery failed for generic login request")
        else:
            out["expires_in_sec"] = issued["expires_in_sec"]
            out["resend_after_sec"] = issued["resend_after_sec"]
            if "dev_code" in issued:
                out["dev_code"] = issued["dev_code"]
    return out


@router.post("/otp/verify")
def otp_verify(body: OtpVerifyIn, request: Request, db: Session = Depends(get_db)):
    """Verify a login OTP. Does not create a user."""
    return otp_verify_core(body, request, db)


def otp_verify_core(body: OtpVerifyIn, request: Request, db: Session, enabled: bool | None = None) -> dict:
    purpose = body.purpose or PURPOSE_LOGIN
    if purpose != PURPOSE_LOGIN:
        raise HTTPException(400, "این مسیر فقط برای ورود با پیامک است")
    channel, target = parse_identifier(body.identifier, phone=body.phone)
    if channel == "sms" and not (phone_signup_enabled() if enabled is None else enabled):
        msg = "ورود با پیامک به‌زودی فعال می‌شود؛ لطفاً با ایمیل و رمز عبور وارد شوید"
        raise HTTPException(422, {"message": msg, "message_fa": msg, "code": "phone_signup_disabled"})
    ratelimit.hit("otp_verify", "ip", ratelimit.client_ip(request))
    ratelimit.hit("otp_verify", "id", f"{channel}:{target}")
    ch = verify_otp(db, channel=channel, target=target, purpose=PURPOSE_LOGIN, code=body.code)
    user = find_user_by_target(db, channel, target)
    if not user or not role_matches_realm(user.role) or not user.is_active or not identifier_verified(user, channel):
        raise HTTPException(400, MSG_BAD_CODE)
    if ch.user_id and ch.user_id != user.id:
        raise HTTPException(400, MSG_BAD_CODE)
    if channel == "sms":
        user.phone_verified_at = now_utc()
    if body.full_name and not user.full_name:
        user.full_name = body.full_name
    db.commit()
    db.refresh(user)
    from app.security import tokens_pair
    access, refresh = tokens_pair(user)
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "role": user.role,
        "user_id": user.id,
        "full_name": user.full_name or "",
        "phone": user.phone,
    }
