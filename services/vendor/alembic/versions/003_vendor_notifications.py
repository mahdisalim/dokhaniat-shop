"""Step 2a.1: phone-first sellers — optional notification email (verified by code), per-type email
preferences, and an in-app notification inbox. Additive only; no data is changed.

Revision ID: 003_vendor_notifications
"""
from alembic import op
import sqlalchemy as sa

revision = "003_vendor_notifications"
down_revision = "002_onboarding_kyc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("vendor_profiles") as b:
        b.add_column(sa.Column("notify_email", sa.String(255), nullable=False, server_default=""))
        b.add_column(sa.Column("notify_email_verified_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("notify_email_code_hash", sa.String(128), nullable=False, server_default=""))
        b.add_column(sa.Column("notify_email_code_expires_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("notify_email_code_sent_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("notify_email_attempts", sa.Integer(), nullable=False, server_default="0"))
        b.add_column(sa.Column("notify_prefs_json", sa.Text(), nullable=False, server_default="{}"))
    op.create_table(
        "vendor_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String(64), nullable=False),
        sa.Column("group", sa.String(32), nullable=False, server_default=""),
        sa.Column("title_fa", sa.String(255), nullable=False, server_default=""),
        sa.Column("body_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("link", sa.String(255), nullable=False, server_default=""),
        sa.Column("dedupe_key", sa.String(160), nullable=False),
        sa.Column("channels", sa.String(64), nullable=False, server_default="in_app"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("profile_id", "dedupe_key", name="uq_vendor_notification_key"),
    )
    op.create_index("ix_vendor_notifications_profile_id", "vendor_notifications", ["profile_id"])
    op.create_index("ix_vendor_notifications_created_at", "vendor_notifications", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_vendor_notifications_created_at", "vendor_notifications")
    op.drop_index("ix_vendor_notifications_profile_id", "vendor_notifications")
    op.drop_table("vendor_notifications")
    with op.batch_alter_table("vendor_profiles") as b:
        for c in ("notify_prefs_json", "notify_email_attempts", "notify_email_code_sent_at", "notify_email_code_expires_at",
                  "notify_email_code_hash", "notify_email_verified_at", "notify_email"):
            b.drop_column(c)
