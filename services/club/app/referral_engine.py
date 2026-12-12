"""Finalizes customer referrals from the private delivered-order feed."""
from __future__ import annotations

import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings as app_settings
from app.points import core
from app.points.models import ClubReferral, ClubReferralCampaign, ClubSettings

log = logging.getLogger("club.referrals")
DELIVERED = {"delivered", "completed"}
IGNORED_RETURN_STATES = {"rejected", "cancelled", "canceled", "closed", "withdrawn", "denied"}


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _delivered_at(order: dict) -> datetime | None:
    candidates: list[datetime] = []
    for suborder in order.get("vendor_orders") or []:
        if str(suborder.get("status") or "").lower() not in DELIVERED:
            continue
        if suborder.get("self_dealing") or str(suborder.get("cancel_fault") or "").lower() in {
            "vendor", "platform", "system",
        }:
            continue
        delivered_at = _dt(suborder.get("delivered_at"))
        if delivered_at:
            candidates.append(delivered_at)
    return min(candidates) if candidates else None


def _has_open_return(order: dict) -> bool:
    return any(str(row.get("status") or "").lower() not in IGNORED_RETURN_STATES
               for row in (order.get("returns") or []))


def process_order(db: Session, order: dict, club_settings: ClubSettings,
                  now: datetime | None = None) -> bool:
    """Record the first delivered order and begin its configured return-window hold."""
    if not club_settings.enabled:
        return False
    try:
        user_id = int(order["user_id"])
        order_id = int(order["order_id"])
    except (KeyError, TypeError, ValueError):
        return False
    referral = (db.query(ClubReferral).filter(
        ClubReferral.invitee_user_id == user_id,
        ClubReferral.status.in_(("registered", "pending")),
    ).with_for_update().populate_existing().first())
    if referral is None:
        return False

    if referral.status == "pending":
        if int(referral.invitee_first_order_id or 0) != order_id:
            return False
        if _has_open_return(order):
            referral.status = "rejected"
            referral.reject_reason = "برای سفارش پیش از نهایی‌شدن درخواست مرجوعی ثبت شد"
            referral.reward_eligible_at = None
            return True
        if _delivered_at(order) is None:
            referral.status = "rejected"
            referral.reject_reason = "سفارش پیش از نهایی‌شدن از وضعیت تحویل خارج شد"
            referral.reward_eligible_at = None
            return True
        return False

    delivered_at = _delivered_at(order)
    if delivered_at is None:
        return False
    referral.invitee_first_order_id = order_id
    if _has_open_return(order):
        referral.status = "rejected"
        referral.reject_reason = "برای سفارش پیش از نهایی‌شدن درخواست مرجوعی ثبت شد"
        return True
    return_days = max(0, int(club_settings.return_window_days or 0))
    referral.reward_eligible_at = delivered_at + timedelta(days=return_days)
    referral.status = "pending"
    return True


def _issue_side_code(client: httpx.Client, club_settings: ClubSettings,
                     campaign: ClubReferralCampaign, referral: ClubReferral,
                     side: str, user_id: int, now: datetime) -> tuple[int, str]:
    base = app_settings.orders_service_url.strip().rstrip("/")
    token = app_settings.internal_api_token.strip()
    if not base or not token:
        raise RuntimeError("Orders service is not configured for referral codes")
    prefix = re.sub(r"[^A-Z0-9]", "", (club_settings.code_prefix or "").upper())[:12] or "CLB"
    source_ref = f"club_referral:{referral.id}:{side}"
    valid_days = max(0, int(getattr(campaign, f"{side}_code_valid_days") or 0))
    valid_until = (now + timedelta(days=valid_days)).isoformat() if valid_days else None
    headers = {"X-Internal-Token": token}
    payload = {
        "kind": getattr(campaign, f"{side}_discount_kind") or "",
        "value": max(0, int(getattr(campaign, f"{side}_discount_value") or 0)),
        "min_order_toman": getattr(campaign, f"{side}_min_order_toman"),
        "max_cap_toman": getattr(campaign, f"{side}_max_cap_toman"),
        "valid_until": valid_until,
        "restrict_user_id": user_id,
        "source": "club_referral",
        "source_ref": source_ref,
        "club_channel_scope": "all",
        "note": f"دعوت دوستان #{referral.id} — {campaign.name_fa}",
    }
    for _ in range(8):
        payload["code"] = f"{prefix}{secrets.token_hex(5).upper()}"
        try:
            response = client.post(f"{base}/internal/club/discount-codes", headers=headers, json=payload)
            response.raise_for_status()
            result = response.json()
            code, code_id = str(result.get("code") or "").strip(), int(result.get("id") or 0)
            if not code or code_id <= 0:
                raise RuntimeError("Orders did not return the issued referral code")
            return code_id, code
        except httpx.HTTPStatusError as exc:
            try:
                detail = exc.response.json().get("detail") or {}
                error_code = detail.get("code") if isinstance(detail, dict) else ""
            except ValueError:
                error_code = ""
            if exc.response.status_code == 409 and error_code == "discount_code_exists":
                continue
            raise
    raise RuntimeError("Could not generate a unique referral discount code")


def _credit_points(db: Session, club_settings: ClubSettings, referral: ClubReferral,
                   side: str, user_id: int, points: int, now: datetime) -> None:
    ref_type = f"referral_{side}"
    core.credit(db, user_id, max(0, int(points)), "earn_referral", ref_type, int(referral.id),
                expires_days=club_settings.expiry_days,
                note=("پاداش دعوت دوست" if side == "inviter" else "پاداش خوش‌آمدگویی دعوت"),
                actor="worker", now=now)


def _award_side(db: Session, client: httpx.Client, club_settings: ClubSettings,
                campaign: ClubReferralCampaign, referral: ClubReferral,
                side: str, user_id: int, now: datetime,
                notifications: list[dict] | None = None) -> None:
    kind = str(getattr(campaign, f"{side}_kind") or "none")
    if kind == "none":
        return
    if kind == "points":
        _credit_points(db, club_settings, referral, side, user_id,
                       int(getattr(campaign, f"{side}_points") or 0), now)
        setattr(referral, f"{side}_rewarded_at", now)
        return
    if kind == "code":
        code_id, code = _issue_side_code(client, club_settings, campaign, referral, side, user_id, now)
        setattr(referral, f"{side}_code_id", code_id)
        setattr(referral, f"{side}_reward_code", code)
        setattr(referral, f"{side}_rewarded_at", now)
        if notifications is not None:
            notifications.append({
                "event": "club_reward_code",
                "user_id": int(user_id),
                "data": {"reward_title": campaign.name_fa, "code": code},
                "idempotency_key": f"club:referral:{int(referral.id)}:{side}:code",
            })
        return
    raise RuntimeError(f"Unsupported referral reward kind: {kind}")


def finalize_due(db: Session, client: httpx.Client, club_settings: ClubSettings,
                 now: datetime | None = None, limit: int = 200,
                 notifications: list[dict] | None = None) -> int:
    """Award pending referrals after the order return window, with retry-safe codes and points."""
    if not club_settings.enabled:
        return 0
    now = now or core.now_utc()
    rows = (db.query(ClubReferral).filter(
        ClubReferral.status == "pending",
        ClubReferral.reward_eligible_at.is_not(None),
        ClubReferral.reward_eligible_at <= now,
    ).order_by(ClubReferral.reward_eligible_at, ClubReferral.id).limit(limit).all())
    completed = 0
    for candidate in rows:
        referral = (db.query(ClubReferral).filter_by(id=candidate.id)
                    .with_for_update().populate_existing().first())
        if not referral or referral.status != "pending" or not referral.reward_eligible_at:
            continue
        eligible_at = referral.reward_eligible_at
        if eligible_at.tzinfo is None:
            eligible_at = eligible_at.replace(tzinfo=timezone.utc)
        if eligible_at > now:
            continue
        campaign = db.get(ClubReferralCampaign, referral.campaign_id)
        if campaign is None:
            referral.status = "rejected"
            referral.reject_reason = "کمپین دعوت پیدا نشد"
            continue

        inviter_kind = str(campaign.inviter_kind or "none")
        account_ids: set[int] = set()
        if inviter_kind == "points":
            account_ids.add(int(referral.inviter_user_id))
        if str(campaign.invitee_kind or "none") == "points":
            account_ids.add(int(referral.invitee_user_id))
        for account_id in sorted(account_ids):
            core.lock_account(db, account_id)

        if inviter_kind in {"points", "code"} and referral.inviter_rewarded_at is None:
            cap = campaign.max_rewards_per_inviter
            count = 0
            if cap is not None:
                count = int(db.query(func.count(ClubReferral.id)).filter(
                    ClubReferral.inviter_user_id == referral.inviter_user_id,
                    ClubReferral.inviter_rewarded_at.is_not(None),
                ).scalar() or 0)
            if cap is not None and count >= int(cap):
                referral.inviter_reward_note = "سقف پاداش دعوت این مشتری پر شده بود"
            else:
                try:
                    _award_side(db, client, club_settings, campaign, referral,
                                "inviter", int(referral.inviter_user_id), now, notifications)
                except Exception:
                    log.exception("inviter referral reward failed; referral %s will retry", referral.id)
                    continue
            # The worker Session disables autoflush. Persist this inviter's cap
            # marker before counting the next referral in this same batch.
            db.flush()

        if str(campaign.invitee_kind or "none") in {"points", "code"} and referral.invitee_rewarded_at is None:
            try:
                _award_side(db, client, club_settings, campaign, referral,
                            "invitee", int(referral.invitee_user_id), now, notifications)
            except Exception:
                log.exception("invitee referral reward failed; referral %s will retry", referral.id)
                continue

        referral.status = "rewarded"
        completed += 1
    db.flush()
    return completed
