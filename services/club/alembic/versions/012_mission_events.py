"""Idempotent mission event tracking and customer claim state."""
from alembic import op
import sqlalchemy as sa

revision = "012_mission_events"
down_revision = "011_affiliate_expansion"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("mission_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("mission_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("period_key", sa.String(16), nullable=False, server_default=""),
        sa.Column("ref_type", sa.String(24), nullable=False),
        sa.Column("ref_id", sa.String(80), nullable=False),
        sa.Column("product_id", sa.Integer()),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finalize_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("mission_id", "ref_type", "ref_id", name="uq_mission_event_ref"))
    for column in ("mission_id", "user_id", "period_key", "finalize_at", "status"):
        op.create_index(f"ix_mission_events_{column}", "mission_events", [column])


def downgrade():
    for column in ("status", "finalize_at", "period_key", "user_id", "mission_id"):
        op.drop_index(f"ix_mission_events_{column}", table_name="mission_events")
    op.drop_table("mission_events")
