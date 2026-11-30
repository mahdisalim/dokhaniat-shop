"""Add the seller inbox projection of Orders wholesale access decisions."""
from alembic import op
import sqlalchemy as sa

revision = "007_wholesale_requests"
down_revision = "006_wholesale"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vendor_wholesale_requests",
        sa.Column("access_id", sa.Integer, primary_key=True),
        sa.Column("catalog_vendor_id", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("event_sequence", sa.Integer, nullable=False),
        sa.Column("snapshot_json", sa.Text, nullable=False),
    )
    op.create_index("ix_vendor_wholesale_requests_inbox", "vendor_wholesale_requests", ["catalog_vendor_id", "status"])


def downgrade() -> None:
    op.drop_table("vendor_wholesale_requests")
