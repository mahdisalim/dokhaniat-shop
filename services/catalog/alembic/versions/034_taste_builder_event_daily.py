"""Add anonymous, aggregated taste and hookah-builder event counters."""
from alembic import op
import sqlalchemy as sa


revision = "034_taste_builder_event_daily"
down_revision = "033_taste_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "taste_builder_event_daily",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("event_name", sa.String(length=32), nullable=False),
        sa.Column("test_key", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("entry_key", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("question_key", sa.String(length=48), nullable=False, server_default=""),
        sa.Column("slot_key", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("warning_code", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "day", "event_name", "test_key", "entry_key", "question_key", "slot_key", "warning_code",
            name="uq_taste_builder_event_daily_bucket",
        ),
        sa.CheckConstraint("count > 0", name="ck_taste_builder_event_daily_count"),
    )
    op.create_index("ix_taste_builder_event_daily_day", "taste_builder_event_daily", ["day"])
    op.create_index("ix_taste_builder_event_daily_event_name", "taste_builder_event_daily", ["event_name"])


def downgrade() -> None:
    op.drop_index("ix_taste_builder_event_daily_event_name", table_name="taste_builder_event_daily")
    op.drop_index("ix_taste_builder_event_daily_day", table_name="taste_builder_event_daily")
    op.drop_table("taste_builder_event_daily")
