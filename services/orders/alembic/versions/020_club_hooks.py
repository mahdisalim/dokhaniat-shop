"""Add optional club metadata and a cursor for its asynchronous order feed."""
from alembic import op
import sqlalchemy as sa

revision = "020_club_hooks"
down_revision = "019b_rating_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orders", sa.Column("club_touched_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("orders", sa.Column("affiliate_code", sa.String(32), nullable=True))
    op.add_column("orders", sa.Column("club_shipping_discount_toman", sa.BigInteger(), server_default="0", nullable=False))
    op.add_column("orders", sa.Column("club_snapshot_json", sa.Text(), server_default="", nullable=False))
    op.create_index("ix_orders_club_touched_at", "orders", ["club_touched_at"])
    op.execute("UPDATE orders SET club_touched_at = paid_at WHERE paid_at IS NOT NULL")
    op.add_column("order_items", sa.Column("list_unit_price_toman", sa.BigInteger(), nullable=True))
    op.add_column("order_items", sa.Column("member_price_applied", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("discount_codes", sa.Column("source", sa.String(24), nullable=True))
    op.add_column("discount_codes", sa.Column("source_ref", sa.String(100), nullable=True))
    op.add_column("discount_codes", sa.Column("club_channel_scope", sa.String(16), server_default="all", nullable=False))
    op.create_index("ix_discount_codes_source_ref", "discount_codes", ["source", "source_ref"], unique=True)


def downgrade():
    op.drop_index("ix_discount_codes_source_ref", table_name="discount_codes")
    op.drop_column("discount_codes", "club_channel_scope")
    op.drop_column("discount_codes", "source_ref")
    op.drop_column("discount_codes", "source")
    op.drop_column("order_items", "member_price_applied")
    op.drop_column("order_items", "list_unit_price_toman")
    op.drop_index("ix_orders_club_touched_at", table_name="orders")
    op.drop_column("orders", "club_snapshot_json")
    op.drop_column("orders", "club_shipping_discount_toman")
    op.drop_column("orders", "affiliate_code")
    op.drop_column("orders", "club_touched_at")
