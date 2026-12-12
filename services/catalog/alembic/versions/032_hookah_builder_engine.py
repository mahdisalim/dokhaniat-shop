"""Add admin publication settings for the hookah builder engine."""
from alembic import op
import sqlalchemy as sa


revision = "032_hookah_builder_engine"
down_revision = "031_hookah_ready_sets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hookah_builder_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("unknown_policy", sa.String(length=24), nullable=False, server_default="block"),
        sa.Column("min_slot_coverage_for_publish", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "unknown_policy IN ('block', 'allow_with_warning')",
            name="ck_hookah_builder_unknown_policy",
        ),
        sa.CheckConstraint(
            "min_slot_coverage_for_publish BETWEEN 0 AND 100",
            name="ck_hookah_builder_min_coverage",
        ),
    )


def downgrade() -> None:
    op.drop_table("hookah_builder_settings")
