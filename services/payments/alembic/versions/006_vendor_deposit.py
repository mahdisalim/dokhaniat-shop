"""Constrain seller deposit payments to a vendor subject and positive amount."""
from alembic import op

revision = "006_vendor_deposit"
down_revision = "005_club_purposes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_payments_vendor_deposit_target",
        "payments",
        "purpose <> 'vendor_deposit' OR (subject_id IS NOT NULL AND order_id = 0 AND amount_toman > 0)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_payments_vendor_deposit_target", "payments", type_="check")
