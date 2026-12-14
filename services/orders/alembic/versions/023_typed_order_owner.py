"""Type every buyer owner key as belonging to the customer realm."""
from alembic import op
import sqlalchemy as sa


revision = "023_typed_order_owner"
down_revision = "022_checkout_address_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("carts", "orders", "addresses", "wishlist_items"):
        op.add_column(table, sa.Column("user_realm", sa.String(length=16), nullable=False,
                                       server_default="customer"))
        op.create_index(f"ix_{table}_user_realm", table, ["user_realm"])
    op.drop_constraint("uq_carts_user_channel", "carts", type_="unique")
    op.create_unique_constraint(
        "uq_carts_user_realm_channel", "carts", ["user_realm", "user_id", "channel"]
    )
    op.drop_constraint("uq_wishlist", "wishlist_items", type_="unique")
    op.create_unique_constraint("uq_wishlist_realm", "wishlist_items", ["user_realm", "user_id", "product_id"])


def downgrade() -> None:
    op.drop_constraint("uq_carts_user_realm_channel", "carts", type_="unique")
    op.create_unique_constraint("uq_carts_user_channel", "carts", ["user_id", "channel"])
    op.drop_constraint("uq_wishlist_realm", "wishlist_items", type_="unique")
    op.create_unique_constraint("uq_wishlist", "wishlist_items", ["user_id", "product_id"])
    for table in ("wishlist_items", "addresses", "orders", "carts"):
        op.drop_index(f"ix_{table}_user_realm", table_name=table)
        op.drop_column(table, "user_realm")
