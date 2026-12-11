"""Add idempotency key for system notices stored in creator inbox."""
from alembic import op
import sqlalchemy as sa


revision = "004_creator_decision_idempotency"
down_revision = "003_creator_payout_accounts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("creator_audit_log", sa.Column("idempotency_key", sa.String(length=160), nullable=True))
    op.create_index("uq_creator_decision_idempotency", "creator_audit_log", ["idempotency_key"], unique=True)


def downgrade():
    op.drop_index("uq_creator_decision_idempotency", table_name="creator_audit_log")
    op.drop_column("creator_audit_log", "idempotency_key")
