"""Split carts by channel and snapshot the wholesale pack and buyer at checkout."""
from alembic import op
import sqlalchemy as sa

revision = "018b_wholesale_checkout"
down_revision = "018_wholesale"
branch_labels = None
depends_on = None

ORDER_TABLES = ("orders", "vendor_orders", "order_items")


def upgrade() -> None:
    for table in ("carts", *ORDER_TABLES):
        op.add_column(table, sa.Column("channel", sa.String(16), nullable=False, server_default="retail"))
    op.drop_constraint("carts_user_id_key", "carts", type_="unique")
    op.create_unique_constraint("uq_carts_user_channel", "carts", ["user_id", "channel"])
    op.add_column("orders", sa.Column("business_snapshot_json", sa.Text, nullable=False, server_default=""))
    op.add_column("order_items", sa.Column("pack_unit", sa.String(16), nullable=False, server_default="piece"))
    op.add_column("order_items", sa.Column("units_per_pack", sa.Integer, nullable=False, server_default="1"))


def downgrade() -> None:
    for table in ("carts", *ORDER_TABLES):
        row = op.get_bind().execute(sa.text(f"SELECT 1 FROM {table} WHERE channel <> 'retail' LIMIT 1")).first()
        if row:
            raise RuntimeError("Cannot remove the wholesale channel while wholesale carts or orders exist")
    op.drop_column("order_items", "units_per_pack")
    op.drop_column("order_items", "pack_unit")
    op.drop_column("orders", "business_snapshot_json")
    op.drop_constraint("uq_carts_user_channel", "carts", type_="unique")
    op.create_unique_constraint("carts_user_id_key", "carts", ["user_id"])
    for table in reversed(("carts", *ORDER_TABLES)):
        op.drop_column(table, "channel")
