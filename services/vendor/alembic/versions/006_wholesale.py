"""Store seller wholesale sales and package defaults."""

from alembic import op
import sqlalchemy as sa

revision = "006_wholesale"
down_revision = "005_shipping_methods"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vendor_profiles", sa.Column("wholesale_min_order_toman", sa.BigInteger()))
    op.add_column("vendor_profiles", sa.Column("wholesale_price_visibility", sa.String(16), nullable=False, server_default="approved_only"))
    op.add_column("vendor_profiles", sa.Column("wholesale_required_docs_json", sa.Text(), nullable=False, server_default="[]"))
    op.add_column("vendor_profiles", sa.Column("default_pack_unit", sa.String(16), nullable=False, server_default="piece"))
    op.add_column("vendor_profiles", sa.Column("default_units_per_pack", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    for name in ("default_units_per_pack", "default_pack_unit", "wholesale_required_docs_json",
                 "wholesale_price_visibility", "wholesale_min_order_toman"):
        op.drop_column("vendor_profiles", name)
