"""Persist verified review mission events for cursor-based delivery."""
from alembic import op
import sqlalchemy as sa

revision = "027_mission_event_outbox"
down_revision = "026_club_hooks"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("reviews", sa.Column("verified_buyer", sa.Boolean(), nullable=False,
        server_default=sa.false()))
    op.create_table(
        "mission_event_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_key", sa.String(128), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_mission_event_outbox_event_key", "mission_event_outbox", ["event_key"], unique=True)
    op.create_index("ix_mission_event_outbox_created_at", "mission_event_outbox", ["created_at"])


def downgrade():
    op.drop_index("ix_mission_event_outbox_created_at", table_name="mission_event_outbox")
    op.drop_index("ix_mission_event_outbox_event_key", table_name="mission_event_outbox")
    op.drop_table("mission_event_outbox")
    op.drop_column("reviews", "verified_buyer")
