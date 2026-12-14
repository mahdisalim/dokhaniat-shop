"""Points calculations and balance-safe FIFO mutations used by the club worker."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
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
        dialect = db.bind.dialect.name if db.bind is not None else ""
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
            db.execute(insert(ClubSettings).values(id=1).on_conflict_do_nothing(index_elements=["id"]))
        elif dialect == "sqlite":
            try:
                db.add(ClubSettings(id=1, enabled=False, b2b_points_enabled=False))
                db.flush()
            except IntegrityError:
                db.rollback()
        else:
            db.add(ClubSettings(id=1, enabled=False, b2b_points_enabled=False))
            db.flush()
        row = db.query(ClubSettings).filter_by(id=1).populate_existing().one()
    return row


def ensure_account(db: Session, user_id: int, user_realm: str = "customer") -> ClubAccount:
    user_id = int(user_id)
    user_realm = _valid_user_realm(user_realm)
    row = db.get(ClubAccount, (user_realm, user_id))
    if row is not None:
        return row
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
        db.execute(insert(ClubAccount).values(user_realm=user_realm, user_id=user_id, balance_cache=0).on_conflict_do_nothing(
            index_elements=["user_realm", "user_id"]))
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
        db.execute(insert(ClubAccount).values(user_realm=user_realm, user_id=user_id, balance_cache=0).on_conflict_do_nothing(
            index_elements=["user_realm", "user_id"]))
    else:
        db.add(ClubAccount(user_realm=user_realm, user_id=user_id, balance_cache=0))
        db.flush()
    return db.query(ClubAccount).filter_by(user_realm=user_realm, user_id=user_id).one()


def _valid_user_realm(user_realm: str) -> str:
    realm = str(user_realm or "customer").strip().lower()
    if realm not in {"customer", "creator"}:
        raise ValueError("unsupported club points owner realm")
    return realm


def lock_account(db: Session, user_id: int, user_realm: str = "customer") -> ClubAccount:
    user_realm = _valid_user_realm(user_realm)
    ensure_account(db, user_id, user_realm)
    return (db.query(ClubAccount).filter(ClubAccount.user_realm == user_realm, ClubAccount.user_id == int(user_id))
            .with_for_update().populate_existing().one())


def balance(db: Session, user_id: int, now: datetime | None = None, user_realm: str = "customer") -> int:
    user_realm = _valid_user_realm(user_realm)
    now = now or now_utc()
    return int(db.query(func.coalesce(func.sum(ClubBatch.points_left), 0)).filter(
        ClubBatch.user_realm == user_realm, ClubBatch.user_id == int(user_id), ClubBatch.status == "available",
        (ClubBatch.expires_at.is_(None)) | (ClubBatch.expires_at > now),
    ).scalar() or 0)


def fifo_take(db: Session, user_id: int, points: int, *, reference: str,
              user_realm: str = "customer",
              now: datetime | None = None, ledger_kind: str = "spend",
              actor: str = "system", note: str = "مصرف امتیاز به ترتیب انقضا") -> list[tuple[int, int]]:
    """Consume batches in expiry order. Fails before writing if the wallet is insufficient."""
    need, now = int(points), now or now_utc()
    if need <= 0:
        return []
    reference = (reference or "").strip()
    if not reference:
        raise ValueError("a stable spend reference is required")
    ref_type = f"{ledger_kind}:{reference[:36]}"
    user_realm = _valid_user_realm(user_realm)
    account = lock_account(db, user_id, user_realm)
    if db.query(ClubLedger.id).filter(ClubLedger.user_realm == user_realm, ClubLedger.kind == ledger_kind,
                                      ClubLedger.ref_type == ref_type).first():
        return []
    rows = db.query(ClubBatch).filter(ClubBatch.user_realm == user_realm, ClubBatch.user_id == int(user_id), ClubBatch.status == "available",
        ClubBatch.points_left > 0, (ClubBatch.expires_at.is_(None)) | (ClubBatch.expires_at > now))\
        .with_for_update().populate_existing().all()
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
        db.add(ClubLedger(user_realm=user_realm, user_id=int(user_id), kind=ledger_kind, channel=row.channel, points=-amount,
                          batch_id=row.id, ref_type=ref_type, ref_id=row.id,
                          note=note, actor=actor, created_at=now))
    db.flush()
    account.balance_cache = balance(db, user_id, now, user_realm)
    return taken


def credit(db: Session, user_id: int, points: int, kind: str, ref_type: str, ref_id: int,
           channel: str = "retail", expires_days: int | None = None, *,
           batch: ClubBatch | None = None, note: str = "", actor: str = "system",
           now: datetime | None = None, user_realm: str = "customer") -> ClubBatch | None:
    """Atomically create spendable points, their source ledger row, and cached balance."""
    points = int(points)
    if points <= 0:
        return None
    if not ref_type or len(ref_type) > 48:
        raise ValueError("a stable ledger reference type is required")
    now = now or now_utc()
    user_realm = _valid_user_realm(user_realm)
    account = lock_account(db, user_id, user_realm)
    existing = db.query(ClubLedger).filter_by(user_realm=user_realm, kind=kind, ref_type=ref_type,
                                               ref_id=int(ref_id)).first()
    if existing:
        return db.get(ClubBatch, existing.batch_id) if existing.batch_id else batch
    if batch is None:
        batch = ClubBatch(user_realm=user_realm, user_id=int(user_id), points_total=points, points_left=points, status="available",
            channel=channel, source_kind=kind[:24], earned_at=now, finalize_at=now,
            expires_at=expiry_at(now, expires_days))
        db.add(batch)
        db.flush()
    else:
        if int(batch.user_id) != int(user_id) or batch.user_realm != user_realm:
            raise ValueError("credit batch belongs to another account")
        batch.points_total = points
        batch.points_left = points
        batch.status = "available"
        batch.channel = channel
        batch.earned_at = now
        batch.expires_at = expiry_at(now, expires_days)
    ledger = ClubLedger(user_realm=user_realm, user_id=int(user_id), kind=kind, channel=channel, points=points,
        batch_id=batch.id, ref_type=ref_type, ref_id=int(ref_id), note=note, actor=actor, created_at=now)
    db.add(ledger)
    db.flush()
    batch.source_ledger_id = ledger.id
    account.balance_cache = balance(db, user_id, now, user_realm)
    return batch


def reverse_batch(db: Session, user_id: int, batch: ClubBatch, points: int, *, kind: str,
                  ref_type: str, ref_id: int, note: str = "", now: datetime | None = None,
                  user_realm: str = "customer") -> int:
    """Reverse a finalized batch under the account lock; record shortages without negative balance."""
    delta = max(0, int(points))
    if delta == 0:
        return 0
    now = now or now_utc()
    user_realm = _valid_user_realm(user_realm)
    account = lock_account(db, user_id, user_realm)
    row = (db.query(ClubBatch).filter_by(id=batch.id, user_id=int(user_id), user_realm=user_realm)
           .with_for_update().populate_existing().one())
    if db.query(ClubLedger.id).filter_by(user_realm=user_realm, kind=kind, ref_type=ref_type, ref_id=int(ref_id)).first():
        return 0
    pending = row.status == "pending"
    deducted = min(delta, max(0, int(row.points_left or 0))) if row.status == "available" else 0
    row.points_left = max(0, int(row.points_left or 0) - deducted)
    if not pending:
        row.shortfall_points = int(row.shortfall_points or 0) + delta - deducted
    if row.status in ("pending", "available") and row.points_left == 0:
        row.status = "reversed"
    db.add(ClubLedger(user_realm=user_realm, user_id=int(user_id), kind=kind, channel=row.channel, points=-delta,
        batch_id=row.id, ref_type=ref_type, ref_id=int(ref_id), note=note, actor="worker", created_at=now))
    db.flush()
    account.balance_cache = balance(db, user_id, now, user_realm)
    return deducted


def expire_due(db: Session, now: datetime | None = None, limit: int = 500) -> int:
    now = now or now_utc()
    rows = db.query(ClubBatch).filter(ClubBatch.status == "available", ClubBatch.points_left > 0,
                                     ClubBatch.expires_at.is_not(None), ClubBatch.expires_at <= now).order_by(
                                         ClubBatch.expires_at, ClubBatch.id).limit(limit).all()
    expired = 0
    for candidate in rows:
        account = lock_account(db, candidate.user_id, candidate.user_realm)
        batch = (db.query(ClubBatch).filter_by(id=candidate.id)
                 .with_for_update().populate_existing().first())
        if not batch or batch.status != "available" or not batch.expires_at or _aware(batch.expires_at) > now:
            continue
        points = int(batch.points_left)
        if points <= 0:
            batch.status = "expired"
            continue
        batch.points_left = 0
        batch.status = "expired"
        db.add(ClubLedger(user_realm=batch.user_realm, user_id=batch.user_id, kind="expire", channel=batch.channel, points=-points,
                          ref_type="batch", ref_id=batch.id, note="انقضای امتیاز", actor="system", created_at=now))
        db.flush()
        account.balance_cache = balance(db, batch.user_id, now, batch.user_realm)
        expired += 1
    db.flush()
    return expired


def expiry_at(earned_at: datetime, days: int | None) -> datetime | None:
    return earned_at + timedelta(days=int(days)) if days and int(days) > 0 else None
