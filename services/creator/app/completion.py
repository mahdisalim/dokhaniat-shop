"""Account verification belongs to auth, portfolio data stays in creator."""

import httpx
from fastapi import HTTPException
from app.config import settings


def verified_email(user_id):
    try:
        response = httpx.get(
            f"{settings.auth_service_url.rstrip('/')}/internal/users/{user_id}/contact",
            headers={"X-Internal-Token": settings.internal_api_token},
            timeout=5,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(503, "بررسی وضعیت ایمیل موقتاً در دسترس نیست") from exc
    return bool(response.json().get("email_verified"))


def require_verified_email(user_id):
    if not verified_email(user_id):
        raise HTTPException(
            403,
            {
                "code": "creator_email_unverified",
                "message_fa": "ابتدا ایمیل حساب را تأیید کنید",
            },
        )
