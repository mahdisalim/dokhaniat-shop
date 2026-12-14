from datetime import datetime
from sqlalchemy import BigInteger, Boolean, DateTime, Float, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class ClubSettings(Base):
    __tablename__ = "club_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    club_title_fa: Mapped[str] = mapped_column(String(120), default="", server_default="")
    terms_text_fa: Mapped[str] = mapped_column(Text, default="", server_default="")
    earn_every_toman: Mapped[int | None] = mapped_column(BigInteger)
    earn_points: Mapped[int | None] = mapped_column(Integer)
    points_cap_per_order: Mapped[int | None] = mapped_column(Integer)
    return_window_days: Mapped[int | None] = mapped_column(Integer)
    earn_on_quote_orders: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    expiry_days: Mapped[int | None] = mapped_column(Integer)
    expiry_notice_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    expiry_notice_days: Mapped[int | None] = mapped_column(Integer)
    code_prefix: Mapped[str] = mapped_column(String(12), default="", server_default="")
    cancel_refund_mode: Mapped[str] = mapped_column(String(16), default="points", server_default="points")
    tiers_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    tier_window_days: Mapped[int | None] = mapped_column(Integer)
    tier_grace_days: Mapped[int | None] = mapped_column(Integer)
    b2b_points_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    b2b_toman_per_point: Mapped[int | None] = mapped_column(BigInteger)
    b2b_points_cap_per_order: Mapped[int | None] = mapped_column(Integer)
    b2b_quote_earn: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    vendor_program_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    wholesale_tiers_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    wholesale_window_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    affiliate_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    affiliate_attribution_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    affiliate_points_per_toman: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    affiliate_direct_bonus_bp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tier_recalc_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker_last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_grace_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by_admin_id: Mapped[int | None] = mapped_column(Integer)


class ClubAccount(Base):
    __tablename__ = "club_accounts"
    user_realm: Mapped[str] = mapped_column(String(16), primary_key=True, default="customer", server_default="customer")
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    balance_cache: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    tier_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClubLedger(Base):
    __tablename__ = "club_ledger"
    __table_args__ = (UniqueConstraint("user_realm", "kind", "ref_type", "ref_id", name="uq_club_ledger_ref"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(24))
    channel: Mapped[str] = mapped_column(String(16), default="retail", server_default="retail")
    points: Mapped[int] = mapped_column(Integer)
    batch_id: Mapped[int | None] = mapped_column(Integer, index=True)
    ref_type: Mapped[str] = mapped_column(String(48), default="", server_default="")
    ref_id: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    actor: Mapped[str] = mapped_column(String(64), default="system", server_default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class ClubBatch(Base):
    __tablename__ = "club_batches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    points_total: Mapped[int] = mapped_column(Integer)
    points_left: Mapped[int] = mapped_column(Integer)
    shortfall_points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", index=True)
    channel: Mapped[str] = mapped_column(String(16), default="retail", server_default="retail")
    source_kind: Mapped[str] = mapped_column(String(24), default="order", server_default="order")
    source_ledger_id: Mapped[int | None] = mapped_column(Integer)
    vendor_order_id: Mapped[int | None] = mapped_column(Integer, unique=True, index=True)
    earned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finalize_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class ClubOrderSync(Base):
    __tablename__ = "club_order_sync"
    vendor_order_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_id: Mapped[int | None] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    channel: Mapped[str] = mapped_column(String(16), default="retail", server_default="retail", index=True)
    touched_at: Mapped[str] = mapped_column(String(64), default="", server_default="")
    eligible_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    eligible_base_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    commission_base_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    commission_period: Mapped[str] = mapped_column(String(12), default="", server_default="", index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    points_planned: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cashback_points_planned: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cashback_period: Mapped[str] = mapped_column(String(12), default="", server_default="")
    reversed_points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    skipped_reason: Mapped[str] = mapped_column(String(48), default="", server_default="")
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClubCursor(Base):
    __tablename__ = "club_cursor"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ClubTier(Base):
    __tablename__ = "club_tiers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_fa: Mapped[str] = mapped_column(String(80))
    min_spend_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    earn_multiplier_percent: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    reward_discount_percent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    benefits_text_fa: Mapped[str] = mapped_column(Text, default="", server_default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WholesaleTier(Base):
    __tablename__ = "club_wholesale_tiers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_fa: Mapped[str] = mapped_column(String(80))
    min_spend_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    discount_percent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    discount_cap_toman: Mapped[int | None] = mapped_column(BigInteger)
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VendorPlanLevel(Base):
    __tablename__ = "vendor_plan_levels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    title_fa: Mapped[str] = mapped_column(String(120))
    description_fa: Mapped[str] = mapped_column(Text, default="", server_default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class VendorPlanPrice(Base):
    __tablename__ = "vendor_plan_prices"
    __table_args__ = (UniqueConstraint("level_id", "duration_months", name="uq_vendor_plan_price_duration"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level_id: Mapped[int] = mapped_column(Integer, index=True)
    duration_months: Mapped[int] = mapped_column(Integer)
    price_toman: Mapped[int] = mapped_column(BigInteger)
    discount_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    discount_value: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    discount_starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discount_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class VendorPlanPerk(Base):
    __tablename__ = "vendor_plan_level_perks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level_id: Mapped[int] = mapped_column(Integer, index=True)
    type: Mapped[str] = mapped_column(String(32))
    params_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class VendorPlanSubscription(Base):
    __tablename__ = "vendor_plan_subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    level_id: Mapped[int] = mapped_column(Integer, index=True)
    duration_months: Mapped[int] = mapped_column(Integer)
    anchor_day: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active", index=True)
    source: Mapped[str] = mapped_column(String(16), default="purchase", server_default="purchase")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VendorPlanPurchase(Base):
    __tablename__ = "vendor_plan_purchases"
    __table_args__ = (UniqueConstraint("vendor_id", "idempotency_key", name="uq_vendor_plan_purchase_idempotency"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    payer_user_id: Mapped[int] = mapped_column(Integer)
    level_id: Mapped[int] = mapped_column(Integer)
    vendor_plan_price_id: Mapped[int] = mapped_column(Integer)
    duration_months: Mapped[int] = mapped_column(Integer)
    base_price_toman: Mapped[int] = mapped_column(BigInteger)
    discount_type: Mapped[str] = mapped_column(String(16))
    discount_value: Mapped[int] = mapped_column(BigInteger)
    final_price_toman: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="created", server_default="created", index=True)
    payment_id: Mapped[int | None] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subscription_id: Mapped[int | None] = mapped_column(Integer)
    starts_at_snapshot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at_snapshot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    anchor_day_snapshot: Mapped[int | None] = mapped_column(Integer)
    snapshot_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VendorMemberProgram(Base):
    __tablename__ = "vendor_member_programs"
    vendor_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    member_prices_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    member_free_shipping: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    wholesale_extra_pct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    terms_version: Mapped[str] = mapped_column(String(32), default="", server_default="")
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VendorTier(Base):
    __tablename__ = "vendor_tiers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name_fa: Mapped[str] = mapped_column(String(80))
    min_delivered: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    min_sales_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    min_score: Mapped[float | None] = mapped_column(Float)
    max_cancel_rate_bp: Mapped[int | None] = mapped_column(Integer)
    max_late_rate_bp: Mapped[int | None] = mapped_column(Integer)
    max_return_rate_bp: Mapped[int | None] = mapped_column(Integer)
    min_age_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    commission_rebate_pct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    featured_slots: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    badge_fa: Mapped[str] = mapped_column(String(80), default="", server_default="")
    support_priority: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class VendorStatus(Base):
    __tablename__ = "vendor_status"
    vendor_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    tier_id: Mapped[int | None] = mapped_column(Integer, index=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metrics_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    next_eval_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manual_override_tier_id: Mapped[int | None] = mapped_column(Integer, index=True)
    override_reason: Mapped[str] = mapped_column(Text, default="", server_default="")


class VendorRebate(Base):
    __tablename__ = "vendor_rebates"
    __table_args__ = (UniqueConstraint("ledger_ref_key", name="uq_vendor_rebate_ledger_ref"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    period_key: Mapped[str] = mapped_column(String(24), index=True)
    source: Mapped[str] = mapped_column(String(16))
    commission_base_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    pct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    amount_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    ledger_ref_key: Mapped[str] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(16), default="computed", server_default="computed", index=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VendorCampaign(Base):
    __tablename__ = "vendor_campaigns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))
    params_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class VendorCampaignEnrollment(Base):
    __tablename__ = "vendor_campaign_enrollments"
    __table_args__ = (UniqueConstraint("campaign_id", "vendor_id", name="uq_vendor_campaign_enrollment"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VendorB2BTierDiscount(Base):
    __tablename__ = "vendor_b2b_tier_discounts"
    __table_args__ = (UniqueConstraint("vendor_id", "b2b_tier_id", name="uq_vendor_b2b_tier_discount"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    b2b_tier_id: Mapped[int] = mapped_column(Integer, index=True)
    extra_pct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class FeaturedSlot(Base):
    __tablename__ = "featured_slots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    product_id: Mapped[int | None] = mapped_column(Integer, index=True)
    offer_id: Mapped[int | None] = mapped_column(Integer, index=True)
    placement: Mapped[str] = mapped_column(String(16))
    category_id: Mapped[int | None] = mapped_column(Integer, index=True)
    source: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="inactive", server_default="inactive", index=True)


class VendorAffiliateBonus(Base):
    __tablename__ = "vendor_affiliate_bonus"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    scope: Mapped[str] = mapped_column(String(16))
    scope_id: Mapped[int | None] = mapped_column(Integer)
    extra_bp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ClubReward(Base):
    __tablename__ = "club_rewards"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title_fa: Mapped[str] = mapped_column(String(160))
    points_cost: Mapped[int] = mapped_column(Integer)
    discount_kind: Mapped[str] = mapped_column(String(16))
    discount_value: Mapped[int] = mapped_column(BigInteger)
    max_cap_toman: Mapped[int | None] = mapped_column(BigInteger)
    min_order_toman: Mapped[int | None] = mapped_column(BigInteger)
    code_valid_days: Mapped[int] = mapped_column(Integer)
    min_tier_id: Mapped[int | None] = mapped_column(Integer)
    stock_total: Mapped[int | None] = mapped_column(Integer)
    per_user_limit: Mapped[int | None] = mapped_column(Integer)
    channel_scope: Mapped[str] = mapped_column(String(16), default="all", server_default="all")
    members_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClubRewardPurchase(Base):
    __tablename__ = "club_reward_purchases"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_club_reward_purchase_idem"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    reward_id: Mapped[int | None] = mapped_column(Integer)
    points_spent: Mapped[int] = mapped_column(Integer)
    discount_code_id: Mapped[int | None] = mapped_column(Integer, index=True)
    snapshot_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    idempotency_key: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default="issued", server_default="issued")
    refunded_order_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClubReferralCampaign(Base):
    __tablename__ = "club_referral_campaigns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_fa: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    inviter_kind: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    inviter_points: Mapped[int | None] = mapped_column(Integer)
    inviter_discount_kind: Mapped[str | None] = mapped_column(String(16))
    inviter_discount_value: Mapped[int | None] = mapped_column(BigInteger)
    inviter_max_cap_toman: Mapped[int | None] = mapped_column(BigInteger)
    inviter_min_order_toman: Mapped[int | None] = mapped_column(BigInteger)
    inviter_code_valid_days: Mapped[int | None] = mapped_column(Integer)
    invitee_kind: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    invitee_points: Mapped[int | None] = mapped_column(Integer)
    invitee_discount_kind: Mapped[str | None] = mapped_column(String(16))
    invitee_discount_value: Mapped[int | None] = mapped_column(BigInteger)
    invitee_max_cap_toman: Mapped[int | None] = mapped_column(BigInteger)
    invitee_min_order_toman: Mapped[int | None] = mapped_column(BigInteger)
    invitee_code_valid_days: Mapped[int | None] = mapped_column(Integer)
    max_rewards_per_inviter: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClubReferralCode(Base):
    __tablename__ = "club_referral_codes"
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClubReferral(Base):
    __tablename__ = "club_referrals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(Integer, index=True)
    inviter_user_id: Mapped[int] = mapped_column(Integer, index=True)
    invitee_user_id: Mapped[int] = mapped_column(Integer, unique=True)
    status: Mapped[str] = mapped_column(String(16), default="registered", server_default="registered")
    reject_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    invitee_first_order_id: Mapped[int | None] = mapped_column(Integer)
    reward_eligible_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    inviter_reward_note: Mapped[str] = mapped_column(String(160), default="", server_default="")
    inviter_code_id: Mapped[int | None] = mapped_column(Integer)
    invitee_code_id: Mapped[int | None] = mapped_column(Integer)
    inviter_reward_code: Mapped[str | None] = mapped_column(String(32))
    invitee_reward_code: Mapped[str | None] = mapped_column(String(32))
    inviter_rewarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invitee_rewarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlanLevel(Base):
    __tablename__ = "plan_levels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    title_fa: Mapped[str] = mapped_column(String(120))
    description_fa: Mapped[str] = mapped_column(Text, default="", server_default="")
    trial_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    featured: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PlanPerk(Base):
    __tablename__ = "sub_plan_perks"
    __table_args__ = (UniqueConstraint("level_id", "type", name="uq_sub_plan_perk_type"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level_id: Mapped[int] = mapped_column(Integer, index=True)
    type: Mapped[str] = mapped_column(String(32))
    params_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class PlanPrice(Base):
    __tablename__ = "plan_prices"
    __table_args__ = (
        UniqueConstraint("level_id", "duration_months", name="uq_plan_price_level_duration"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    level_id: Mapped[int] = mapped_column(Integer, index=True)
    duration_months: Mapped[int] = mapped_column(Integer)
    price_toman: Mapped[int] = mapped_column(BigInteger)
    discount_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    discount_value: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    discount_starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discount_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    level_id: Mapped[int] = mapped_column(Integer, index=True)
    anchor_day: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active", index=True)
    source: Mapped[str] = mapped_column(String(16), default="purchase", server_default="purchase")
    duration_months: Mapped[int] = mapped_column(Integer)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SubscriptionPurchase(Base):
    __tablename__ = "sub_purchases"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_sub_purchase_idempotency"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    level_id: Mapped[int] = mapped_column(Integer)
    plan_price_id: Mapped[int] = mapped_column(Integer)
    duration_months: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16), default="new", server_default="new")
    base_price_toman: Mapped[int] = mapped_column(BigInteger)
    discount_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    discount_value: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    final_price_toman: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="created", server_default="created", index=True)
    payment_id: Mapped[int | None] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subscription_id: Mapped[int | None] = mapped_column(Integer)
    age_confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    starts_at_snapshot: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at_snapshot: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    anchor_day_snapshot: Mapped[int] = mapped_column(Integer)
    snapshot_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SubscriptionMonthlyClaim(Base):
    __tablename__ = "sub_monthly_claims"
    subscription_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    period_key: Mapped[str] = mapped_column(String(12), primary_key=True)
    points: Mapped[int] = mapped_column(Integer)
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SubscriptionPerkUsage(Base):
    __tablename__ = "sub_perk_usage"
    __table_args__ = (UniqueConstraint("perk_type", "vendor_order_id", name="uq_sub_perk_vendor_order"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subscription_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    perk_type: Mapped[str] = mapped_column(String(32))
    period_key: Mapped[str] = mapped_column(String(12))
    order_id: Mapped[int | None] = mapped_column(Integer)
    vendor_id: Mapped[int | None] = mapped_column(Integer)
    vendor_order_id: Mapped[int | None] = mapped_column(Integer)
    checkout_token: Mapped[str] = mapped_column(String(80), index=True)
    amount_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    funded_by: Mapped[str] = mapped_column(String(16), default="platform", server_default="platform")
    status: Mapped[str] = mapped_column(String(16), default="reserved", server_default="reserved", index=True)
    reserved_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EarlyAccessItem(Base):
    __tablename__ = "early_access_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    offer_id: Mapped[int | None] = mapped_column(Integer)
    public_starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_by: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(255), default="", server_default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class Mission(Base):
    __tablename__ = "missions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type: Mapped[str] = mapped_column(String(32))
    params_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claim_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    yearly_cap: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class MissionProgress(Base):
    __tablename__ = "mission_progress"
    __table_args__ = (UniqueConstraint("mission_id", "user_id", "period_key", name="uq_mission_progress_period"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mission_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    period_key: Mapped[str] = mapped_column(String(16), default="", server_default="", index=True)
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimable_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MissionEvent(Base):
    __tablename__ = "mission_events"
    __table_args__ = (UniqueConstraint("mission_id", "ref_type", "ref_id", name="uq_mission_event_ref"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mission_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    period_key: Mapped[str] = mapped_column(String(16), default="", server_default="", index=True)
    ref_type: Mapped[str] = mapped_column(String(24))
    ref_id: Mapped[str] = mapped_column(String(80))
    product_id: Mapped[int | None] = mapped_column(Integer)
    event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finalize_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", index=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AffiliatePartner(Base):
    __tablename__ = "aff_partners"
    __table_args__ = (UniqueConstraint("user_realm", "user_id", name="uq_aff_partners_realm_user"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer")
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", index=True)
    age_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payout_mode: Mapped[str] = mapped_column(String(16), default="points", server_default="points")
    bank_details_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    suspended_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    level_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    level_period_key: Mapped[str] = mapped_column(String(16), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AffiliateLevel(Base):
    __tablename__ = "aff_levels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name_fa: Mapped[str] = mapped_column(String(80))
    min_orders: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bonus_percent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bonus_bp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class AffiliateCategoryRate(Base):
    __tablename__ = "aff_category_rates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    rate_percent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rate_bp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class AffiliateLink(Base):
    __tablename__ = "aff_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    partner_id: Mapped[int] = mapped_column(Integer, index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    target_path: Mapped[str] = mapped_column(String(500), default="/", server_default="/")
    product_id: Mapped[int | None] = mapped_column(Integer)
    vendor_id: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AffiliateClick(Base):
    __tablename__ = "aff_clicks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    link_id: Mapped[int] = mapped_column(Integer, index=True)
    ip_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")
    ua_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class AffiliateAttribution(Base):
    __tablename__ = "aff_attributions"
    __table_args__ = (UniqueConstraint("visitor_key", name="uq_aff_attribution_visitor"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    link_id: Mapped[int] = mapped_column(Integer, index=True)
    partner_id: Mapped[int] = mapped_column(Integer, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    visitor_key: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    order_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AffiliateCommission(Base):
    __tablename__ = "aff_commissions"
    __table_args__ = (UniqueConstraint("vendor_order_id", name="uq_aff_commission_vendor_order"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    partner_id: Mapped[int] = mapped_column(Integer, index=True)
    order_id: Mapped[int] = mapped_column(Integer, index=True)
    vendor_order_id: Mapped[int] = mapped_column(Integer)
    base_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    rate_percent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rate_bp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    amount_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    platform_amount_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    vendor_amount_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    vendor_fee_target_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    vendor_fee_posted_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    vendor_fee_reversed_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    vendor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(16), default="retail", server_default="retail")
    breakdown_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    vendor_fee_status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", index=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    payout_mode: Mapped[str] = mapped_column(String(16), default="points", server_default="points")
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", index=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AffiliateCommissionAdjustment(Base):
    __tablename__ = "aff_commission_adjustments"
    __table_args__ = (UniqueConstraint("commission_id", name="uq_aff_commission_adjustment_commission"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    commission_id: Mapped[int] = mapped_column(Integer, index=True)
    amount_toman: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(24), default="needs_review", server_default="needs_review", index=True)
    reason: Mapped[str] = mapped_column(String(48), default="return_after_payout", server_default="return_after_payout")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AffiliatePayout(Base):
    __tablename__ = "aff_payouts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    partner_id: Mapped[int] = mapped_column(Integer, index=True)
    mode: Mapped[str] = mapped_column(String(16))
    amount_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(16), default="requested", server_default="requested", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AffiliateTargetedInvite(Base):
    __tablename__ = "aff_targeted_invites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    partner_id: Mapped[int] = mapped_column(Integer, index=True)
    scope: Mapped[str] = mapped_column(String(16), default="all", server_default="all")
    scope_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rate_bp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    terms_text_fa: Mapped[str] = mapped_column(Text, default="", server_default="")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="invited", server_default="invited", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AffiliateCashBatch(Base):
    __tablename__ = "aff_cash_batches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_by_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AffiliateCashBatchItem(Base):
    __tablename__ = "aff_cash_batch_items"
    __table_args__ = (UniqueConstraint("payout_id", name="uq_aff_cash_batch_item_payout"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(Integer, index=True)
    payout_id: Mapped[int] = mapped_column(Integer, index=True)


class AffiliatePayoutItem(Base):
    __tablename__ = "aff_payout_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payout_id: Mapped[int] = mapped_column(Integer, index=True)
    commission_id: Mapped[int] = mapped_column(Integer, unique=True)
