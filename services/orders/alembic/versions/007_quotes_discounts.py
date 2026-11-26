"""Quotes (پیش‌فاکتور), discount codes, and order linkage."""
from alembic import op
import sqlalchemy as sa

revision = "007_quotes_discounts"
down_revision = "006_order_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("quote_id", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("consultation_id", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("discount_code_id", sa.Integer(), nullable=True))
    op.add_column("orders", sa.Column("discount_toman", sa.BigInteger(), server_default="0", nullable=False))
    op.create_index("ix_orders_quote_id", "orders", ["quote_id"])
    op.create_index("ix_orders_consultation_id", "orders", ["consultation_id"])

    op.create_table(
        "discount_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="percent"),
        sa.Column("value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("min_order_toman", sa.BigInteger(), nullable=True),
        sa.Column("max_cap_toman", sa.BigInteger(), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("usage_limit_total", sa.Integer(), nullable=True),
        sa.Column("usage_limit_per_user", sa.Integer(), nullable=True),
        sa.Column("restrict_user_id", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by_admin_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_discount_codes_code", "discount_codes", ["code"], unique=True)

    op.create_table(
        "discount_redemptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code_id", sa.Integer(), sa.ForeignKey("discount_codes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("quote_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_discount_redemptions_code_id", "discount_redemptions", ["code_id"])
    op.create_index("ix_discount_redemptions_user_id", "discount_redemptions", ["user_id"])

    op.create_table(
        "quotes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quote_number", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("consultation_id", sa.Integer(), sa.ForeignKey("consultation_requests.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("built_by_admin_id", sa.Integer(), nullable=True),
        sa.Column("sent_by_admin_id", sa.Integer(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("manual_discount_kind", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("manual_discount_value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("manual_discount_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("manual_discount_admin_id", sa.Integer(), nullable=True),
        sa.Column("discount_code_id", sa.Integer(), nullable=True),
        sa.Column("discount_code_str", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("discount_code_amount", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("change_request_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("renewal_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("converted_order_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_quotes_quote_number", "quotes", ["quote_number"])
    op.create_index("ix_quotes_consultation_id", "quotes", ["consultation_id"])
    op.create_index("ix_quotes_user_id", "quotes", ["user_id"])
    op.create_index("ix_quotes_status", "quotes", ["status"])

    op.create_table(
        "quote_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quote_id", sa.Integer(), sa.ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="product"),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("sku", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("name_fa", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("unit_price_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("discount_kind", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("discount_value", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_quote_lines_quote_id", "quote_lines", ["quote_id"])


def downgrade():
    op.drop_table("quote_lines")
    op.drop_table("quotes")
    op.drop_table("discount_redemptions")
    op.drop_table("discount_codes")
    op.drop_index("ix_orders_consultation_id", table_name="orders")
    op.drop_index("ix_orders_quote_id", table_name="orders")
    op.drop_column("orders", "discount_toman")
    op.drop_column("orders", "discount_code_id")
    op.drop_column("orders", "consultation_id")
    op.drop_column("orders", "quote_id")
