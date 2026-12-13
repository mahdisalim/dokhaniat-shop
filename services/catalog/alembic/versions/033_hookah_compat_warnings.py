"""Make hookah compatibility advisory by default."""
from alembic import op
import sqlalchemy as sa


revision = "033_hookah_compat_warnings"
down_revision = "032_hookah_builder_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE hookah_builder_settings "
        "SET unknown_policy = 'allow_with_warning' "
        "WHERE unknown_policy = 'block'"
    )
    with op.batch_alter_table("hookah_builder_settings") as batch_op:
        batch_op.alter_column(
            "unknown_policy",
            existing_type=sa.String(length=24),
            existing_nullable=False,
            server_default="allow_with_warning",
        )


def downgrade() -> None:
    op.execute(
        "UPDATE hookah_builder_settings "
        "SET unknown_policy = 'block' "
        "WHERE unknown_policy = 'allow_with_warning'"
    )
    with op.batch_alter_table("hookah_builder_settings") as batch_op:
        batch_op.alter_column(
            "unknown_policy",
            existing_type=sa.String(length=24),
            existing_nullable=False,
            server_default="block",
        )
