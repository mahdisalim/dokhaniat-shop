"""Scope subject-payment idempotency to the owner identity realm."""
from alembic import op

revision = "009_realm_idempotency"
down_revision = "008_typed_payment_owner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("uq_payments_club_subject_idem", table_name="payments")
    op.execute("""
        CREATE UNIQUE INDEX uq_payments_club_subject_idem
        ON payments (purpose, subject_id, user_realm, user_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL AND purpose <> 'order'
    """)


def downgrade() -> None:
    op.drop_index("uq_payments_club_subject_idem", table_name="payments")
    op.execute("""
        CREATE UNIQUE INDEX uq_payments_club_subject_idem
        ON payments (purpose, subject_id, user_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL AND purpose <> 'order'
    """)
