"""Add pack-based offers and wholesale catalog settings."""

from alembic import op
import sqlalchemy as sa

revision = "021_wholesale"
down_revision = "020_platform_store"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("offers", sa.Column("pack_unit", sa.String(16), nullable=False, server_default="piece"))
    op.add_column("offers", sa.Column("units_per_pack", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("offers", sa.Column("pack_weight_grams", sa.Integer()))
    op.create_table(
        "offer_price_tiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offer_id", sa.Integer(), sa.ForeignKey("offers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False, server_default="wholesale"),
        sa.Column("min_qty", sa.Integer(), nullable=False),
        sa.Column("price_toman", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("offer_id", "channel", "min_qty", name="uq_offer_tier_qty"),
        sa.CheckConstraint("min_qty >= 1 AND price_toman > 0", name="ck_offer_tier_valid"),
    )
    op.add_column("vendors", sa.Column("wholesale_min_order_toman", sa.BigInteger()))
    op.add_column("vendors", sa.Column("wholesale_price_visibility", sa.String(16), nullable=False, server_default="approved_only"))
    op.add_column("vendors", sa.Column("wholesale_required_docs_json", sa.Text(), nullable=False, server_default="[]"))
    op.add_column("vendors", sa.Column("wholesale_suspended", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("vendors", sa.Column("wholesale_suspended_reason", sa.Text()))
    op.add_column("categories", sa.Column("max_qty_per_order_wholesale", sa.Integer()))
    for channel in ("retail", "wholesale"):
        name = f"has_{channel}_offer"
        op.add_column("products", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))
        op.create_index(f"ix_products_{name}", "products", [name])
    op.execute("""INSERT INTO offer_price_tiers (offer_id, min_qty, price_toman)
        SELECT id, min_order_qty, price_toman FROM offers
        WHERE sale_mode IN ('wholesale', 'both') AND min_order_qty >= 1 AND price_toman > 0""")
    for channel in ("retail", "wholesale"):
        op.execute(sa.text(f"""UPDATE products SET has_{channel}_offer = EXISTS (
            SELECT 1 FROM offers JOIN vendors ON vendors.id = offers.vendor_id
            WHERE offers.product_id = products.id AND offers.is_active AND vendors.status = 'active'
            AND offers.sale_mode IN ('{channel}', 'both'))"""))


def downgrade() -> None:
    for channel in ("wholesale", "retail"):
        name = f"has_{channel}_offer"
        op.drop_index(f"ix_products_{name}", table_name="products")
        op.drop_column("products", name)
    op.drop_column("categories", "max_qty_per_order_wholesale")
    for name in ("wholesale_suspended_reason", "wholesale_suspended", "wholesale_required_docs_json",
                 "wholesale_price_visibility", "wholesale_min_order_toman"):
        op.drop_column("vendors", name)
    op.drop_table("offer_price_tiers")
    for name in ("pack_weight_grams", "units_per_pack", "pack_unit"):
        op.drop_column("offers", name)
