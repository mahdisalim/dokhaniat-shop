"""Orders is the source of seller reviews and score snapshots."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SellerReview(Base):
    __tablename__ = "seller_reviews"
    __table_args__ = (CheckConstraint("stars BETWEEN 1 AND 5", name="ck_seller_review_stars"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vendor_order_id: Mapped[int] = mapped_column(ForeignKey("vendor_orders.id", ondelete="CASCADE"), unique=True)
    vendor_id: Mapped[int] = mapped_column(index=True)
    customer_id: Mapped[int] = mapped_column(index=True)
    channel: Mapped[str] = mapped_column(String(16))
    source_hash: Mapped[str | None] = mapped_column(String(64))
    young_account: Mapped[bool] = mapped_column(default=False)
    stars: Mapped[int]
    comment: Mapped[str] = mapped_column(String(300))
    comment_status: Mapped[str] = mapped_column(String(16), index=True)
    score_status: Mapped[str] = mapped_column(String(16))
    display_name: Mapped[str] = mapped_column(String(80))
    flag_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReviewAudit(Base):
    __tablename__ = "seller_review_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("seller_reviews.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int]
    action: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(String(500))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VendorScore(Base):
    __tablename__ = "vendor_scores"

    vendor_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    score: Mapped[Decimal | None] = mapped_column(Numeric(2, 1))
    is_new: Mapped[bool]
    window_days: Mapped[int]
    n_due: Mapped[int]
    n_on_time: Mapped[int]
    n_paid: Mapped[int]
    n_cancel_vendor: Mapped[int]
    n_delivered: Mapped[int]
    n_return_vendor: Mapped[int]
    stars_n: Mapped[int]
    stars_sum: Mapped[int]
    stars_bayes: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    delivered_lifetime: Mapped[int]
    active_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    by_channel_json: Mapped[str] = mapped_column(Text)
    config_version: Mapped[str] = mapped_column(String(64))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VendorScoreDaily(Base):
    __tablename__ = "vendor_score_daily"

    vendor_id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    score: Mapped[Decimal | None] = mapped_column(Numeric(2, 1))
    on_time_pct: Mapped[int | None]
    cancel_pct: Mapped[int | None]
    return_pct: Mapped[int | None]
    stars_bayes: Mapped[Decimal] = mapped_column(Numeric(6, 4))


class ScoreDirty(Base):
    __tablename__ = "score_dirty"

    vendor_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
