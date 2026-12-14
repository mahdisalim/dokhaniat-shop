"""Type account references in shared catalog data by owning identity realm."""
from alembic import op
import sqlalchemy as sa


revision = "036_typed_account_references"
down_revision = "035_hookah_bowl_hmd_mouthpiece"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("taste_results", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))
    op.create_index("ix_taste_results_user_realm", "taste_results", ["user_realm"])
    op.drop_index("uq_taste_result_active_user_test", table_name="taste_results")
    op.create_index("uq_taste_result_active_user_test", "taste_results", ["user_realm", "user_id", "test_key"], unique=True,
                    postgresql_where=sa.text("is_active = true"), sqlite_where=sa.text("is_active = 1"))
    columns = (
        ("reviews", "user_realm", "customer"),
        ("stock_notify", "user_realm", "customer"),
        ("stock_alerts", "user_realm", "customer"),
        ("authors", "user_realm", "creator"),
        ("vendors", "owner_user_realm", "seller"),
        ("vendor_memberships", "user_realm", "seller"),
        ("vendor_memberships", "recorded_by_realm", "admin"),
    )
    for table, column, realm in columns:
        op.add_column(table, sa.Column(column, sa.String(16), nullable=False, server_default=realm))
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    op.drop_index("uq_taste_result_active_user_test", table_name="taste_results")
    op.create_index("uq_taste_result_active_user_test", "taste_results", ["user_id", "test_key"], unique=True,
                    postgresql_where=sa.text("is_active = true"), sqlite_where=sa.text("is_active = 1"))
    op.drop_index("ix_taste_results_user_realm", table_name="taste_results")
    op.drop_column("taste_results", "user_realm")
    for table, column, _realm in reversed((
        ("reviews", "user_realm", "customer"),
        ("stock_notify", "user_realm", "customer"),
        ("stock_alerts", "user_realm", "customer"),
        ("authors", "user_realm", "creator"),
        ("vendors", "owner_user_realm", "seller"),
        ("vendor_memberships", "user_realm", "seller"),
        ("vendor_memberships", "recorded_by_realm", "admin"),
    )):
        op.drop_index(f"ix_{table}_{column}", table_name=table)
        op.drop_column(table, column)
