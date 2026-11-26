from datetime import datetime
from sqlalchemy import String, Integer, BigInteger, Text, DateTime, ForeignKey, Boolean, Float, func, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db import Base

class Cart(Base):
    __tablename__ = "carts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, unique=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    items: Mapped[list["CartItem"]] = relationship(back_populates="cart", cascade="all, delete-orphan")

class CartItem(Base):
    __tablename__ = "cart_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str] = mapped_column(String(64))
    name_fa: Mapped[str] = mapped_column(String(255))
    unit_price_toman: Mapped[int] = mapped_column(BigInteger)
    qty: Mapped[int] = mapped_column(Integer, default=1)
    seen_price_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    notice_json: Mapped[str] = mapped_column(Text, default="")
    unavailable: Mapped[bool] = mapped_column(Boolean, default=False)
    price_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    # Phase 1: the vendor offer this line is bought from (catalog id, no FK). None = platform vendor.
    offer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cart: Mapped[Cart] = relationship(back_populates="items")

class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    label: Mapped[str] = mapped_column(String(64), default="خانه")
    full_name: Mapped[str] = mapped_column(String(128), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    province: Mapped[str] = mapped_column(String(64), default="")
    city: Mapped[str] = mapped_column(String(64), default="")
    line1: Mapped[str] = mapped_column(Text, default="")
    postal_code: Mapped[str] = mapped_column(String(20), default="")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

class WishlistItem(Base):
    __tablename__ = "wishlist_items"
    __table_args__ = (UniqueConstraint("user_id", "product_id", name="uq_wishlist"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    total_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    tracking_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    warranty_note: Mapped[str] = mapped_column(Text, default="")
    shipping_address: Mapped[str] = mapped_column(Text, default="")
    shipping_method: Mapped[str] = mapped_column(String(64), default="standard")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quote_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    consultation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    discount_code_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    discount_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    # #23: shipping fee, VAT and official-invoice buyer (all 0/empty unless enabled in admin)
    subtotal_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    shipping_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    shipping_label_fa: Mapped[str] = mapped_column(String(80), default="", server_default="")
    vat_percent: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    vat_toman: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    buyer_type: Mapped[str] = mapped_column(String(16), default="individual", server_default="individual")
    buyer_json: Mapped[str] = mapped_column(Text, default="", server_default="")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    vendor_orders: Mapped[list["VendorOrder"]] = relationship(back_populates="order", cascade="all, delete-orphan", order_by="VendorOrder.id")

class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str] = mapped_column(String(64))
    name_fa: Mapped[str] = mapped_column(String(255))
    unit_price_toman: Mapped[int] = mapped_column(BigInteger)
    qty: Mapped[int] = mapped_column(Integer)
    # Marketplace (Phase 0). vendor_id/offer_id live in the catalog service (no cross-DB FK).
    vendor_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    offer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vendor_order_id: Mapped[int | None] = mapped_column(ForeignKey("vendor_orders.id", ondelete="SET NULL"), nullable=True, index=True)
    order: Mapped[Order] = relationship(back_populates="items")


class VendorOrder(Base):
    """Per-vendor sub-order of a customer Order (one payment, N sub-orders).

    The customer pays once for the parent Order; each vendor sees and fulfils only its own
    VendorOrder. fulfillment_mode decides where responsibility transfers and how returns go
    (docs/architecture.md, "Fulfillment and returns matrix"). Phase 1 adds the vendor panel and
    per-sub-order lifecycle; Phase 3 adds commission settlement.
    """
    __tablename__ = "vendor_orders"
    __table_args__ = (UniqueConstraint("order_id", "vendor_id", name="uq_vendor_order"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    # platform_shipping | vendor_shipping | in_person_pickup (wholesale is pricing, not delivery)
    fulfillment_mode: Mapped[str] = mapped_column(String(32), default="platform_shipping")
    subtotal_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    shipping_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    commission_toman: Mapped[int] = mapped_column(BigInteger, default=0)  # computed in Phase 3
    tracking_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    responsibility_transferred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    # Phase 1 (vendor ecosystem)
    vendor_name_fa: Mapped[str] = mapped_column(String(255), default="", server_default="")
    status_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    order: Mapped[Order] = relationship(back_populates="vendor_orders")
    items: Mapped[list[OrderItem]] = relationship(foreign_keys=[OrderItem.vendor_order_id], viewonly=True)

    @property
    def status_fa(self) -> str:
        from app.vendor_orders import STATUS_FA
        return STATUS_FA.get(self.status, self.status)


class VendorOrderHistory(Base):
    __tablename__ = "vendor_order_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor_order_id: Mapped[int] = mapped_column(ForeignKey("vendor_orders.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str] = mapped_column(String(32), default="")
    to_status: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EventOutbox(Base):
    """Transactional outbox: events for other services (Phase 1: the vendor ecosystem).

    Written in the same transaction as the change; delivered at least once as a webhook to
    VENDOR_EVENTS_URL (consumers dedupe by event_id)."""
    __tablename__ = "event_outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    aggregate_id: Mapped[int] = mapped_column(Integer, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending | delivered
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(255), default="")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GuestCart(Base):
    __tablename__ = "guest_carts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guest_token: Mapped[str] = mapped_column(String(36), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    items: Mapped[list["GuestCartItem"]] = relationship(back_populates="guest_cart", cascade="all, delete-orphan")


class GuestCartItem(Base):
    __tablename__ = "guest_cart_items"
    __table_args__ = (UniqueConstraint("guest_cart_id", "product_id", name="uq_guest_cart_product"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    guest_cart_id: Mapped[int] = mapped_column(ForeignKey("guest_carts.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    sku: Mapped[str] = mapped_column(String(64))
    name_fa: Mapped[str] = mapped_column(String(255))
    unit_price_toman: Mapped[int] = mapped_column(BigInteger)
    qty: Mapped[int] = mapped_column(Integer, default=1)
    seen_price_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    notice_json: Mapped[str] = mapped_column(Text, default="")
    unavailable: Mapped[bool] = mapped_column(Boolean, default=False)
    price_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    offer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    guest_cart: Mapped[GuestCart] = relationship(back_populates="items")


class SavedPackage(Base):
    __tablename__ = "saved_packages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    share_code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    guest_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    answers_json: Mapped[str] = mapped_column(Text, default="{}")
    packages_json: Mapped[str] = mapped_column(Text, default="[]")
    selected_tier: Mapped[str] = mapped_column(String(16), default="standard")
    editable_items_json: Mapped[str] = mapped_column(Text, default="[]")
    total_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConsultationRequest(Base):
    __tablename__ = "consultation_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    guest_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    contact_name: Mapped[str] = mapped_column(String(128), default="")
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(255), default="")
    note_fa: Mapped[str] = mapped_column(Text, default="")
    package_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    preferred_visit_jalali: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Round 6: project type (smart_home|bms|hotel|building|smart_lock|industrial|solar|general)
    project_type: Mapped[str] = mapped_column(String(32), default="general", index=True)
    section_slug: Mapped[str] = mapped_column(String(128), default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(24), default="new")  # new|in_progress|done|cancelled
    converted_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assigned_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str] = mapped_column(String(32), default="")
    to_status: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default="")
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_name: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_email: Mapped[str] = mapped_column(String(255), default="")
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    before_json: Mapped[str] = mapped_column(Text, default="{}")
    after_json: Mapped[str] = mapped_column(Text, default="{}")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdminNotification(Base):
    __tablename__ = "admin_notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), default="new_order", index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    entity_type: Mapped[str] = mapped_column(String(64), default="order")
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    reads: Mapped[list["AdminNotificationRead"]] = relationship(back_populates="notification", cascade="all, delete-orphan")


class AdminNotificationRead(Base):
    __tablename__ = "admin_notification_reads"
    __table_args__ = (UniqueConstraint("notification_id", "admin_user_id", name="uq_notif_read"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notification_id: Mapped[int] = mapped_column(ForeignKey("admin_notifications.id", ondelete="CASCADE"), index=True)
    admin_user_id: Mapped[int] = mapped_column(Integer, index=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notification: Mapped[AdminNotification] = relationship(back_populates="reads")


class ShopSetting(Base):
    __tablename__ = "shop_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class DiscountCode(Base):
    __tablename__ = "discount_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="percent")  # percent|fixed
    value: Mapped[int] = mapped_column(BigInteger, default=0)
    min_order_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    max_cap_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    usage_limit_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage_limit_per_user: Mapped[int | None] = mapped_column(Integer, nullable=True)
    restrict_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_by_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DiscountRedemption(Base):
    __tablename__ = "discount_redemptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code_id: Mapped[int] = mapped_column(ForeignKey("discount_codes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Quote(Base):
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quote_number: Mapped[str] = mapped_column(String(32), index=True, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    consultation_id: Mapped[int] = mapped_column(ForeignKey("consultation_requests.id", ondelete="RESTRICT"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True)
    built_by_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sent_by_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manual_discount_kind: Mapped[str] = mapped_column(String(16), default="none")
    manual_discount_value: Mapped[int] = mapped_column(BigInteger, default=0)
    manual_discount_reason: Mapped[str] = mapped_column(Text, default="")
    manual_discount_admin_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    discount_code_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    discount_code_str: Mapped[str] = mapped_column(String(32), default="")
    discount_code_amount: Mapped[int] = mapped_column(BigInteger, default=0)
    change_request_note: Mapped[str] = mapped_column(Text, default="")
    renewal_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    converted_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reserve_inventory: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    lines: Mapped[list["QuoteLine"]] = relationship(back_populates="quote", cascade="all, delete-orphan")


class QuoteLine(Base):
    __tablename__ = "quote_lines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="product")  # product|service
    product_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sku: Mapped[str] = mapped_column(String(64), default="")
    name_fa: Mapped[str] = mapped_column(String(255), default="")
    unit_price_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    qty: Mapped[int] = mapped_column(Integer, default=1)
    discount_kind: Mapped[str] = mapped_column(String(16), default="none")
    discount_value: Mapped[int] = mapped_column(BigInteger, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    quote: Mapped[Quote] = relationship(back_populates="lines")


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    subject: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(32), default="other")
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|answered|closed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    messages: Mapped[list["SupportTicketMessage"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="SupportTicketMessage.id"
    )


class SupportTicketMessage(Base):
    __tablename__ = "support_ticket_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True)
    author_user_id: Mapped[int] = mapped_column(Integer)
    author_role: Mapped[str] = mapped_column(String(16), default="customer")  # customer|admin
    body: Mapped[str] = mapped_column(Text, default="")
    attachment_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    attachment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    ticket: Mapped[SupportTicket] = relationship(back_populates="messages")

