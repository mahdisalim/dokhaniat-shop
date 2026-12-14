from datetime import date, datetime
from sqlalchemy import false as sa_false, String, Boolean, Integer, BigInteger, CheckConstraint, Text, DateTime, Date, ForeignKey, Float, func, UniqueConstraint, SmallInteger, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db import Base

class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(255))
    description_fa: Mapped[str] = mapped_column(Text, default="")
    image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # Section page content (round 6)
    tagline_fa: Mapped[str] = mapped_column(String(255), default="")
    icon: Mapped[str] = mapped_column(String(32), default="")
    applications_json: Mapped[str] = mapped_column(Text, default="[]")
    benefits_json: Mapped[str] = mapped_column(Text, default="[]")
    consult_type: Mapped[str] = mapped_column(String(32), default="general")
    # Phase 3a: restricted-sale rules (per-order quantity cap for this category; ⚖ values are admin config)
    restricted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    max_qty_per_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_qty_per_order_wholesale: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subcategories: Mapped[list["Subcategory"]] = relationship(back_populates="category", cascade="all, delete-orphan", order_by="(Subcategory.sort_order, Subcategory.id)")
    spec_attrs: Mapped[list["CategorySpecAttr"]] = relationship(back_populates="category", cascade="all, delete-orphan")

class Subcategory(Base):
    __tablename__ = "subcategories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    slug: Mapped[str] = mapped_column(String(64))
    name_fa: Mapped[str] = mapped_column(String(255))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # Section page content (round 6)
    tagline_fa: Mapped[str] = mapped_column(String(255), default="")
    description_fa: Mapped[str] = mapped_column(Text, default="")
    image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    icon: Mapped[str] = mapped_column(String(32), default="")
    applications_json: Mapped[str] = mapped_column(Text, default="[]")
    benefits_json: Mapped[str] = mapped_column(Text, default="[]")
    consult_type: Mapped[str] = mapped_column(String(32), default="")  # "" = inherit from category
    page_kind: Mapped[str] = mapped_column(String(16), default="products")  # products|projects
    show_builder: Mapped[bool] = mapped_column(Boolean, default=False)
    # Hidden container for sections without visible subsections (e.g. smart-lock)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[Category] = relationship(back_populates="subcategories")
    products: Mapped[list["Product"]] = relationship(back_populates="subcategory")

class CategorySpecAttr(Base):
    """Dynamic spec field definitions per category (no code change for new fields)."""
    __tablename__ = "category_spec_attrs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(64))
    label_fa: Mapped[str] = mapped_column(String(128))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    category: Mapped[Category] = relationship(back_populates="spec_attrs")

class Product(Base):
    __tablename__ = "products"
    has_retail_offer: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), index=True)
    has_wholesale_offer: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), index=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subcategory_id: Mapped[int | None] = mapped_column(ForeignKey("subcategories.id", ondelete="SET NULL"), nullable=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(255))
    description_fa: Mapped[str] = mapped_column(Text, default="")
    guide_fa: Mapped[str] = mapped_column(Text, default="")
    specs_json: Mapped[str] = mapped_column(Text, default="{}")
    price_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    price_on_request: Mapped[bool] = mapped_column(Boolean, default=False)
    stock: Mapped[int] = mapped_column(Integer, default=0)  # on-hand quantity
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    gallery_json: Mapped[str] = mapped_column(Text, default="[]")
    avg_rating: Mapped[float] = mapped_column(Float, default=0.0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    slug: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    meta_title_fa: Mapped[str] = mapped_column(String(255), default="")
    meta_description_fa: Mapped[str] = mapped_column(String(512), default="")
    builder_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    builder_needs_json: Mapped[str] = mapped_column(Text, default="[]")
    builder_rooms_json: Mapped[str] = mapped_column(Text, default="[]")
    builder_qty_rule: Mapped[str] = mapped_column(String(64), default="per_room")
    builder_prereq_skus_json: Mapped[str] = mapped_column(Text, default="[]")
    builder_supports_wired: Mapped[bool] = mapped_column(Boolean, default=True)
    builder_supports_wireless: Mapped[bool] = mapped_column(Boolean, default=True)
    builder_tier: Mapped[str] = mapped_column(String(16), default="standard")
    builder_alt_skus_json: Mapped[str] = mapped_column(Text, default="[]")
    builder_why_template_fa: Mapped[str] = mapped_column(String(255), default="")
    builder_priority_tags_json: Mapped[str] = mapped_column(Text, default="[]")
    product_type: Mapped[str] = mapped_column(String(32), default="")
    content_json: Mapped[str] = mapped_column(Text, default="{}")
    needs_model_code: Mapped[bool] = mapped_column(Boolean, default=False)
    # Builder eligibility: auto = matched by type/spec rules; include = always a candidate for its
    # functions; exclude = never offered by the builder.
    builder_mode: Mapped[str] = mapped_column(String(16), default="auto")
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    low_stock_threshold: Mapped[int] = mapped_column(Integer, default=5)
    # Phase 2b.1: packed shipping weight (grams), optional; weight-band shipping methods need it
    weight_grams: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    subcategory: Mapped[Subcategory | None] = relationship(back_populates="products")
    reviews: Mapped[list["Review"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    images: Mapped[list["ProductImage"]] = relationship(cascade="all, delete-orphan")
    offers: Mapped[list["Offer"]] = relationship(back_populates="product", cascade="all, delete-orphan")

class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer", index=True)
    user_name: Mapped[str] = mapped_column(String(128), default="")
    rating: Mapped[int] = mapped_column(Integer, default=5)
    body_fa: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|approved|rejected
    verified_buyer: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    product: Mapped[Product] = relationship(back_populates="reviews")


class MissionEventOutbox(Base):
    __tablename__ = "mission_event_outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

class StockNotify(Base):
    __tablename__ = "stock_notify"
    __table_args__ = (UniqueConstraint("product_id", "email", name="uq_stock_notify"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class SiteContent(Base):
    __tablename__ = "site_content"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class BuilderRoom(Base):
    __tablename__ = "builder_rooms"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    label_fa: Mapped[str] = mapped_column(String(128))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    needs: Mapped[list["BuilderNeed"]] = relationship(
        secondary="builder_room_needs", back_populates="rooms"
    )


class BuilderNeed(Base):
    __tablename__ = "builder_needs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    label_fa: Mapped[str] = mapped_column(String(128))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Matching rule (admin-editable): {"types": [...], "qty": "per_room"|"once", "prefer": {"gangs": "2"},
    # "why_fa": "...", "consult_fa": "..."}. Products also match via their «کاربرد» (functions) field.
    match_json: Mapped[str] = mapped_column(Text, default="{}")
    rooms: Mapped[list["BuilderRoom"]] = relationship(
        secondary="builder_room_needs", back_populates="needs"
    )


class BuilderRoomNeed(Base):
    __tablename__ = "builder_room_needs"
    room_id: Mapped[int] = mapped_column(ForeignKey("builder_rooms.id", ondelete="CASCADE"), primary_key=True)
    need_id: Mapped[int] = mapped_column(ForeignKey("builder_needs.id", ondelete="CASCADE"), primary_key=True)


class BuilderConfig(Base):
    __tablename__ = "builder_config"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ProductImage(Base):
    __tablename__ = "product_images"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(String(512))
    original_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    alt_fa: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProductViewEvent(Base):
    __tablename__ = "product_view_events"
    __table_args__ = (UniqueConstraint("product_id", "day", name="uq_product_view_day"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    views: Mapped[int] = mapped_column(Integer, default=0)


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


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True)
    title_fa: Mapped[str] = mapped_column(String(255))
    summary_fa: Mapped[str] = mapped_column(Text, default="")
    body_fa: Mapped[str] = mapped_column(Text, default="")
    city_fa: Mapped[str] = mapped_column(String(128), default="")
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    cover_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    images: Mapped[list["ProjectImage"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ProjectImage(Base):
    __tablename__ = "project_images"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    before_path: Mapped[str] = mapped_column(String(512))
    after_path: Mapped[str] = mapped_column(String(512))
    caption_fa: Mapped[str] = mapped_column(String(255), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    project: Mapped[Project] = relationship(back_populates="images")


class ProductSubcategoryLink(Base):
    """Extra (secondary) subsections a product is listed in; primary stays products.subcategory_id."""
    __tablename__ = "product_subcategory_links"
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    subcategory_id: Mapped[int] = mapped_column(ForeignKey("subcategories.id", ondelete="CASCADE"), primary_key=True, index=True)


class ProjectCategoryLink(Base):
    __tablename__ = "project_category_links"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True, index=True)


class ProjectSubcategoryLink(Base):
    __tablename__ = "project_subcategory_links"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    subcategory_id: Mapped[int] = mapped_column(ForeignKey("subcategories.id", ondelete="CASCADE"), primary_key=True, index=True)


class InventoryLedger(Base):
    """Append-only stock movements. Product.stock is on-hand; available = on_hand - reserved."""
    __tablename__ = "inventory_ledger"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True, nullable=False)
    delta_on_hand: Mapped[int] = mapped_column(Integer, default=0)
    delta_reserved: Mapped[int] = mapped_column(Integer, default=0)
    reason: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    quote_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class InventoryOrderState(Base):
    """Idempotency for reserve/commit/release/restock per order."""
    __tablename__ = "inventory_order_state"
    order_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class InventoryQuoteState(Base):
    """Idempotency for quote inventory holds (separate from order reservations)."""
    __tablename__ = "inventory_quote_state"
    quote_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CategoryStockAlert(Base):
    __tablename__ = "category_stock_alerts"
    __table_args__ = (UniqueConstraint("category_id", "contact", name="uq_category_stock_contact"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    contact: Mapped[str] = mapped_column(String(254), index=True)
    channel: Mapped[str] = mapped_column(String(16))


class StockAlert(Base):
    """Back-in-stock request (خبرم کن). notified_at is set once the alert was sent."""
    __tablename__ = "stock_alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="customer", server_default="customer")
    channel: Mapped[str] = mapped_column(String(16), default="email")
    contact: Mapped[str] = mapped_column(String(254), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductType(Base):
    """Product family (key family for switches, panel, module...). Drives spec schema + filters."""
    __tablename__ = "product_types"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(32), unique=True)
    label_fa: Mapped[str] = mapped_column(String(128))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    is_key_family: Mapped[bool] = mapped_column(Boolean, default=False)
    description_fa: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ProductTypeField(Base):
    """One typed spec field of a product type. type_key "_common" applies to every product.
    kind: text | number | enum | multi | bool. Storefront hides empty values."""
    __tablename__ = "product_type_fields"
    __table_args__ = (UniqueConstraint("type_key", "key", name="uq_type_field"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type_key: Mapped[str] = mapped_column(String(32), index=True)
    key: Mapped[str] = mapped_column(String(64))
    label_fa: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16), default="text")
    unit: Mapped[str] = mapped_column(String(32), default="")
    options_json: Mapped[str] = mapped_column(Text, default="[]")  # [{"value","label"}]
    group_fa: Mapped[str] = mapped_column(String(64), default="")
    help_fa: Mapped[str] = mapped_column(String(255), default="")
    filterable: Mapped[bool] = mapped_column(Boolean, default=False)
    comparable: Mapped[bool] = mapped_column(Boolean, default=True)
    aliases_json: Mapped[str] = mapped_column(Text, default="[]")  # free-form keys mapped onto this key
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class ProductRequirement(Base):
    """«برای کار این محصول نیاز است»: product -> required product (e.g. command key -> relay module)."""
    __tablename__ = "product_requires"
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    required_product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True)
    note_fa: Mapped[str] = mapped_column(String(255), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Kit(Base):
    """Example kit / room view shown on a solution (subsection) page. Admin-editable."""
    __tablename__ = "kits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True)
    context: Mapped[str] = mapped_column(String(64), index=True)  # subsection slug, e.g. smart-home
    kind: Mapped[str] = mapped_column(String(16), default="kit")  # kit|room
    title_fa: Mapped[str] = mapped_column(String(255))
    summary_fa: Mapped[str] = mapped_column(Text, default="")
    items_json: Mapped[str] = mapped_column(Text, default="[]")  # [{"product_id", "qty"?, "note_fa"?}]
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Author(Base):
    """Content author profile (blog / guides). Minimal now: name + avatar (preset key or uploaded image).
    Designed for the Phase 4 content_creator role: ``user_id`` links an auth user (other service, no FK),
    ``kind`` distinguishes a team byline from a person, ``slug``/``bio_fa`` back future author pages."""
    __tablename__ = "authors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    display_name_fa: Mapped[str] = mapped_column(String(128))
    bio_fa: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(16), default="person")  # team | person
    avatar_preset: Mapped[str] = mapped_column(String(32), default="default")
    avatar_path: Mapped[str | None] = mapped_column(String(512), nullable=True)  # uploaded /media/... wins over preset
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_realm: Mapped[str | None] = mapped_column(String(16), nullable=True, default="creator", server_default="creator")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Article(Base):
    """Blog / guide article (/guides)."""
    __tablename__ = "articles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    creator_ref: Mapped[int | None] = mapped_column(Integer, unique=True)
    source: Mapped[str] = mapped_column(String(16), default="team", server_default="team")
    slug: Mapped[str] = mapped_column(String(128), unique=True)
    title_fa: Mapped[str] = mapped_column(String(255))
    excerpt_fa: Mapped[str] = mapped_column(Text, default="")
    body_fa: Mapped[str] = mapped_column(Text, default="")  # legacy plain text; blocks_json is the source
    blocks_json: Mapped[str] = mapped_column(Text, default="[]")  # sanitized structured blocks (blog editor)
    cover_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cover_srcset: Mapped[str] = mapped_column(String(1024), default="")
    category_fa: Mapped[str] = mapped_column(String(64), default="", index=True)
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    author_fa: Mapped[str] = mapped_column(String(128), default="")  # display-name snapshot / free-text fallback
    author_id: Mapped[int | None] = mapped_column(ForeignKey("authors.id", ondelete="SET NULL"), nullable=True, index=True)
    reading_minutes: Mapped[int] = mapped_column(Integer, default=0)
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|scheduled|published
    meta_title_fa: Mapped[str] = mapped_column(String(255), default="")
    meta_description_fa: Mapped[str] = mapped_column(String(512), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ArticleProduct(Base):
    __tablename__ = "article_products"
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True)


# ---------------------------------------------------------------------------
# Marketplace core (Phase 0) - vertical-agnostic: no brand / product-domain words here.
# Model B: a Product is the shared *reference* product (one page, one spec sheet);
# each Vendor sells it through its own Offer (price, stock, sale and fulfillment modes).
# ---------------------------------------------------------------------------

class Vendor(Base):
    """A seller. Vendor #1 (kind=platform) is the marketplace's own warehouse.

    ``owner_user_id`` points at auth.users.id (other service, other DB: no FK by design).
    """
    __tablename__ = "vendors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name_fa: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16), default="third_party")  # platform | third_party
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | active | suspended
    wallet_hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), nullable=False)
    owner_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    owner_user_realm: Mapped[str] = mapped_column(String(16), default="seller", server_default="seller", nullable=False)
    # Allowed fulfillment (delivery) modes, JSON list of (Phase 2b, app.delivery):
    # vendor_direct | in_person_pickup | platform_warehouse (platform only) | platform_fulfilment
    # (wholesale is a sales channel, not a delivery mode: see Offer.sale_mode / min_order_qty)
    fulfillment_modes_json: Mapped[str] = mapped_column(Text, default='["vendor_direct"]')
    # Phase 2b: vendor-written delivery terms snapshot (pushed by the vendor service) and whether the
    # platform lets this vendor use platform_fulfilment (needs collection capacity; admin toggle).
    delivery_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    wholesale_min_order_toman: Mapped[int | None] = mapped_column(BigInteger)
    wholesale_price_visibility: Mapped[str] = mapped_column(String(16), default="approved_only", server_default="approved_only")
    wholesale_required_docs_json: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    wholesale_suspended: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    wholesale_suspended_reason: Mapped[str | None] = mapped_column(Text)
    rating_score: Mapped[float | None] = mapped_column(Numeric(2, 1, asdecimal=False))
    rating_is_new: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    rating_on_time_pct: Mapped[int | None] = mapped_column(SmallInteger)
    rating_reviews_n: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sales_n_bucket: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rating_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rating_active_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    club_badge_fa: Mapped[str] = mapped_column(String(80), default="", server_default="")
    club_tier_code: Mapped[str] = mapped_column(String(32), default="", server_default="")
    club_member_prices_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_platform_store: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    platform_fulfilment_allowed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    returns_policy_fa: Mapped[str] = mapped_column(Text, default="")
    contact_json: Mapped[str] = mapped_column(Text, default="{}")
    commission_percent: Mapped[float] = mapped_column(Float, default=0.0)  # settlement is Phase 3
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    offers: Mapped[list["Offer"]] = relationship(back_populates="vendor", cascade="all, delete-orphan")


class Offer(Base):
    """One vendor's offer for one reference product (Model B "buy box" candidate).

    Phase 0: the platform vendor's offer has ``mirrors_product=True``: its effective price and
    stock are read from the Product row so the existing inventory ledger keeps working unchanged.
    Phase 1 moves stock/reservations onto offers for every vendor.
    """
    __tablename__ = "offers"
    __table_args__ = (UniqueConstraint("product_id", "vendor_id", name="uq_offer_product_vendor"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id", ondelete="CASCADE"), index=True)
    price_toman: Mapped[int] = mapped_column(BigInteger, default=0)
    member_price_toman: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    stock: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    mirrors_product: Mapped[bool] = mapped_column(Boolean, default=False)
    # Sales channel / pricing model (not delivery): retail | wholesale | both. Quantity price tiers
    # (offer_price_tiers) and B2B-only visibility are Phase 2 — docs/architecture.md §6b.
    sale_mode: Mapped[str] = mapped_column(String(16), default="retail")
    min_order_qty: Mapped[int] = mapped_column(Integer, default=1)
    pack_unit: Mapped[str] = mapped_column(String(16), default="piece", server_default="piece")
    units_per_pack: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    pack_weight_grams: Mapped[int | None] = mapped_column(Integer)
    tiers: Mapped[list["OfferPriceTier"]] = relationship(
        cascade="all, delete-orphan", order_by="OfferPriceTier.min_qty", lazy="selectin",
    )
    # Subset of the vendor's modes; empty list = inherit vendor.fulfillment_modes_json
    fulfillment_modes_json: Mapped[str] = mapped_column(Text, default="[]")
    # Phase 2b.1: this seller's packed weight (grams); empty = use the product's weight_grams
    weight_grams: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    vendor: Mapped[Vendor] = relationship(back_populates="offers")
    product: Mapped[Product] = relationship(back_populates="offers")


class OfferPriceTier(Base):
    __tablename__ = "offer_price_tiers"
    __table_args__ = (
        UniqueConstraint("offer_id", "channel", "min_qty", name="uq_offer_tier_qty"),
        CheckConstraint("min_qty >= 1 AND price_toman > 0", name="ck_offer_tier_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offer_id: Mapped[int] = mapped_column(ForeignKey("offers.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16), default="wholesale", server_default="wholesale")
    min_qty: Mapped[int] = mapped_column(Integer)
    price_toman: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommissionRule(Base):
    """Phase 3a: platform commission on the item price (never shipping), set on the category tree.

    One row = one node of the tree for one sales channel: global default (no category), a category, or
    a subcategory. Resolution: subcategory → its category → global default → 0. ``channel`` is
    ``retail`` now; Phase 2c (wholesale) adds ``wholesale`` rows without a schema change.
    Rates are basis points (100 = 1%); seed = global 0% (dev default) until the owner decides."""
    __tablename__ = "commission_rules"
    __table_args__ = (UniqueConstraint("channel", "category_id", "subcategory_id", name="uq_commission_node"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(16), default="retail")
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), nullable=True, index=True)
    subcategory_id: Mapped[int | None] = mapped_column(ForeignKey("subcategories.id", ondelete="CASCADE"), nullable=True, index=True)
    rate_bp: Mapped[int] = mapped_column(Integer, default=0)
    note_fa: Mapped[str] = mapped_column(String(255), default="")
    updated_by: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ProductVideo(Base):
    __tablename__ = "product_videos"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    revision_id: Mapped[int]
    author_id: Mapped[int] = mapped_column(ForeignKey("authors.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    summary: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    duration_ms: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    views: Mapped[int] = mapped_column(default=0)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),server_default=func.now())


class VideoPlacement(Base):
    __tablename__ = "video_placements"
    video_id: Mapped[int] = mapped_column(ForeignKey("product_videos.id",ondelete="CASCADE"),primary_key=True)
    target_type: Mapped[str] = mapped_column(String(20),primary_key=True)
    target_id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(20))


class VideoViewsDaily(Base):
    __tablename__ = "video_views_daily"
    video_id: Mapped[int] = mapped_column(ForeignKey("product_videos.id",ondelete="CASCADE"),primary_key=True)
    day = mapped_column(Date,primary_key=True)
    views: Mapped[int] = mapped_column(default=0)


class VendorMembership(Base):
    """Documented membership interval for rating eligibility; grants no panel privileges."""
    __tablename__ = "vendor_memberships"
    id: Mapped[int] = mapped_column(primary_key=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"), index=True)
    user_id: Mapped[int] = mapped_column(index=True)
    user_realm: Mapped[str] = mapped_column(String(16), default="seller", server_default="seller", nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[int]
    recorded_by_realm: Mapped[str] = mapped_column(String(16), default="admin", server_default="admin", nullable=False)
    evidence: Mapped[str] = mapped_column(String(240))


class PlacementNotice(Base):
    __tablename__="creator_placement_notices"
    video_id:Mapped[int]=mapped_column(primary_key=True)
    product_id:Mapped[int]=mapped_column(primary_key=True)


class PromotedPlacement(Base):
    __tablename__ = "promoted_placements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    vendor_id: Mapped[int] = mapped_column(Integer, index=True)
    product_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    offer_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    placement: Mapped[str] = mapped_column(String(16), index=True)
    category_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="inactive", server_default="inactive", index=True)
