"""Back-in-stock alerts (خبرم کن).

Revision ID: 011_stock_alerts
"""
from alembic import op
import sqlalchemy as sa

revision = "011_stock_alerts"
down_revision = "010_quote_holds"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stock_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(16), nullable=False, server_default="email"),
        sa.Column("contact", sa.String(254), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_stock_alerts_product_pending", "stock_alerts", ["product_id", "notified_at"])
    op.create_index("ix_stock_alerts_contact", "stock_alerts", ["contact"])
    # Carry over the old email-only requests (stock_notify is kept, read-only from now on).
    op.execute(
        "INSERT INTO stock_alerts (product_id, user_id, channel, contact, created_at) "
        "SELECT product_id, user_id, 'email', lower(trim(email)), created_at FROM stock_notify "
        "WHERE product_id IS NOT NULL AND email LIKE '%@%'"
    )


def downgrade():
    op.drop_index("ix_stock_alerts_contact", table_name="stock_alerts")
    op.drop_index("ix_stock_alerts_product_pending", table_name="stock_alerts")
    op.drop_table("stock_alerts")
