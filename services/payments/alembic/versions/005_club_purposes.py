"""Allow a payment to target a club subscription purchase."""
from alembic import op
import sqlalchemy as sa

revision = "005_club_purposes"
down_revision = "004_channel"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("purpose", sa.String(24), nullable=False, server_default="order"))
    op.add_column("payments", sa.Column("subject_id", sa.Integer(), nullable=True))
    op.drop_index("uq_payments_order_idem", table_name="payments")
    op.execute("""
        CREATE UNIQUE INDEX uq_payments_order_idem ON payments (order_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL AND purpose = 'order'
    """)
    op.create_index("ix_payments_purpose", "payments", ["purpose"])
    op.create_index("ix_payments_subject_id", "payments", ["subject_id"])
    op.execute("""
        CREATE UNIQUE INDEX uq_payments_club_subject_idem
        ON payments (purpose, subject_id, user_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL AND purpose <> 'order'
    """)


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM payments WHERE purpose <> 'order' LIMIT 1")).first():
        raise RuntimeError("Cannot remove payment purpose while non-order payments exist")
    op.execute("DROP INDEX IF EXISTS uq_payments_club_subject_idem")
    op.drop_index("ix_payments_subject_id", table_name="payments")
    op.drop_index("ix_payments_purpose", table_name="payments")
    op.drop_index("uq_payments_order_idem", table_name="payments")
    op.execute("""
        CREATE UNIQUE INDEX uq_payments_order_idem ON payments (order_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL
    """)
    op.drop_column("payments", "subject_id")
    op.drop_column("payments", "purpose")
