"""Store buyer business profiles and per-seller wholesale access."""
from alembic import op
import sqlalchemy as sa

revision = "018_wholesale"
down_revision = "017_settlement_feed"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "b2b_profiles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, unique=True, nullable=False),
        sa.Column("business_name", sa.String(160), nullable=False),
        sa.Column("business_type", sa.String(64), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("address", sa.String(500), nullable=False),
        sa.Column("entity_type", sa.String(16), nullable=False),
        sa.Column("company_name", sa.String(160)),
        sa.Column("national_id_enc", sa.Text),
        sa.Column("national_id_last4", sa.String(4)),
        sa.Column("registration_no", sa.String(64)),
        sa.Column("economic_code", sa.String(64)),
        sa.Column("license_type", sa.String(64)),
        sa.Column("license_no", sa.String(64)),
        sa.Column("license_issuer", sa.String(160)),
        sa.Column("license_expires_at", sa.Date),
        sa.Column("province", sa.String(100)),
        sa.Column("postal_code", sa.String(20)),
        sa.Column("landline", sa.String(32)),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("blocked_by_admin", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("blocked_reason", sa.String(500)),
        sa.Column("profile_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("reminder_sent_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "b2b_documents",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("profile_id", sa.Integer, sa.ForeignKey("b2b_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("file_name_random", sa.String(64), nullable=False),
        sa.Column("mime", sa.String(32), nullable=False),
        sa.Column("size", sa.BigInteger, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "wholesale_access",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("profile_id", sa.Integer, sa.ForeignKey("b2b_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vendor_id", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("buyer_note", sa.String(200)),
        sa.Column("reason", sa.String(500)),
        sa.Column("decided_by_user_id", sa.Integer),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("suspended_at", sa.DateTime(timezone=True)),
        sa.Column("profile_version_at_decision", sa.Integer),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("profile_id", "vendor_id", name="uq_wholesale_access_profile_vendor"),
        sa.CheckConstraint("status IN ('requested','approved','rejected','suspended','withdrawn')",
                           name="ck_wholesale_access_status"),
    )
    op.create_index("ix_wholesale_access_vendor_status", "wholesale_access", ["vendor_id", "status"])
    op.create_table(
        "wholesale_access_history",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("access_id", sa.Integer, sa.ForeignKey("wholesale_access.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("from_status", sa.String(16)),
        sa.Column("to_status", sa.String(16), nullable=False),
        sa.Column("actor_role", sa.String(16), nullable=False),
        sa.Column("actor_id", sa.Integer, nullable=False),
        sa.Column("reason", sa.String(500)),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "b2b_audit_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("profile_id", sa.Integer, sa.ForeignKey("b2b_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("actor_id", sa.Integer, nullable=False),
        sa.Column("actor_role", sa.String(16), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("diff_json_redacted", sa.Text, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    # Preserve business and audit data if rollback is attempted after the feature has been used.
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM b2b_profiles)")).scalar():
        raise RuntimeError("Cannot downgrade 018_wholesale while business profiles exist")
    for table in ("b2b_audit_log", "wholesale_access_history", "wholesale_access", "b2b_documents", "b2b_profiles"):
        op.drop_table(table)
