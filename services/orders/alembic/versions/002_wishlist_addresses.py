"""wishlist + addresses + shipping_method"""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("orders", sa.Column("shipping_method", sa.String(64), server_default="standard", nullable=False))
    op.create_table(
        "addresses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(64), server_default="خانه"),
        sa.Column("full_name", sa.String(128), server_default=""),
        sa.Column("phone", sa.String(32), server_default=""),
        sa.Column("province", sa.String(64), server_default=""),
        sa.Column("city", sa.String(64), server_default=""),
        sa.Column("line1", sa.Text(), server_default=""),
        sa.Column("postal_code", sa.String(20), server_default=""),
        sa.Column("is_default", sa.Boolean(), server_default="false"),
    )
    op.create_index("ix_addresses_user_id", "addresses", ["user_id"])
    op.create_table(
        "wishlist_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "product_id", name="uq_wishlist"),
    )
    op.create_index("ix_wishlist_items_user_id", "wishlist_items", ["user_id"])

def downgrade():
    op.drop_table("wishlist_items")
    op.drop_table("addresses")
    op.drop_column("orders", "shipping_method")
