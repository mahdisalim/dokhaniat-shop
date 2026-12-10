from alembic import op
import sqlalchemy as sa

revision = "026_club_hooks"
down_revision = "025_creator_placements"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("offers", sa.Column("member_price_toman", sa.BigInteger(), nullable=True))
    op.add_column("vendors", sa.Column("club_badge_fa", sa.String(80), nullable=False, server_default=""))
    op.add_column("vendors", sa.Column("club_tier_code", sa.String(32), nullable=False, server_default=""))
    op.add_column("vendors", sa.Column("club_member_prices_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "promoted_placements",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=True),
        sa.Column("offer_id", sa.Integer(), nullable=True),
        sa.Column("placement", sa.String(16), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="inactive"),
    )
    for column in ("vendor_id", "product_id", "offer_id", "placement", "category_id", "status"):
        op.create_index(f"ix_promoted_placements_{column}", "promoted_placements", [column])


def downgrade():
    for column in ("status", "category_id", "placement", "offer_id", "product_id", "vendor_id"):
        op.drop_index(f"ix_promoted_placements_{column}", table_name="promoted_placements")
    op.drop_table("promoted_placements")
    op.drop_column("vendors", "club_member_prices_enabled")
    op.drop_column("vendors", "club_tier_code")
    op.drop_column("vendors", "club_badge_fa")
    op.drop_column("offers", "member_price_toman")
