"""Store the private seller score projection from Orders."""
from alembic import op
import sqlalchemy as sa

revision = "008_vendor_scores"
down_revision = "007_wholesale_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vendor_score_snapshot",
        sa.Column("vendor_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("event_sequence", sa.Integer, nullable=False),
        sa.Column("payload_json", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("vendor_score_snapshot")
