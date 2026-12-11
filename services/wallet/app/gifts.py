"""Campaign-backed wallet gifts, idempotent top-up awards, and expiry postings."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.ledger import PostingSpec, ensure_account, post_txn, write_audit
from app.models import (
    WalletGiftCampaign,
    WalletGiftEvent,
    WalletGiftGrant,
    WalletGiftLot,
    WalletAccount,
    WalletTransaction,
)


TEHRAN = ZoneInfo("Asia/Tehran")
HOLDER_TYPES = frozenset({"customer", "vendor", "creator"})


class GiftError(Exception):
    def __init__(self, status_code: int, code: str, message_fa: str):
        super().__init__(message_fa)
        self.status_code = status_code
        self.code = code
        self.message_fa = message_fa


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _date(value: str, field: str) -> date:
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise GiftError(422, "invalid_campaign_date", f"تاریخ {field} معتبر نیست.")
    if parsed.isoformat() != value:
        raise GiftError(422, "invalid_campaign_date", f"تاریخ {field} باید به شکل YYYY-MM-DD باشد.")
    return parsed


def _date_window(starts_on: str, ends_on: str) -> tuple[datetime, datetime]:
    start_date = _date(starts_on, "شروع")
    end_date = _date(ends_on, "پایان")
    if end_date < start_date:
        raise GiftError(422, "invalid_campaign_date_range", "تاریخ پایان باید هم‌روز یا پس از تاریخ شروع باشد.")
    start_at = datetime.combine(start_date, time.min, tzinfo=TEHRAN).astimezone(timezone.utc)
    end_at = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=TEHRAN).astimezone(timezone.utc)
    return start_at, end_at


def _as_tehran(value: datetime) -> datetime:
    return _utc(value).astimezone(TEHRAN)


def campaign_out(campaign: WalletGiftCampaign) -> dict:
    start_local = _as_tehran(campaign.starts_at)
    end_local = _as_tehran(campaign.ends_at)
    return {
        "id": campaign.id,
        "name_fa": campaign.name_fa,
        "holder_types": list(campaign.holder_types or []),
        "trigger": campaign.trigger,
        "bonus_bp": campaign.bonus_bp,
        "fixed_amount": campaign.fixed_amount,
        "min_topup_toman": campaign.min_topup_toman,
        "max_bonus_per_txn": campaign.max_bonus_per_txn,
        "max_bonus_per_holder": campaign.max_bonus_per_holder,
        "total_budget_toman": campaign.total_budget_toman,
        "spent_toman": int(campaign.spent_toman or 0),
        "starts_on": start_local.date().isoformat(),
        "ends_on": (end_local.date() - timedelta(days=1)).isoformat(),
        "gift_valid_days": campaign.gift_valid_days,
        "active": bool(campaign.active),
        "created_by": campaign.created_by,
        "approved_by": campaign.approved_by,
        "created_at": campaign.created_at.isoformat() if campaign.created_at else None,
    }


def grant_out(grant: WalletGiftGrant) -> dict:
    return {
        "id": grant.id,
        "campaign_id": grant.campaign_id,
        "holder_type": grant.holder_type,
        "holder_id": grant.holder_id,
        "amount_toman": int(grant.amount_toman),
        "status": grant.status,
        "source_type": grant.source_type,
        "source_ref": grant.source_ref,
        "transaction_id": grant.transaction_id,
        "expires_at": grant.expires_at.isoformat() if grant.expires_at else None,
        "requested_by": grant.requested_by,
        "approved_by": grant.approved_by,
        "created_at": grant.created_at.isoformat() if grant.created_at else None,
    }


def active_campaigns_for_holder(db: Session, holder_type: str, *, now: datetime | None = None) -> list[dict]:
    if not settings.feature_wallet or not settings.feature_wallet_gifts or holder_type not in HOLDER_TYPES:
        return []
    now_utc = _utc(now or datetime.now(timezone.utc))
    campaigns = db.execute(
        select(WalletGiftCampaign)
        .where(
            WalletGiftCampaign.active.is_(True),
            WalletGiftCampaign.starts_at <= now_utc,
            WalletGiftCampaign.ends_at > now_utc,
        )
        .order_by(WalletGiftCampaign.starts_at.asc(), WalletGiftCampaign.id.asc())
    ).scalars().all()
    result = []
    for campaign in campaigns:
        if holder_type not in (campaign.holder_types or []):
            continue
        result.append({
            "id": campaign.id,
            "name_fa": campaign.name_fa,
            "trigger": campaign.trigger,
            "starts_on": campaign_out(campaign)["starts_on"],
            "ends_on": campaign_out(campaign)["ends_on"],
            "gift_valid_days": campaign.gift_valid_days,
            "min_topup_toman": campaign.min_topup_toman,
            "bonus_bp": campaign.bonus_bp,
            "fixed_amount": campaign.fixed_amount,
            "max_bonus_per_txn": campaign.max_bonus_per_txn,
        })
    return result


def _campaign_window_open(campaign: WalletGiftCampaign, now: datetime) -> bool:
    return bool(campaign.active and _utc(campaign.starts_at) <= now < _utc(campaign.ends_at))


def _reserved_amount(db: Session, campaign_id: int) -> int:
    value = db.scalar(select(func.coalesce(func.sum(WalletGiftGrant.amount_toman), 0)).where(
        WalletGiftGrant.campaign_id == campaign_id,
        WalletGiftGrant.status == "proposed",
    ))
    return int(value or 0)


def _holder_campaign_amount(db: Session, campaign_id: int, holder_type: str, holder_id: str) -> int:
    value = db.scalar(select(func.coalesce(func.sum(WalletGiftGrant.amount_toman), 0)).where(
        WalletGiftGrant.campaign_id == campaign_id,
        WalletGiftGrant.holder_type == holder_type,
        WalletGiftGrant.holder_id == str(holder_id),
        WalletGiftGrant.status.in_(("proposed", "credited")),
    ))
    return int(value or 0)


def _available_budget(campaign: WalletGiftCampaign, db: Session) -> int | None:
    if campaign.total_budget_toman is None:
        return None
    return max(0, int(campaign.total_budget_toman) - int(campaign.spent_toman or 0) - _reserved_amount(db, campaign.id))


def _bonus_amount(campaign: WalletGiftCampaign, topup_toman: int) -> int:
    if campaign.min_topup_toman is not None and topup_toman < int(campaign.min_topup_toman):
        return 0
    if campaign.fixed_amount is not None:
        amount = int(campaign.fixed_amount)
    elif campaign.bonus_bp is not None:
        amount = topup_toman * int(campaign.bonus_bp) // 10_000
    else:
        return 0
    if campaign.max_bonus_per_txn is not None:
        amount = min(amount, int(campaign.max_bonus_per_txn))
    return max(0, amount)


def _new_lot(db: Session, campaign: WalletGiftCampaign, holder_type: str, holder_id: str, amount: int, now: datetime) -> WalletGiftLot:
    expires_at = now + timedelta(days=int(campaign.gift_valid_days)) if campaign.gift_valid_days is not None else None
    account = ensure_account(db, holder_type, holder_id, "gift")
    lot = WalletGiftLot(
        account_id=account.id,
        campaign_id=campaign.id,
        amount_toman=amount,
        remaining_toman=0,
        expires_at=expires_at,
    )
    db.add(lot)
    db.flush()
    return lot


def _post_grant(db: Session, grant: WalletGiftGrant, campaign: WalletGiftCampaign, *, actor: str, idempotency_key: str) -> WalletTransaction:
    now = datetime.now(timezone.utc)
    lot = _new_lot(db, campaign, grant.holder_type, grant.holder_id, int(grant.amount_toman), now)
    txn = post_txn(
        db,
        "gift_grant",
        [
            PostingSpec(grant.holder_type, grant.holder_id, "gift", int(grant.amount_toman), lot.id),
            PostingSpec("system", "promo_expense", "clearing", -int(grant.amount_toman)),
        ],
        idempotency_key,
        ref_type="gift_campaign",
        ref_id=str(campaign.id),
        holder_type=grant.holder_type,
        holder_id=grant.holder_id,
        actor=actor,
        note_fa=f"هدیهٔ کمپین {campaign.name_fa}",
    )
    grant.status = "credited"
    grant.transaction_id = txn.id
    grant.lot_id = lot.id
    grant.expires_at = lot.expires_at
    return txn


def evaluate_topup_gifts(
    db: Session,
    *,
    holder_type: str,
    holder_id: str | int,
    payment_id: int,
    amount_toman: int,
    now: datetime | None = None,
) -> dict:
    """Award all eligible campaigns for one verified payment in one balanced txn."""
    holder_id = str(holder_id)
    payment_id = int(payment_id)
    amount_toman = int(amount_toman)
    if holder_type not in {"customer", "vendor"} or not holder_id or payment_id <= 0 or amount_toman <= 0:
        raise GiftError(422, "invalid_gift_payment", "پرداخت برای محاسبهٔ هدیه معتبر نیست.")

    event_key = f"gift:{payment_id}"
    dialect = db.get_bind().dialect.name
    event_values = {"event_key": event_key, "holder_type": holder_type, "holder_id": holder_id, "amount_toman": 0}
    if dialect == "postgresql":
        result = db.execute(pg_insert(WalletGiftEvent).values(**event_values).on_conflict_do_nothing(index_elements=["event_key"]))
    elif dialect == "sqlite":
        result = db.execute(sqlite_insert(WalletGiftEvent).values(**event_values).on_conflict_do_nothing(index_elements=["event_key"]))
    else:
        if db.get(WalletGiftEvent, event_key) is not None:
            result = None
        else:
            db.add(WalletGiftEvent(**event_values))
            db.flush()
            result = type("InsertResult", (), {"rowcount": 1})()
    if result is None or result.rowcount == 0:
        event = db.get(WalletGiftEvent, event_key)
        if event is not None and (event.holder_type != holder_type or event.holder_id != holder_id):
            raise GiftError(409, "gift_payment_conflict", "شناسهٔ پرداخت قبلاً برای دارندهٔ دیگری ارزیابی شده است.")
        return {"gifted_toman": int(event.amount_toman if event else 0), "campaign_count": int(db.scalar(
            select(func.count()).select_from(WalletGiftGrant).where(
                WalletGiftGrant.source_type == "payment", WalletGiftGrant.source_ref == str(payment_id),
            )
        ) or 0), "transaction_id": event.transaction_id if event else None}

    event = db.get(WalletGiftEvent, event_key)
    if not settings.feature_wallet or not settings.feature_wallet_gifts:
        event.amount_toman = 0
        db.flush()
        return {"gifted_toman": 0, "campaign_count": 0, "transaction_id": None}
    now_utc = _utc(now or datetime.now(timezone.utc))
    campaigns = db.execute(
        select(WalletGiftCampaign)
        .where(
            WalletGiftCampaign.active.is_(True),
            WalletGiftCampaign.trigger == "topup_bonus",
            WalletGiftCampaign.starts_at <= now_utc,
            WalletGiftCampaign.ends_at > now_utc,
        )
        .order_by(WalletGiftCampaign.id.asc())
        .with_for_update()
    ).scalars().all()
    specs: list[PostingSpec] = []
    grants: list[WalletGiftGrant] = []
    total = 0
    for campaign in campaigns:
        if holder_type not in (campaign.holder_types or []):
            continue
        requested = _bonus_amount(campaign, amount_toman)
        if requested <= 0:
            continue
        holder_total = _holder_campaign_amount(db, campaign.id, holder_type, holder_id)
        if campaign.max_bonus_per_holder is not None:
            requested = min(requested, max(0, int(campaign.max_bonus_per_holder) - holder_total))
        budget_left = _available_budget(campaign, db)
        if budget_left is not None:
            requested = min(requested, budget_left)
        if requested <= 0:
            continue
        lot = _new_lot(db, campaign, holder_type, holder_id, requested, now_utc)
        grant = WalletGiftGrant(
            campaign_id=campaign.id,
            holder_type=holder_type,
            holder_id=holder_id,
            source_type="payment",
            source_ref=str(payment_id),
            amount_toman=requested,
            status="credited",
            idempotency_key=f"gift:{payment_id}:{campaign.id}",
            lot_id=lot.id,
            expires_at=lot.expires_at,
            requested_by="system:payments",
        )
        db.add(grant)
        db.flush()
        grants.append(grant)
        specs.append(PostingSpec(holder_type, holder_id, "gift", requested, lot.id))
        total += requested
        campaign.spent_toman = int(campaign.spent_toman or 0) + requested

    txn = None
    if specs:
        specs.append(PostingSpec("system", "promo_expense", "clearing", -total))
        txn = post_txn(
            db,
            "gift_grant",
            specs,
            event_key,
            ref_type="payment",
            ref_id=str(payment_id),
            holder_type=holder_type,
            holder_id=holder_id,
            actor="system:payments",
            note_fa="هدیهٔ کمپین شارژ کیف پول",
        )
        for grant in grants:
            grant.transaction_id = txn.id
    event.amount_toman = total
    event.transaction_id = txn.id if txn else None
    db.flush()
    return {"gifted_toman": total, "campaign_count": len(grants), "transaction_id": txn.id if txn else None}


def create_campaign(db: Session, *, values: dict, actor: str) -> WalletGiftCampaign:
    name = str(values.get("name_fa", "")).strip()
    holder_types = list(dict.fromkeys(values.get("holder_types") or []))
    trigger = str(values.get("trigger") or "")
    if len(name) < 2 or len(name) > 160:
        raise GiftError(422, "invalid_campaign_name", "نام کمپین باید بین ۲ تا ۱۶۰ نویسه باشد.")
    if not holder_types or any(item not in HOLDER_TYPES for item in holder_types):
        raise GiftError(422, "invalid_campaign_holders", "حداقل یک نوع دارندهٔ معتبر انتخاب کنید.")
    if trigger not in {"topup_bonus", "manual_grant"}:
        raise GiftError(422, "unsupported_campaign_trigger", "این نوع کمپین در این مرحله قابل اجرا نیست.")
    fixed = values.get("fixed_amount")
    bp = values.get("bonus_bp")
    if (fixed is None) == (bp is None):
        raise GiftError(422, "invalid_campaign_bonus", "دقیقاً یکی از هدیهٔ ثابت یا درصد هدیه را مشخص کنید.")
    if fixed is not None and int(fixed) <= 0 or bp is not None and int(bp) <= 0:
        raise GiftError(422, "invalid_campaign_bonus", "مبلغ یا درصد هدیه باید مثبت باشد.")
    if trigger == "manual_grant" and (fixed is None or bp is not None or values.get("min_topup_toman") is not None):
        raise GiftError(422, "invalid_manual_campaign", "کمپین هدیهٔ دستی باید مبلغ ثابت داشته باشد و شرط شارژ ندارد.")
    numeric_fields = (
        "min_topup_toman", "max_bonus_per_txn", "max_bonus_per_holder", "total_budget_toman", "gift_valid_days",
    )
    for field in numeric_fields:
        value = values.get(field)
        if value is not None and int(value) <= 0:
            raise GiftError(422, "invalid_campaign_limit", "سقف‌ها، بودجه و مهلت هدیه باید مثبت باشند.")
    max_per_txn = values.get("max_bonus_per_txn")
    if fixed is not None and max_per_txn is not None and int(fixed) > int(max_per_txn):
        raise GiftError(422, "invalid_campaign_limit", "مبلغ ثابت هدیه از سقف هر تراکنش بیشتر است.")
    starts_at, ends_at = _date_window(values.get("starts_on"), values.get("ends_on"))
    campaign = WalletGiftCampaign(
        name_fa=name,
        holder_types=holder_types,
        trigger=trigger,
        bonus_bp=int(bp) if bp is not None else None,
        fixed_amount=int(fixed) if fixed is not None else None,
        min_topup_toman=int(values["min_topup_toman"]) if values.get("min_topup_toman") is not None else None,
        max_bonus_per_txn=int(max_per_txn) if max_per_txn is not None else None,
        max_bonus_per_holder=int(values["max_bonus_per_holder"]) if values.get("max_bonus_per_holder") is not None else None,
        total_budget_toman=int(values["total_budget_toman"]) if values.get("total_budget_toman") is not None else None,
        spent_toman=0,
        starts_at=starts_at,
        ends_at=ends_at,
        gift_valid_days=int(values["gift_valid_days"]) if values.get("gift_valid_days") is not None else None,
        active=bool(values.get("active", False)),
        created_by=actor[:128],
    )
    db.add(campaign)
    db.flush()
    write_audit(db, actor_type="admin", actor_id=actor, action="gift_campaign.created", entity="gift_campaign",
                entity_id=campaign.id, after={"name_fa": name, "trigger": trigger, "holder_types": holder_types,
                                               "active": campaign.active})
    return campaign


def request_manual_grant(
    db: Session,
    *,
    campaign_id: int,
    holder_type: str,
    holder_id: str,
    request_key: str,
    actor: str,
    now: datetime | None = None,
) -> WalletGiftGrant:
    holder_id = str(holder_id).strip()
    if holder_type not in HOLDER_TYPES or not holder_id or len(holder_id) > 128:
        raise GiftError(422, "invalid_gift_holder", "نوع و شناسهٔ دارندهٔ هدیه معتبر نیست.")
    if holder_type == "customer" and not holder_id.isdigit():
        raise GiftError(422, "invalid_gift_holder", "شناسهٔ مشتری باید عددی باشد.")
    if len(request_key.strip()) < 8 or len(request_key) > 120:
        raise GiftError(422, "gift_idempotency_required", "کلید تکرارناپذیری هدیه معتبر نیست.")
    digest = hashlib.sha256(f"{actor}:{campaign_id}:{holder_type}:{holder_id}:{request_key}".encode()).hexdigest()
    idempotency_key = f"gift:manual:{digest}"
    existing = db.scalar(select(WalletGiftGrant).where(WalletGiftGrant.idempotency_key == idempotency_key))
    if existing is not None:
        return existing
    campaign = db.execute(select(WalletGiftCampaign).where(WalletGiftCampaign.id == campaign_id).with_for_update()).scalar_one_or_none()
    if campaign is None:
        raise GiftError(404, "gift_campaign_not_found", "کمپین هدیه پیدا نشد.")
    existing = db.scalar(select(WalletGiftGrant).where(WalletGiftGrant.idempotency_key == idempotency_key))
    if existing is not None:
        return existing
    now_utc = _utc(now or datetime.now(timezone.utc))
    if campaign.trigger != "manual_grant" or not _campaign_window_open(campaign, now_utc):
        raise GiftError(409, "gift_campaign_inactive", "کمپین هدیهٔ دستی فعال یا در بازهٔ زمانی مجاز نیست.")
    if holder_type not in (campaign.holder_types or []):
        raise GiftError(422, "gift_holder_not_targeted", "این کمپین برای نوع دارندهٔ انتخاب‌شده تعریف نشده است.")
    amount = int(campaign.fixed_amount or 0)
    if amount <= 0:
        raise GiftError(409, "gift_campaign_unconfigured", "مبلغ هدیهٔ این کمپین تنظیم نشده است.")
    if campaign.max_bonus_per_holder is not None and _holder_campaign_amount(db, campaign.id, holder_type, holder_id) + amount > int(campaign.max_bonus_per_holder):
        raise GiftError(409, "gift_holder_limit_reached", "سقف هدیهٔ این دارنده پر شده است.")
    budget_left = _available_budget(campaign, db)
    if budget_left is not None and amount > budget_left:
        raise GiftError(409, "gift_campaign_budget_exhausted", "بودجهٔ باقی‌ماندهٔ کمپین برای این هدیه کافی نیست.")
    grant = WalletGiftGrant(
        campaign_id=campaign.id,
        holder_type=holder_type,
        holder_id=holder_id,
        source_type="manual",
        source_ref=idempotency_key,
        amount_toman=amount,
        status="proposed" if settings.maker_checker_enabled else "credited",
        idempotency_key=idempotency_key,
        requested_by=actor[:128],
    )
    db.add(grant)
    db.flush()
    if settings.maker_checker_enabled:
        write_audit(db, actor_type="admin", actor_id=actor, action="gift_grant.proposed", entity="gift_grant",
                    entity_id=grant.id, after={"campaign_id": campaign.id, "holder_type": holder_type,
                                               "holder_id": holder_id, "amount_toman": amount})
    else:
        campaign.spent_toman = int(campaign.spent_toman or 0) + amount
        _post_grant(db, grant, campaign, actor=f"admin:{actor[:128]}", idempotency_key=f"gift:manual:{grant.id}")
        grant.decided_at = datetime.now(timezone.utc)
        write_audit(db, actor_type="admin", actor_id=actor, action="gift_grant.credited", entity="gift_grant",
                    entity_id=grant.id, after={"campaign_id": campaign.id, "holder_type": holder_type,
                                               "holder_id": holder_id, "amount_toman": amount})
    db.flush()
    return grant


def decide_manual_grant(db: Session, *, grant_id: int, status: str, reason_fa: str, actor: str) -> WalletGiftGrant:
    grant = db.execute(select(WalletGiftGrant).where(WalletGiftGrant.id == grant_id).with_for_update()).scalar_one_or_none()
    if grant is None:
        raise GiftError(404, "gift_grant_not_found", "درخواست هدیه پیدا نشد.")
    if grant.source_type != "manual" or grant.status != "proposed":
        raise GiftError(409, "gift_grant_already_decided", "این درخواست هدیه قبلاً تعیین تکلیف شده است.")
    actor = actor[:128]
    if settings.maker_checker_enabled and grant.requested_by == actor:
        raise GiftError(409, "maker_checker_separation_required", "درخواست هدیه را فرد دیگری باید بررسی کند.")
    if status not in {"approved", "rejected"}:
        raise GiftError(422, "invalid_gift_decision", "وضعیت بررسی هدیه معتبر نیست.")
    if status == "rejected" and len(reason_fa.strip()) < 3:
        raise GiftError(422, "gift_rejection_reason_required", "برای رد هدیه، دلیل کوتاهی بنویسید.")
    campaign = db.execute(select(WalletGiftCampaign).where(WalletGiftCampaign.id == grant.campaign_id).with_for_update()).scalar_one()
    before = {"status": grant.status}
    grant.approved_by = actor
    grant.decided_at = datetime.now(timezone.utc)
    if status == "approved":
        campaign.spent_toman = int(campaign.spent_toman or 0) + int(grant.amount_toman)
        _post_grant(db, grant, campaign, actor=f"admin:{actor}", idempotency_key=f"gift:manual:{grant.id}")
        action = "gift_grant.credited"
    else:
        grant.status = "rejected"
        action = "gift_grant.rejected"
    write_audit(db, actor_type="admin", actor_id=actor, action=action, entity="gift_grant", entity_id=grant.id,
                before=before, after={"status": grant.status, "reason_fa": reason_fa.strip()})
    db.flush()
    return grant


def expire_gift_lots(db: Session, *, now: datetime | None = None, limit: int = 500) -> int:
    """Expire spent/unspent gift lots during the allowed Tehran maintenance window."""
    now_utc = _utc(now or datetime.now(timezone.utc))
    if now_utc.astimezone(TEHRAN).hour < 8:
        return 0
    lots = db.execute(
        select(WalletGiftLot)
        .where(WalletGiftLot.remaining_toman > 0, WalletGiftLot.expires_at.is_not(None), WalletGiftLot.expires_at <= now_utc)
        .order_by(WalletGiftLot.expires_at.asc(), WalletGiftLot.id.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).scalars().all()
    expired = 0
    for lot in lots:
        amount = int(lot.remaining_toman)
        if amount <= 0:
            continue
        account = db.get(WalletAccount, lot.account_id)
        if account is None:
            continue
        post_txn(
            db,
            "gift_expire",
            [
                PostingSpec(account.holder_type, account.holder_id, "gift", -amount, lot.id),
                PostingSpec("system", "gift_expired", "clearing", amount),
            ],
            f"gift-expire:{lot.id}",
            ref_type="gift_lot",
            ref_id=str(lot.id),
            holder_type=account.holder_type,
            holder_id=account.holder_id,
            actor="system:wallet-worker",
            note_fa="انقضای هدیهٔ کیف پول",
        )
        expired += 1
    return expired
