"""Record order channel on ledger entries for reporting."""
from alembic import op
import sqlalchemy as sa

revision = "004_channel"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ledger_entries", sa.Column("channel", sa.String(16), nullable=False, server_default="retail"))
    op.create_index("ix_ledger_entries_channel", "ledger_entries", ["channel"])


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM ledger_entries WHERE channel <> 'retail' LIMIT 1")).first():
        raise RuntimeError("Cannot remove channel from existing wholesale ledger entries")
    op.drop_index("ix_ledger_entries_channel", table_name="ledger_entries")
    op.drop_column("ledger_entries", "channel")
