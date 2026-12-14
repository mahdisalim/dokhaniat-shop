"""Type each payment owner by the identity realm that issued the session."""
from alembic import op
import sqlalchemy as sa


revision = "008_typed_payment_owner"
down_revision = "007_wallet_order_payment_claim"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("user_realm", sa.String(length=16), nullable=False,
                                         server_default="customer"))
    op.create_index("ix_payments_user_realm", "payments", ["user_realm"])


def downgrade() -> None:
    op.drop_index("ix_payments_user_realm", table_name="payments")
    op.drop_column("payments", "user_realm")
