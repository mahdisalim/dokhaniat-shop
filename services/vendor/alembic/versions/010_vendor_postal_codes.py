"""Add store and pickup postal codes without blocking existing vendors."""
from alembic import op
import sqlalchemy as sa


revision = "010_vendor_postal_codes"
down_revision = "009_wallet_debt_reminder"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("vendor_profiles", sa.Column("postal_code", sa.String(length=20), nullable=True))
    op.add_column("vendor_profiles", sa.Column("pickup_postal_code", sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column("vendor_profiles", "pickup_postal_code")
    op.drop_column("vendor_profiles", "postal_code")
