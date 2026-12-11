"""Allow only one active wallet payment per order."""
from alembic import op
import sqlalchemy as sa


revision = "007_wallet_order_payment_claim"
down_revision = "006_vendor_deposit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    predicate = sa.text("purpose = 'order' AND gateway_code = 'wallet' AND status <> 'failed'")
    op.create_index(
        "uq_payments_wallet_order_active",
        "payments",
        ["order_id"],
        unique=True,
        postgresql_where=predicate,
        sqlite_where=predicate,
    )


def downgrade() -> None:
    op.drop_index("uq_payments_wallet_order_active", table_name="payments")
