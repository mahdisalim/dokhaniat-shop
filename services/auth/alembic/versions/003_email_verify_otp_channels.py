"""email_verified_at + generalized otp_challenges (channel/target/purpose/user_id)"""
from alembic import op
import sqlalchemy as sa

revision = "003_email_verify_otp_channels"
down_revision = "002_phone_otp"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    # Legacy email accounts (already in use without a verification flow) stay usable.
    op.execute(
        sa.text(
            "UPDATE users SET email_verified_at = created_at "
            "WHERE email IS NOT NULL AND email_verified_at IS NULL"
        )
    )

    op.add_column(
        "otp_challenges",
        sa.Column("channel", sa.String(16), nullable=False, server_default="sms"),
    )
    op.add_column("otp_challenges", sa.Column("target", sa.String(255), nullable=True))
    op.add_column("otp_challenges", sa.Column("user_id", sa.Integer(), nullable=True))
    op.execute(sa.text("UPDATE otp_challenges SET target = phone WHERE target IS NULL"))
    op.alter_column("otp_challenges", "target", existing_type=sa.String(255), nullable=False)
    op.create_index("ix_otp_challenges_channel", "otp_challenges", ["channel"])
    op.create_index("ix_otp_challenges_target", "otp_challenges", ["target"])
    op.create_index("ix_otp_challenges_user_id", "otp_challenges", ["user_id"])
    op.drop_index("ix_otp_challenges_phone", table_name="otp_challenges")
    op.drop_column("otp_challenges", "phone")


def downgrade():
    op.add_column("otp_challenges", sa.Column("phone", sa.String(20), nullable=True))
    op.execute(sa.text("UPDATE otp_challenges SET phone = left(target, 20)"))
    op.alter_column("otp_challenges", "phone", existing_type=sa.String(20), nullable=False)
    op.create_index("ix_otp_challenges_phone", "otp_challenges", ["phone"])
    op.drop_index("ix_otp_challenges_user_id", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_target", table_name="otp_challenges")
    op.drop_index("ix_otp_challenges_channel", table_name="otp_challenges")
    op.drop_column("otp_challenges", "user_id")
    op.drop_column("otp_challenges", "target")
    op.drop_column("otp_challenges", "channel")
    op.drop_column("users", "email_verified_at")
