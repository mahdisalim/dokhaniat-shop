"""guest carts, saved packages, consultation requests"""
from alembic import op
import sqlalchemy as sa

revision = "003_guest_packages_consult"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "guest_carts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("guest_token", sa.String(36), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "guest_cart_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("guest_cart_id", sa.Integer(), sa.ForeignKey("guest_carts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("name_fa", sa.String(255), nullable=False),
        sa.Column("unit_price_toman", sa.BigInteger(), nullable=False),
        sa.Column("qty", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("guest_cart_id", "product_id", name="uq_guest_cart_product"),
    )
    op.create_index("ix_guest_cart_items_cart", "guest_cart_items", ["guest_cart_id"])
    op.create_table(
        "saved_packages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("share_code", sa.String(16), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("guest_token", sa.String(36), nullable=True),
        sa.Column("answers_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("packages_json", sa.Text(), server_default="[]", nullable=False),
        sa.Column("selected_tier", sa.String(16), server_default="standard", nullable=False),
        sa.Column("editable_items_json", sa.Text(), server_default="[]", nullable=False),
        sa.Column("total_toman", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_saved_packages_share", "saved_packages", ["share_code"])
    op.create_table(
        "consultation_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("guest_token", sa.String(36), nullable=True),
        sa.Column("contact_name", sa.String(128), server_default="", nullable=False),
        sa.Column("phone", sa.String(32), nullable=False),
        sa.Column("email", sa.String(255), server_default="", nullable=False),
        sa.Column("note_fa", sa.Text(), server_default="", nullable=False),
        sa.Column("package_snapshot_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("preferred_visit_jalali", sa.String(32), nullable=True),
        sa.Column("status", sa.String(24), server_default="new", nullable=False),
        sa.Column("converted_order_id", sa.Integer(), nullable=True),
        sa.Column("assigned_admin_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_consultations_status", "consultation_requests", ["status"])


def downgrade():
    op.drop_table("consultation_requests")
    op.drop_table("saved_packages")
    op.drop_table("guest_cart_items")
    op.drop_table("guest_carts")
