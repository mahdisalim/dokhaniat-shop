"""Points calculations and balance-safe FIFO mutations used by the club worker."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.points.models import ClubAccount, ClubBatch, ClubLedger, ClubSettings


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def points_for(base_toman: int, rate_toman: int | None, points_per_unit: int | None,
               cap: int | None = None) -> int:
    """Use integer arithmetic only; rate/cap <= 0 disables earning."""
    base, rate, units = max(0, int(base_toman or 0)), int(rate_toman or 0), int(points_per_unit or 0)
    if base <= 0 or rate <= 0 or units <= 0:
        return 0
    points = (base // rate) * units
    return min(points, max(0, int(cap))) if cap is not None else points


def get_settings(db: Session) -> ClubSettings:
    row = db.get(ClubSettings, 1)
    if row is None:
        row = ClubSettings(id=1, enabled=False, b2b_points_enabled=False)
        db.add(row)
        db.flush()
    return row


def ensure_account(db: Session, user_id: int) -> ClubAccount:
    row = db.get(ClubAccount, int(user_id))
    if row is None:
        row = ClubAccount(user_id=int(user_id), balance_cache=0)
        db.add(row)
        db.flush()
    return row


def lock_account(db: Session, user_id: int) -> ClubAccount:
    """Serialize wallet mutations for one customer."""
    account = ensure_account(db, user_id)
    return (db.query(ClubAccount).filter(ClubAccount.user_id == int(user_id))
            .with_for_update().populate_existing().one())


def balance(db: Session, user_id: int, now: datetime | None = None) -> int:
    now = now or now_utc()
    return int(db.query(func.coalesce(func.sum(ClubBatch.points_left), 0)).filter(
        ClubBatch.user_id == int(user_id), ClubBatch.status == "available",
        (ClubBatch.expires_at.is_(None)) | (ClubBatch.expires_at > now),
    ).scalar() or 0)


def fifo_take(db: Session, user_id: int, points: int, *, reference: str,
              now: datetime | None = None) -> list[tuple[int, int]]:
    """Consume batches in expiry order. Fails before writing if the wallet is insufficient."""
    need, now = int(points), now or now_utc()
    if need <= 0:
        return []
    reference = (reference or "").strip()
    if not reference:
        raise ValueError("a stable spend reference is required")
    ref_type = f"spend:{reference[:36]}"
    if db.query(ClubLedger.id).filter(ClubLedger.kind == "spend", ClubLedger.ref_type == ref_type).first():
        return []
    account = lock_account(db, user_id)
    rows = db.query(ClubBatch).filter(ClubBatch.user_id == int(user_id), ClubBatch.status == "available",
        ClubBatch.points_left > 0, (ClubBatch.expires_at.is_(None)) | (ClubBatch.expires_at > now)).all()
    far_future = datetime.max.replace(tzinfo=timezone.utc)
    rows.sort(key=lambda row: (_aware(row.expires_at) or far_future, row.id))
    if sum(int(row.points_left) for row in rows) < need:
        raise ValueError("امتیاز کافی نیست")
    taken = []
    for row in rows:
        if not need:
            break
        amount = min(need, int(row.points_left))
        row.points_left -= amount
        need -= amount
        taken.append((row.id, amount))
        db.add(ClubLedger(user_id=int(user_id), kind="spend", channel=row.channel, points=-amount,
                          batch_id=row.id, ref_type=ref_type, ref_id=row.id,
                          note="مصرف امتیاز به ترتیب انقضا", actor="system", created_at=now))
    db.flush()
    account.balance_cache = balance(db, user_id, now)
    return taken


def expire_due(db: Session, now: datetime | None = None, limit: int = 500) -> int:
    now = now or now_utc()
    rows = db.query(ClubBatch).filter(ClubBatch.status == "available", ClubBatch.points_left > 0,
                                     ClubBatch.expires_at.is_not(None), ClubBatch.expires_at <= now).order_by(
                                         ClubBatch.expires_at, ClubBatch.id).limit(limit).all()
    for batch in rows:
        points = int(batch.points_left)
        batch.points_left = 0
        batch.status = "expired"
        db.add(ClubLedger(user_id=batch.user_id, kind="expire", channel=batch.channel, points=-points,
                          ref_type="batch", ref_id=batch.id, note="انقضای امتیاز", actor="system", created_at=now))
        account = ensure_account(db, batch.user_id)
        account.balance_cache = max(0, int(account.balance_cache or 0) - points)
    db.flush()
    return len(rows)


def expiry_at(earned_at: datetime, days: int | None) -> datetime | None:
    return earned_at + timedelta(days=int(days)) if days and int(days) > 0 else None
