"""builder rooms/needs/config tables"""
from alembic import op
import sqlalchemy as sa

revision = "004_builder_rules"
down_revision = "003_reviews"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "builder_rooms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(64), nullable=False, unique=True),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
    )
    op.create_table(
        "builder_needs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(64), nullable=False, unique=True),
        sa.Column("label_fa", sa.String(128), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
    )
    op.create_table(
        "builder_room_needs",
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("builder_rooms.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("need_id", sa.Integer(), sa.ForeignKey("builder_needs.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "builder_config",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("builder_config")
    op.drop_table("builder_room_needs")
    op.drop_table("builder_needs")
    op.drop_table("builder_rooms")
