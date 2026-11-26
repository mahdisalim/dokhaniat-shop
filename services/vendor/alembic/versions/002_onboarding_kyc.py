"""Phase 2a: onboarding / KYC (identity, store, licences, documents with files, payout account,
per-section review, audit log, selling gate).

Data: per the owner's decision (docs/architecture.md §13.7) there are no real vendors yet, so every
existing application goes back to the start of onboarding (status "draft"); their catalog vendors
are switched off by the vendor worker's reconcile step (catalog_status = "" means "not synced").
The platform vendor lives only in the catalog and is not affected.

Revision ID: 002_onboarding_kyc
"""
from alembic import op
import sqlalchemy as sa

revision = "002_onboarding_kyc"
down_revision = "001_init"
branch_labels = None
depends_on = None

_PROFILE_COLS = [
    ("entity_type", sa.String(16), "person"),
    ("first_name", sa.String(128), ""),
    ("last_name", sa.String(128), ""),
    ("national_id_enc", sa.Text(), ""),
    ("national_id_last4", sa.String(4), ""),
    ("company_name", sa.String(255), ""),
    ("company_national_id", sa.String(16), ""),
    ("company_reg_no", sa.String(32), ""),
    ("landline", sa.String(32), ""),
    ("logo_path", sa.String(255), ""),
    ("coverage_cities_json", sa.Text(), "[]"),
    ("shipping_note_fa", sa.Text(), ""),
    ("selling_blocked_reason", sa.String(32), ""),
    ("catalog_status", sa.String(16), ""),
]
_DOC_COLS = [
    ("file_path", sa.String(255), ""),
    ("mime", sa.String(64), ""),
    ("original_name", sa.String(255), ""),
    ("sha256", sa.String(64), ""),
    ("reject_reason", sa.Text(), ""),
]


def upgrade():
    for name, typ, default in _PROFILE_COLS:
        op.add_column("vendor_profiles", sa.Column(name, typ, nullable=False, server_default=default))
    op.add_column("vendor_profiles", sa.Column("logo_synced", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("vendor_profiles", sa.Column("review_round", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("vendor_profiles", sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.alter_column("vendor_profiles", "status", server_default="draft")

    op.create_table(
        "vendor_locations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default="warehouse"),
        sa.Column("title", sa.String(255), nullable=False, server_default=""),
        sa.Column("province", sa.String(128), nullable=False, server_default=""),
        sa.Column("city", sa.String(128), nullable=False, server_default=""),
        sa.Column("address", sa.Text(), nullable=False, server_default=""),
        sa.Column("postal_code", sa.String(16), nullable=False, server_default=""),
        sa.Column("phone", sa.String(32), nullable=False, server_default=""),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "vendor_licenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("number", sa.String(64), nullable=False, server_default=""),
        sa.Column("issuer", sa.String(255), nullable=False, server_default=""),
        sa.Column("issued_at", sa.Date(), nullable=True),
        sa.Column("expires_at", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="submitted"),
        sa.Column("reject_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminders_sent", sa.String(64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "vendor_payout_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("iban_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("iban_last4", sa.String(4), nullable=False, server_default=""),
        sa.Column("holder_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("bank_name", sa.String(128), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "vendor_review_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("vendor_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("section", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("decided_by", sa.Integer(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("profile_id", "section", name="uq_review_section"),
    )
    op.create_table(
        "vendor_audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), nullable=False, index=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.String(32), nullable=False, server_default=""),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity", sa.String(32), nullable=False, server_default=""),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("diff_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), index=True),
    )
    for name, typ, default in _DOC_COLS:
        op.add_column("vendor_documents", sa.Column(name, typ, nullable=False, server_default=default))
    op.add_column("vendor_documents", sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("vendor_documents", sa.Column("license_id", sa.Integer(),
                                                sa.ForeignKey("vendor_licenses.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_vendor_documents_license_id", "vendor_documents", ["license_id"])
    op.add_column("vendor_documents", sa.Column("reviewed_by", sa.Integer(), nullable=True))
    op.add_column("vendor_documents", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))

    # Owner decision: demo data only -> everyone restarts onboarding; old metadata-only documents
    # (no file) can never satisfy a licence and are marked rejected with a clear reason.
    op.execute("UPDATE vendor_profiles SET status = 'draft', catalog_status = '', approved_at = NULL")
    op.execute("UPDATE vendor_documents SET status = 'rejected', "
               "reject_reason = 'مدرک بدون فایل (فاز ۱)؛ لطفاً فایل را بارگذاری کنید' WHERE file_path = ''")
    op.execute(
        "INSERT INTO vendor_audit_log (profile_id, actor_role, action, entity, diff_json) "
        "SELECT id, 'system', 'migrated_to_onboarding', 'profile', '{\"to\": \"draft\"}' FROM vendor_profiles"
    )


def downgrade():
    op.drop_index("ix_vendor_documents_license_id", table_name="vendor_documents")
    for col in ("reviewed_at", "reviewed_by", "license_id", "size_bytes") + tuple(c[0] for c in _DOC_COLS):
        op.drop_column("vendor_documents", col)
    for t in ("vendor_audit_log", "vendor_review_items", "vendor_payout_accounts", "vendor_licenses", "vendor_locations"):
        op.drop_table(t)
    for col in ("submitted_at", "review_round", "logo_synced") + tuple(c[0] for c in _PROFILE_COLS):
        op.drop_column("vendor_profiles", col)
    op.alter_column("vendor_profiles", "status", server_default="pending")
    op.execute("UPDATE vendor_profiles SET status = 'pending' WHERE status NOT IN ('approved', 'suspended', 'rejected')")
