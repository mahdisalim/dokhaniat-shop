"""Add admin-managed hookah-ready sets."""
from alembic import op
import sqlalchemy as sa


revision = "031_hookah_ready_sets"
down_revision = "030_taste_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hookah_build",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("share_code", sa.String(32), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("guest_token", sa.String(128), nullable=True),
        sa.Column("source", sa.String(16), nullable=False, server_default="admin"),
        sa.Column("creator_ref", sa.String(128), nullable=True),
        sa.Column("title_fa", sa.String(255), nullable=False),
        sa.Column("slots_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("price_snapshot_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("source IN ('user', 'admin', 'creator')", name="ck_hookah_build_source"),
        sa.CheckConstraint("status IN ('draft', 'pending', 'published')", name="ck_hookah_build_status"),
        sa.CheckConstraint("price_snapshot_toman >= 0", name="ck_hookah_build_price_snapshot"),
    )
    op.create_index("ix_hookah_build_share_code", "hookah_build", ["share_code"], unique=True)
    op.create_index("ix_hookah_build_user_id", "hookah_build", ["user_id"])
    op.create_index("ix_hookah_build_guest_token", "hookah_build", ["guest_token"])
    op.create_index("ix_hookah_build_status_public", "hookah_build", ["status", "is_public"])


def downgrade() -> None:
    op.drop_index("ix_hookah_build_status_public", table_name="hookah_build")
    op.drop_index("ix_hookah_build_guest_token", table_name="hookah_build")
    op.drop_index("ix_hookah_build_user_id", table_name="hookah_build")
    op.drop_index("ix_hookah_build_share_code", table_name="hookah_build")
    op.drop_table("hookah_build")
