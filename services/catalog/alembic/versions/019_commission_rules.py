"""Phase 3a: platform commission on the category tree + restricted-sale rules.

- commission_rules: one row per tree node (global default / category / subcategory) and sales channel
  (retail now, wholesale in Phase 2c). Seeded with the global retail default 0% (dev default; the owner
  decides the real numbers later). Commission is on the item price only.
- categories.restricted / categories.max_qty_per_order (per-order cap; off by default).
vendors.commission_percent (Phase 1 placeholder, always 0) is left as is and no longer read.

Revision ID: 019_commission_rules
"""
from alembic import op
import sqlalchemy as sa

revision = "019_commission_rules"
down_revision = "018_shipping_methods"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("categories", sa.Column("restricted", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("categories", sa.Column("max_qty_per_order", sa.Integer(), nullable=True))
    op.create_table(
        "commission_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel", sa.String(16), nullable=False, server_default="retail"),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="CASCADE"), nullable=True),
        sa.Column("subcategory_id", sa.Integer(), sa.ForeignKey("subcategories.id", ondelete="CASCADE"), nullable=True),
        sa.Column("rate_bp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("updated_by", sa.String(128), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("rate_bp >= 0 AND rate_bp <= 10000", name="ck_commission_rate_bp"),
    )
    op.create_index("ix_commission_rules_category_id", "commission_rules", ["category_id"])
    op.create_index("ix_commission_rules_subcategory_id", "commission_rules", ["subcategory_id"])
    # one row per (channel, node); NULL = "no category" must count as equal → COALESCE
    op.execute("CREATE UNIQUE INDEX uq_commission_node ON commission_rules (channel, COALESCE(category_id, 0), COALESCE(subcategory_id, 0))")
    op.execute("INSERT INTO commission_rules (channel, category_id, subcategory_id, rate_bp, note_fa, updated_by) "
               "VALUES ('retail', NULL, NULL, 0, 'پیش‌فرض توسعه — عدد نهایی بعداً تعیین می‌شود', 'migration')")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_commission_node")
    op.drop_index("ix_commission_rules_subcategory_id", table_name="commission_rules")
    op.drop_index("ix_commission_rules_category_id", table_name="commission_rules")
    op.drop_table("commission_rules")
    op.drop_column("categories", "max_qty_per_order")
    op.drop_column("categories", "restricted")
