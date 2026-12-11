from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class Profile(Base):
    __tablename__ = "creator_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(unique=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    background: Mapped[str] = mapped_column(Text, default="", server_default="")
    avatar_key: Mapped[str | None] = mapped_column(String(128))
    bio: Mapped[str] = mapped_column(Text)
    topics: Mapped[list] = mapped_column(JSON)
    content_kinds: Mapped[list] = mapped_column(JSON)
    links: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Article(Base):
    __tablename__ = "creator_articles"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("creator_profiles.id"), index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    excerpt: Mapped[str] = mapped_column(Text)
    blocks_json: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Decision(Base):
    __tablename__ = "creator_audit_log"
    __table_args__ = (Index("uq_creator_decision_idempotency", "idempotency_key", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int]
    actor: Mapped[int]
    action: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Video(Base):
    __tablename__ = "videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    uuid: Mapped[str] = mapped_column(String(36), unique=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("creator_profiles.id"), index=True
    )
    primary_product_id: Mapped[int]
    tagged: Mapped[list] = mapped_column(JSON)
    title: Mapped[str] = mapped_column(String(180))
    summary: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(default=1)
    revision_of: Mapped[int | None] = mapped_column(ForeignKey("videos.id"))
    public_id: Mapped[int | None]
    duration_ms: Mapped[int | None]
    width: Mapped[int | None]
    height: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UploadSession(Base):
    __tablename__ = "upload_sessions"
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), primary_key=True)
    total: Mapped[int]
    offset: Mapped[int] = mapped_column(default=0)
    chunks: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MediaObject(Base):
    __tablename__ = "media_objects"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_profile_id: Mapped[int] = mapped_column(
        ForeignKey("creator_profiles.id"), index=True
    )
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), index=True)
    storage_key: Mapped[str] = mapped_column(String(256), unique=True)
    storage_backend: Mapped[str] = mapped_column(String(12))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(12))
    mime: Mapped[str] = mapped_column(String(64))
    purge_after: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )


class Variant(Base):
    __tablename__ = "video_variants"
    __table_args__ = (UniqueConstraint("video_id", "label"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id"), index=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("media_objects.id", ondelete="CASCADE")
    )
    label: Mapped[str] = mapped_column(String(16))
    width: Mapped[int]
    height: Mapped[int]


class ProductRequest(Base):
    __tablename__ = "creator_product_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("creator_profiles.id"), index=True
    )
    requester_kind: Mapped[str] = mapped_column(String(16), default="creator")
    name: Mapped[str] = mapped_column(String(160))
    details: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="submitted")
    product_id: Mapped[int | None]
    review_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Sample(Base):
    __tablename__ = "creator_samples"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("creator_profiles.id"), unique=True
    )
    storage_key: Mapped[str] = mapped_column(String(128))
    mime: Mapped[str] = mapped_column(String(64))


class CreatorPayoutAccount(Base):
    """Encrypted creator bank details, separate from the wallet service."""
    __tablename__ = "creator_payout_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("creator_profiles.id", ondelete="CASCADE"), unique=True)
    iban_enc: Mapped[str] = mapped_column(Text, default="")
    iban_last4: Mapped[str] = mapped_column(String(4), default="")
    holder_name: Mapped[str] = mapped_column(String(255), default="")
    bank_name: Mapped[str] = mapped_column(String(128), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
