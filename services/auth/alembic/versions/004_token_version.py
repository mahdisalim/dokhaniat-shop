"""users.token_version for refresh/session revocation (#10)"""
from alembic import op
import sqlalchemy as sa

revision = "004_token_version"
down_revision = "003_email_verify_otp_channels"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_column("users", "token_version")
