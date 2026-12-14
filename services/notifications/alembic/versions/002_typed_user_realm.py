"""Keep user-targeted outbox rows scoped to their identity realm."""
from alembic import op
import sqlalchemy as sa

revision = "002_typed_user_realm"
down_revision = "001_init"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("messages", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))
    op.create_index("ix_messages_user_realm", "messages", ["user_realm"])


def downgrade():
    op.drop_index("ix_messages_user_realm", table_name="messages")
    op.drop_column("messages", "user_realm")
