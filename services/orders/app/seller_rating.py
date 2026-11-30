"""Score each paid shipment once, independent of price, quantity and sales channel."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, event, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.internal_auth import internal_headers
from app.models import EventOutbox, Order, ReturnRequest, VendorOrder
from app.rating_models import ScoreDirty, SellerReview, VendorScore, VendorScoreDaily

CANCELLED = {"cancelled", "rejected"}
HANDOVERS = {"shipped", "ready_for_pickup", "awaiting_collection"}
RETURN_ACCEPTED = {"approved", "received", "refund_pending", "refunded", "completed"}
TEHRAN = ZoneInfo("Asia/Tehran")


def aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


class ScoreConfig(BaseModel):
    satisfaction: Decimal = Field(Decimal("0.35"), ge=0, le=1)
    handover: Decimal = Field(Decimal("0.30"), ge=0, le=1)
    cancels: Decimal = Field(Decimal("0.20"), ge=0, le=1)
    returns: Decimal = Field(Decimal("0.15"), ge=0, le=1)
    cancel_cap: Decimal = Field(Decimal("0.10"), gt=0, le=1)
    return_cap: Decimal = Field(Decimal("0.10"), gt=0, le=1)
    prior_strength: int = Field(5, ge=1)

    @model_validator(mode="after")
    def weights_total_one(self):
        if self.satisfaction + self.handover + self.cancels + self.returns != 1:
            raise ValueError("Seller score weights must add up to one")
        return self


@dataclass
class Metrics:
    n_due: int = 0
    n_on_time: int = 0
    n_paid: int = 0
    n_cancel_vendor: int = 0
    n_delivered: int = 0
    n_return_vendor: int = 0
    stars_n: int = 0
    stars_sum: int = 0


def ratio(num: int, den: int, fallback: int = 0) -> Decimal:
    return Decimal(num) / Decimal(den) if den else Decimal(fallback)


def percent(num: int, den: int) -> int | None:
    return int((ratio(num, den) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if den else None


def compute_score(metrics: Metrics, prior: Decimal, config: ScoreConfig) -> tuple[Decimal, Decimal]:
    mean = (prior * config.prior_strength + metrics.stars_sum) / (config.prior_strength + metrics.stars_n)
    satisfaction = (mean - 1) / 4
    handover = ratio(metrics.n_on_time, metrics.n_due, fallback=1)
    cancels = max(0, 1 - ratio(metrics.n_cancel_vendor, metrics.n_paid) / config.cancel_cap)
    returns = max(0, 1 - ratio(metrics.n_return_vendor, metrics.n_delivered) / config.return_cap)
    score = 1 + 4 * (config.satisfaction * satisfaction + config.handover * handover
                     + config.cancels * cancels + config.returns * returns)
    return score.quantize(Decimal(".1"), rounding=ROUND_HALF_UP), mean


def record_transition(vo: VendorOrder, target: str, actor_kind: str, cancel_fault: str | None) -> None:
    if target in CANCELLED:
        vo.cancel_fault = "vendor" if actor_kind == "vendor" else (cancel_fault or "platform")
        if vo.handover_due_at is None and vo.sla_kind in ("ship", "handover"):
            vo.handover_due_at = aware(vo.sla_due_at)
    if target in HANDOVERS and vo.handed_over_at is None:
        vo.handed_over_at = datetime.now(timezone.utc)
        due = aware(vo.handover_due_at or vo.sla_due_at)
        vo.handover_due_at = due
        if due is not None:
            vo.on_time = vo.handed_over_at <= due


def enqueue(db: Session, vendor_ids: set[int], now: datetime) -> None:
    if not vendor_ids:
        return
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    db.execute(insert(ScoreDirty).values([{"vendor_id": vendor_id, "since": now} for vendor_id in sorted(vendor_ids)])
               .on_conflict_do_nothing(index_elements=["vendor_id"]))


@event.listens_for(Session, "before_flush")
def mark_dirty(db: Session, _flush, _instances):
    changed = db.new.union(db.dirty)
    ids = {int(row.vendor_id) for row in changed if isinstance(row, (VendorOrder, SellerReview, ReturnRequest))
           and row.vendor_id and (row in db.new or db.is_modified(row, include_collections=False))}
    enqueue(db, ids, datetime.now(timezone.utc))


def metrics_for(rows, return_ids: set[int], reviews, now: datetime, days: int) -> Metrics:
    counts = Metrics()
    start = now - timedelta(days=days)
    for suborder, paid_at in rows:
        paid = aware(paid_at)
        if start <= paid <= now:
            counts.n_paid += 1
            if suborder.status in CANCELLED and suborder.cancel_fault == "vendor":
                counts.n_cancel_vendor += 1
        due = aware(suborder.handover_due_at or suborder.sla_due_at)
        if due and start <= due <= now and (suborder.status not in CANCELLED or suborder.cancel_fault == "vendor"):
            counts.n_due += 1
            if suborder.on_time is True:
                counts.n_on_time += 1
        delivered = aware(suborder.delivered_at)
        if delivered and start <= delivered <= now:
            counts.n_delivered += 1
            if suborder.id in return_ids:
                counts.n_return_vendor += 1
    counts.stars_n = len(reviews)
    counts.stars_sum = sum(review.stars for review in reviews)
    return counts


def view(score: VendorScore, *, public: bool = False) -> dict:
    components = {
        "on_time_pct": percent(score.n_on_time, score.n_due),
        "cancel_pct": percent(score.n_cancel_vendor, score.n_paid),
        "return_pct": percent(score.n_return_vendor, score.n_delivered),
        "stars_bayes": float(score.stars_bayes), "reviews_n": score.stars_n,
    }
    value = None if public and score.is_new else float(score.score) if score.score is not None else None
    data = {"vendor_id": score.vendor_id, "score": value, "is_new": score.is_new, "window_days": score.window_days,
            "active_since": score.active_since, "updated_at": score.computed_at}
    if not public or not score.is_new:
        data.update(components)
    if not public:
        data.update(delivered_lifetime=score.delivered_lifetime, minimum_orders=settings.seller_score_min_orders,
                    by_channel=json.loads(score.by_channel_json))
    return data


def recompute(db: Session, vendor_id: int, now: datetime, config: ScoreConfig, version: str) -> VendorScore:
    rows = db.execute(select(VendorOrder, Order.paid_at).join(Order).where(
        VendorOrder.vendor_id == vendor_id, Order.paid_at.is_not(None), VendorOrder.self_dealing.is_(False),
    )).all()
    cutoff = now - timedelta(days=365)
    return_ids = set(db.scalars(select(ReturnRequest.vendor_order_id).where(
        ReturnRequest.vendor_id == vendor_id, ReturnRequest.at_fault == "vendor",
        ReturnRequest.status.in_(RETURN_ACCEPTED),
    )))
    reviews = list(db.scalars(select(SellerReview).join(VendorOrder).where(
        SellerReview.vendor_id == vendor_id, SellerReview.score_status == "counted",
        SellerReview.created_at >= cutoff, VendorOrder.self_dealing.is_(False),
    )))
    counts90 = sum(aware(paid) >= now - timedelta(days=90) for _, paid in rows)
    days = 365 if counts90 < settings.seller_score_min_window else 90
    count, total = db.execute(select(func.count(SellerReview.id), func.sum(SellerReview.stars)).join(VendorOrder).where(
        SellerReview.created_at >= cutoff, SellerReview.score_status == "counted", VendorOrder.self_dealing.is_(False),
    )).one()
    prior = ratio(total, count) if count >= config.prior_strength else Decimal(4)
    metrics = metrics_for(rows, return_ids, reviews, now, days)
    score, mean = compute_score(metrics, prior, config)
    by_channel = {}
    for channel in ("retail", "wholesale"):
        channel_rows = [(vo, paid_at) for vo, paid_at in rows if vo.channel == channel]
        channel_reviews = [review for review in reviews if review.channel == channel]
        values = metrics_for(channel_rows, return_ids, channel_reviews, now, days)
        by_channel[channel] = {**asdict(values), "on_time_pct": percent(values.n_on_time, values.n_due),
                               "stars_bayes": float(compute_score(values, prior, config)[1]),
                               "cancel_pct": percent(values.n_cancel_vendor, values.n_paid),
                               "return_pct": percent(values.n_return_vendor, values.n_delivered)}
    stored = db.get(VendorScore, vendor_id) or VendorScore(vendor_id=vendor_id)
    was_published = stored.is_new is False
    stored.delivered_lifetime = sum(vo.delivered_at is not None for vo, _ in rows)
    stored.is_new = not was_published and stored.delivered_lifetime < settings.seller_score_min_orders
    recent_signals = any((metrics.n_paid, metrics.stars_n, metrics.n_due, metrics.n_delivered))
    stored.score = stored.score if was_published and not recent_signals else score
    stored.window_days, stored.stars_bayes = days, mean
    stored.active_since = min((aware(paid) for _, paid in rows), default=None)
    stored.by_channel_json, stored.config_version, stored.computed_at = json.dumps(by_channel), version, now
    for name, value in asdict(metrics).items():
        setattr(stored, name, value)
    db.add(stored)
    return stored


def config_version(config: ScoreConfig) -> str:
    thresholds = f"{settings.seller_score_min_orders}:{settings.seller_score_min_window}"
    return sha256((config.model_dump_json() + ":" + thresholds).encode()).hexdigest()


def publish(db: Session, score: VendorScore) -> None:
    public = view(score, public=True)
    public["sales_n_bucket"] = max((value for value in (10, 50, 100, 500, 1000)
                                    if score.delivered_lifetime >= value), default=0)
    payload = json.dumps(public, default=lambda value: value.isoformat())
    response = httpx.put(f"{settings.catalog_service_url.rstrip('/')}/internal/vendors/{score.vendor_id}/rating",
                         content=payload, headers={**internal_headers(), "Content-Type": "application/json"}, timeout=5)
    response.raise_for_status()
    db.add(EventOutbox(event_id=str(uuid4()), event_type="vendor_score.upsert", aggregate_id=score.vendor_id,
                      payload_json=json.dumps(view(score), default=lambda value: value.isoformat())))


def run_batch(db: Session, now: datetime, *, limit: int = 50) -> int:
    prompt_cutoff = now - timedelta(hours=settings.review_prompt_delay_hours)
    review_cutoff = now - timedelta(days=settings.review_window_days)
    from sqlalchemy import update
    db.execute(update(VendorOrder).where(
        VendorOrder.status == "delivered", VendorOrder.review_prompt_at.is_(None),
        VendorOrder.delivered_at.between(review_cutoff, prompt_cutoff), VendorOrder.self_dealing.is_(False),
        ~select(SellerReview.id).where(SellerReview.vendor_order_id == VendorOrder.id).exists(),
    ).values(review_prompt_at=now))
    config = ScoreConfig.model_validate_json(settings.seller_score_config_json or "{}")
    version = config_version(config)
    local = now.astimezone(TEHRAN)
    since = now - timedelta(minutes=5)
    recent_due = set(db.scalars(select(VendorOrder.vendor_id).where(
        or_(VendorOrder.handover_due_at.between(since, now), VendorOrder.sla_due_at.between(since, now)),
        VendorOrder.handed_over_at.is_(None),
    ).distinct()))
    out_of_date = set(db.scalars(select(VendorScore.vendor_id).where(VendorScore.config_version != version)))
    nightly = (local.hour, local.minute) >= (3, 30)
    if nightly:
        completed = select(VendorScoreDaily.vendor_id).where(VendorScoreDaily.day == local.date())
        out_of_date.update(db.scalars(select(VendorOrder.vendor_id).where(
            VendorOrder.vendor_id.not_in(completed),
        ).distinct().limit(limit)))
    enqueue(db, recent_due | out_of_date, now)
    db.commit()
    completed_count = 0
    for vendor_id in db.scalars(select(ScoreDirty.vendor_id).order_by(ScoreDirty.since, ScoreDirty.vendor_id).limit(limit)).all():
        try:
            dirty = db.get(ScoreDirty, vendor_id, with_for_update=True)
            if not dirty:
                continue
            score = recompute(db, vendor_id, now, config, version)
            publish(db, score)
            if nightly:
                daily = db.get(VendorScoreDaily, (vendor_id, local.date())) or VendorScoreDaily(vendor_id=vendor_id, day=local.date())
                daily.score, daily.stars_bayes = score.score, score.stars_bayes
                daily.on_time_pct = percent(score.n_on_time, score.n_due)
                daily.cancel_pct = percent(score.n_cancel_vendor, score.n_paid)
                daily.return_pct = percent(score.n_return_vendor, score.n_delivered)
                db.add(daily)
            db.delete(dirty)
            db.commit()
            completed_count += 1
        except httpx.HTTPError:
            db.rollback()
            db.execute(ScoreDirty.__table__.update().where(ScoreDirty.vendor_id == vendor_id).values(since=now))
            db.commit()
    db.execute(delete(VendorScoreDaily).where(VendorScoreDaily.day < local.date() - timedelta(days=400)))
    db.commit()
    return completed_count
