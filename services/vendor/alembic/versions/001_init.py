"""Vendor ecosystem initial schema.

Revision ID: 001_init
"""
from alembic import op
import sqlalchemy as sa

revision = "001_init"
down_revision = None
branch_labels = None
depends_on = None


def _ts():
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade():
    op.create_table(
        "vendor_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False, unique=True, index=True),
        sa.Column("shop_name_fa", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("contact_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("phone", sa.String(32), nullable=False, server_default=""),
        sa.Column("email", sa.String(255), nullable=False, server_default=""),
        sa.Column("city", sa.String(128), nullable=False, server_default=""),
        sa.Column("address", sa.Text(), nullable=False, server_default=""),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("sales_mode", sa.String(16), nullable=False, server_default="retail_only"),
        sa.Column("delivery_modes_json", sa.Text(), nullable=False, server_default='["vendor_shipping"]'),
        sa.Column("pickup_address", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending", index=True),
        sa.Column("catalog_vendor_id", sa.Integer(), nullable=True, unique=True),
        sa.Column("admin_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        _ts(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "vendor_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(32), nullable=False, server_default="other"),
        sa.Column("title", sa.String(255), nullable=False, server_default=""),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, server_default="submitted"),
        _ts(),
    )
    op.create_table(
        "product_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name_fa", sa.String(255), nullable=False),
        sa.Column("brand", sa.String(128), nullable=False, server_default=""),
        sa.Column("category_hint", sa.String(128), nullable=False, server_default=""),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("reference_url", sa.String(500), nullable=False, server_default=""),
        sa.Column("suggested_price_toman", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending", index=True),
        sa.Column("catalog_product_id", sa.Integer(), nullable=True),
        sa.Column("admin_note", sa.Text(), nullable=False, server_default=""),
        _ts(),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "suborders",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("catalog_vendor_id", sa.Integer(), nullable=False, index=True),
        sa.Column("order_id", sa.Integer(), nullable=False, index=True),
        sa.Column("status", sa.String(32), nullable=False, index=True),
        sa.Column("payment_status", sa.String(16), nullable=False, server_default="unpaid"),
        sa.Column("fulfillment_mode", sa.String(32), nullable=False, server_default="vendor_shipping"),
        sa.Column("subtotal_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("tracking_code", sa.String(64), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("notified_paid", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.String(64), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False, server_default=""),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade():
    for t in ("processed_events", "suborders", "product_requests", "vendor_documents", "vendor_profiles"):
        op.drop_table(t)
