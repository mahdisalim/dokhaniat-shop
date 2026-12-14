"""Type seller and buyer ownership references in Orders-owned marketplace data."""
from alembic import op
import sqlalchemy as sa


revision = "024_typed_account_references"
down_revision = "023_typed_order_owner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vendor_orders", sa.Column("rating_owner_user_realm", sa.String(16), nullable=False, server_default="seller"))
    op.create_index("ix_vendor_orders_rating_owner_user_realm", "vendor_orders", ["rating_owner_user_realm"])
    op.add_column("b2b_profiles", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))
    op.create_index("ix_b2b_profiles_user_realm", "b2b_profiles", ["user_realm"])


def downgrade() -> None:
    op.drop_index("ix_b2b_profiles_user_realm", table_name="b2b_profiles")
    op.drop_column("b2b_profiles", "user_realm")
    op.drop_index("ix_vendor_orders_rating_owner_user_realm", table_name="vendor_orders")
    op.drop_column("vendor_orders", "rating_owner_user_realm")
