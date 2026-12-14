"""Customer-facing reward catalogue and idempotent point redemption."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.identity_security import decode_access_token, require_customer
from app.db import get_db
from app.points import core
from app.points.models import ClubAccount, ClubBatch, ClubLedger, ClubReward, ClubRewardPurchase, ClubSettings, ClubTier

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


def _user_id(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> int:
    if creds is None:
        raise HTTPException(401, detail={"code": "auth_required"})
    try:
        payload = require_customer(decode_access_token(creds.credentials))
        if payload.get("type") != "access":
            raise ValueError("not an access token")
        return int(payload["sub"])
    except Exception as exc:
        raise HTTPException(401, detail={"code": "invalid_token"}) from exc


def _aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def _active_member(db: Session, user_id: int, now: datetime) -> bool:
    # This property is introduced with the later subscription configuration migration.
    from app.points.models import Subscription

    return db.query(Subscription.id).filter(
        Subscription.user_id == user_id,
        Subscription.status == "active",
        Subscription.starts_at <= now,
        Subscription.ends_at > now,
    ).first() is not None


def _reward_visible(db: Session, reward: ClubReward, user_id: int, channel: str, now: datetime) -> bool:
    if not reward.active:
        return False
    starts_at, ends_at = _aware(reward.starts_at), _aware(reward.ends_at)
    if starts_at and starts_at > now or ends_at and ends_at <= now:
        return False
    if reward.channel_scope not in ("all", channel):
        return False
    account = db.get(ClubAccount, ("customer", user_id))
    if reward.min_tier_id:
        reward_tier = db.get(ClubTier, reward.min_tier_id)
        account_tier = db.get(ClubTier, account.tier_id) if account and account.tier_id else None
        if not reward_tier or not account_tier or account_tier.min_spend_toman < reward_tier.min_spend_toman:
            return False
    if getattr(reward, "members_only", False) and not _active_member(db, user_id, now):
        return False
    return True


def _purchase_result(purchase: ClubRewardPurchase) -> dict:
    snapshot = json.loads(purchase.snapshot_json or "{}")
    return {
        "id": purchase.id,
        "status": purchase.status,
        "points_spent": purchase.points_spent,
        "code": snapshot.get("code"),
        "channel_scope": snapshot.get("channel_scope"),
    }


def _refund_points(db: Session, purchase: ClubRewardPurchase, cfg: ClubSettings, now: datetime) -> None:
    account = core.lock_account(db, purchase.user_id)
    snapshot = json.loads(purchase.snapshot_json or "{}")
    split = snapshot.get("debit_by_channel") or {"retail": int(purchase.points_spent)}
    for channel, points in split.items():
        points = max(0, int(points or 0))
        if not points:
            continue
        ref_type = f"reward_refund:{purchase.id}:{channel}"[:48]
        existing = db.query(ClubLedger.id).filter_by(
            user_realm="customer", kind="reward_refund", ref_type=ref_type, ref_id=purchase.id
        ).first()
        if existing:
            continue
        batch = ClubBatch(
            user_realm="customer",
            user_id=purchase.user_id,
            points_total=points,
            points_left=points,
            status="available",
            channel=channel,
            source_kind="reward_refund",
            earned_at=now,
            finalize_at=now,
            expires_at=core.expiry_at(now, cfg.expiry_days),
        )
        db.add(batch)
        db.flush()
        db.add(ClubLedger(
            user_realm="customer",
            user_id=purchase.user_id,
            kind="reward_refund",
            channel=channel,
            points=points,
            batch_id=batch.id,
            ref_type=ref_type,
            ref_id=purchase.id,
            note="بازگشت امتیاز بابت صادرنشدن جایزه",
            actor="system",
            created_at=now,
        ))
    purchase.status = "failed"
    account.balance_cache = core.balance(db, purchase.user_id, now)
    db.flush()


def _close_by_source(client: httpx.Client, base: str, headers: dict[str, str], source_ref: str) -> bool:
    response = client.post(
        f"{base}/internal/club/discount-codes/close-by-source",
        headers=headers,
        json={"source": "club_reward", "source_ref": source_ref},
    )
    response.raise_for_status()
    result = response.json()
    return result.get("safe_to_refund") is True


def _issue_code(db: Session, purchase: ClubRewardPurchase, reward: ClubReward | None,
                cfg: ClubSettings, now: datetime) -> dict:
    snapshot = json.loads(purchase.snapshot_json or "{}")
    if reward is None and not snapshot.get("discount_kind"):
        raise HTTPException(409, detail={"code": "reward_snapshot_missing"})
    if "code" not in snapshot:
        prefix = re.sub(r"[^A-Z0-9]", "", (cfg.code_prefix or "").upper())[:12] or "CLB"
        snapshot["code"] = f"{prefix}{secrets.token_hex(5).upper()}"
        snapshot["channel_scope"] = snapshot.get("channel_scope") or (reward.channel_scope if reward else "all")
        valid_days = max(0, int(snapshot.get("code_valid_days", reward.code_valid_days if reward else 0) or 0))
        snapshot["valid_until"] = (now + timedelta(days=valid_days)).isoformat() if valid_days else None
        purchase.snapshot_json = json.dumps(snapshot, ensure_ascii=False)
        db.commit()

    source_ref = f"club_reward:{purchase.id}"
    base = settings.orders_service_url.strip().rstrip("/")
    token = settings.internal_api_token.strip()
    if not base or not token:
        _refund_points(db, purchase, cfg, now)
        db.commit()
        raise HTTPException(502, detail={"code": "reward_issue_failed", "message_fa": "صدور کد جایزه ممکن نشد"})

    headers = {"X-Internal-Token": token}
    payload = {
        "code": snapshot["code"],
        "kind": snapshot.get("discount_kind", reward.discount_kind if reward else ""),
        "value": int(snapshot.get("discount_value", reward.discount_value if reward else 0)),
        "min_order_toman": snapshot.get("min_order_toman", reward.min_order_toman if reward else None),
        "max_cap_toman": snapshot.get("max_cap_toman", reward.max_cap_toman if reward else None),
        "valid_until": snapshot["valid_until"],
        "restrict_user_id": purchase.user_id,
        "source": "club_reward",
        "source_ref": source_ref,
        "club_channel_scope": snapshot.get("channel_scope", "all"),
        "note": f"جایزه باشگاه: {snapshot.get('title_fa', reward.title_fa if reward else 'باشگاه')}",
    }
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.post(f"{base}/internal/club/discount-codes", headers=headers, json=payload)
            response.raise_for_status()
            issued = response.json()
            issued_code = str(issued.get("code") or "").strip()
            if not issued_code:
                raise ValueError("Orders did not return the issued club reward code")
    except Exception as exc:
        # A failed response can follow a committed code create. Close by stable source ref
        # before refunding points; if Orders is unreachable, keep the redemption retryable.
        try:
            with httpx.Client(timeout=5.0) as client:
                closed = _close_by_source(client, base, headers, source_ref)
        except Exception:
            closed = False
        if not closed:
            purchase.status = "issuing"
            db.commit()
            raise HTTPException(503, detail={"code": "reward_issue_pending", "message_fa": "صدور کد در حال بررسی است"}) from exc
        _refund_points(db, purchase, cfg, now)
        db.commit()
        raise HTTPException(502, detail={"code": "reward_issue_failed", "message_fa": "صدور کد جایزه ممکن نشد"}) from exc

    purchase.discount_code_id = int(issued["id"])
    snapshot["code"] = issued_code
    purchase.snapshot_json = json.dumps(snapshot, ensure_ascii=False)
    purchase.status = "issued"
    db.commit()
    return _purchase_result(purchase)


class RedeemBody(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=80)
    channel: str = Field("retail", pattern="^(retail|wholesale)$")


@router.get("/rewards")
def list_rewards(channel: str = "retail", user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    if channel not in ("retail", "wholesale"):
        raise HTTPException(422, detail={"code": "invalid_channel"})
    cfg = core.get_settings(db)
    if not cfg.enabled:
        return {"enabled": False, "rewards": []}
    now = datetime.now(timezone.utc)
    rows = db.query(ClubReward).filter(ClubReward.active.is_(True)).order_by(
        ClubReward.sort_order, ClubReward.id
    ).all()
    rewards = [{
        "id": row.id,
        "title_fa": row.title_fa,
        "points_cost": row.points_cost,
        "discount_kind": row.discount_kind,
        "discount_value": row.discount_value,
        "max_cap_toman": row.max_cap_toman,
        "min_order_toman": row.min_order_toman,
        "channel_scope": row.channel_scope,
    } for row in rows if _reward_visible(db, row, user_id, channel, now)]
    return {"enabled": True, "rewards": rewards}


@router.post("/rewards/{reward_id}/redeem")
def redeem_reward(reward_id: int, body: RedeemBody, user_id: int = Depends(_user_id),
                  db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    cfg = core.get_settings(db)
    if not cfg.enabled:
        raise HTTPException(409, detail={"code": "club_disabled", "message_fa": "باشگاه فعال نیست"})

    account = core.lock_account(db, user_id)
    purchase = db.query(ClubRewardPurchase).filter_by(
        user_id=user_id, idempotency_key=body.idempotency_key
    ).first()
    if purchase:
        if purchase.reward_id != reward_id:
            raise HTTPException(409, detail={"code": "idempotency_key_conflict"})
        if purchase.status == "issued":
            return _purchase_result(purchase)
        if purchase.status == "failed":
            raise HTTPException(502, detail={"code": "reward_issue_failed", "message_fa": "صدور کد جایزه انجام نشد"})
        reward = db.get(ClubReward, reward_id)
        return _issue_code(db, purchase, reward, cfg, now)

    # Lock order is account first, then the shared reward row. Admin edits lock only
    # the reward row, so redemption cannot race another customer through stock checks.
    reward = (db.query(ClubReward).filter(ClubReward.id == reward_id)
              .with_for_update().populate_existing().first())
    if reward is None or not _reward_visible(db, reward, user_id, body.channel, now):
        raise HTTPException(404, detail={"code": "reward_not_found", "message_fa": "جایزه در دسترس نیست"})
    spent = db.query(ClubRewardPurchase.id).filter(
        ClubRewardPurchase.reward_id == reward_id,
        ClubRewardPurchase.status.in_(("issuing", "issued")),
    )
    if reward.stock_total is not None and spent.count() >= int(reward.stock_total):
        raise HTTPException(409, detail={"code": "reward_out_of_stock", "message_fa": "موجودی جایزه تمام شده است"})
    if reward.per_user_limit is not None and spent.filter(ClubRewardPurchase.user_id == user_id).count() >= int(reward.per_user_limit):
        raise HTTPException(409, detail={"code": "reward_user_limit", "message_fa": "سهمیه دریافت این جایزه تکمیل شده است"})

    reference = "reward-" + hashlib.sha256(f"{user_id}:{body.idempotency_key}".encode()).hexdigest()[:29]
    try:
        taken = core.fifo_take(db, user_id, int(reward.points_cost), reference=reference, now=now)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, detail={"code": "insufficient_points", "message_fa": "امتیاز کافی نیست"}) from exc
    if int(reward.points_cost) <= 0 or not taken:
        db.rollback()
        raise HTTPException(409, detail={"code": "invalid_reward_cost", "message_fa": "هزینه جایزه معتبر نیست"})

    debited_batches = db.query(ClubBatch.id, ClubBatch.channel).filter(
        ClubBatch.id.in_([batch_id for batch_id, _amount in taken])
    ).all()
    channels_by_batch = {int(batch_id): channel for batch_id, channel in debited_batches}
    debit_by_channel: dict[str, int] = {}
    for batch_id, amount in taken:
        channel = channels_by_batch.get(int(batch_id), "retail")
        debit_by_channel[channel] = debit_by_channel.get(channel, 0) + int(amount)
    purchase = ClubRewardPurchase(
        user_id=user_id,
        reward_id=reward_id,
        points_spent=int(reward.points_cost),
        idempotency_key=body.idempotency_key,
        status="issuing",
        snapshot_json=json.dumps({
            "channel_scope": reward.channel_scope,
            "debit_by_channel": debit_by_channel,
            "discount_kind": reward.discount_kind,
            "discount_value": int(reward.discount_value),
            "min_order_toman": reward.min_order_toman,
            "max_cap_toman": reward.max_cap_toman,
            "code_valid_days": int(reward.code_valid_days or 0),
            "title_fa": reward.title_fa,
        }, ensure_ascii=False),
    )
    db.add(purchase)
    try:
        db.flush()
        account.balance_cache = core.balance(db, user_id, now)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        existing = db.query(ClubRewardPurchase).filter_by(
            user_id=user_id, idempotency_key=body.idempotency_key
        ).first()
        if existing and existing.status == "issued":
            return _purchase_result(existing)
        raise HTTPException(409, detail={"code": "idempotency_key_conflict"}) from exc

    return _issue_code(db, purchase, reward, cfg, now)
