"""Marketplace Phase 0: vendors + offers (Model B). Vendor #1 = platform warehouse.

Every existing product gets a platform offer with mirrors_product=true, so price/stock keep
living on products (inventory ledger unchanged) until Phase 1 moves stock onto offers.

Revision ID: 015_marketplace_vendors_offers
"""
import json
import os

from alembic import op
import sqlalchemy as sa

revision = "015_marketplace_vendors_offers"
down_revision = "014_article_tags"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vendors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("name_fa", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="third_party"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("owner_user_id", sa.Integer(), nullable=True, index=True),
        sa.Column("fulfillment_modes_json", sa.Text(), nullable=False, server_default='["platform_shipping"]'),
        sa.Column("returns_policy_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("contact_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("commission_percent", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("vendor_id", sa.Integer(), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("price_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("stock", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reserved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mirrors_product", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sale_mode", sa.String(16), nullable=False, server_default="retail"),
        sa.Column("min_order_qty", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("fulfillment_modes_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("product_id", "vendor_id", name="uq_offer_product_vendor"),
    )
    vid = int(os.environ.get("PLATFORM_VENDOR_ID") or 1)
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO vendors (id, slug, name_fa, kind, status, fulfillment_modes_json) "
            "VALUES (:id, :slug, :name, 'platform', 'active', :modes)"
        ),
        {
            "id": vid,
            "slug": os.environ.get("PLATFORM_VENDOR_SLUG") or "platform",
            "name": os.environ.get("PLATFORM_VENDOR_NAME_FA") or "انبار مرکزی",
            "modes": json.dumps(["platform_shipping", "in_person_pickup"]),
        },
    )
    if conn.dialect.name == "postgresql":
        conn.execute(sa.text("SELECT setval(pg_get_serial_sequence('vendors','id'), (SELECT MAX(id) FROM vendors))"))
    # Existing catalogue -> sold by the platform vendor (price/stock mirrored from products).
    conn.execute(
        sa.text(
            "INSERT INTO offers (product_id, vendor_id, price_toman, stock, reserved, mirrors_product, is_active) "
            "SELECT id, :vid, price_toman, stock, reserved, true, true FROM products"
        ),
        {"vid": vid},
    )


def downgrade():
    op.drop_table("offers")
    op.drop_table("vendors")
