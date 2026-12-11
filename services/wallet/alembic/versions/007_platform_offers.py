"""Add manually priced platform offers and wallet purchases."""
import os
import re

from alembic import op
import sqlalchemy as sa


revision = "007_platform_offers"
down_revision = "006_order_wallet_refunds"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_offers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("title_fa", sa.String(length=180), nullable=False),
        sa.Column("description_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("holder_types", sa.JSON(), nullable=False),
        sa.Column("price_toman", sa.BigInteger(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("per_holder_limit", sa.Integer(), nullable=True),
        sa.Column("fulfillment_type", sa.String(length=32), nullable=False, server_default="manual"),
        sa.Column("fulfillment_config_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("price_toman > 0", name="ck_platform_offer_price_positive"),
        sa.CheckConstraint("capacity IS NULL OR capacity > 0", name="ck_platform_offer_capacity_positive"),
        sa.CheckConstraint("per_holder_limit IS NULL OR per_holder_limit > 0", name="ck_platform_offer_holder_limit_positive"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_platform_offer_window_valid"),
        sa.CheckConstraint(
            "fulfillment_type IN ('manual','club_vendor_plan','club_subscription','featured_placement','event_ticket','ad_package')",
            name="ck_platform_offer_fulfillment_type",
        ),
        sa.UniqueConstraint("code", name="uq_platform_offer_code"),
    )
    op.create_index("ix_platform_offers_active_window", "platform_offers", ["active", "starts_at", "ends_at"])

    op.create_table(
        "offer_purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offer_id", sa.Integer(), sa.ForeignKey("platform_offers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("holder_type", sa.String(length=24), nullable=False),
        sa.Column("holder_id", sa.String(length=128), nullable=False),
        sa.Column("price_toman_snapshot", sa.BigInteger(), nullable=False),
        sa.Column("hold_id", sa.Integer(), sa.ForeignKey("wallet_holds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("txn_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("refund_txn_id", sa.Integer(), sa.ForeignKey("wallet_transactions.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="held"),
        sa.Column("fulfillment_ref", sa.String(length=160), nullable=True),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("decision_note_fa", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("holder_type IN ('customer','vendor','creator')", name="ck_offer_purchase_holder_type"),
        sa.CheckConstraint("price_toman_snapshot > 0", name="ck_offer_purchase_price_positive"),
        sa.CheckConstraint("status IN ('held','paid','fulfilling','fulfilled','rejected','refunded')",
                           name="ck_offer_purchase_status"),
        sa.UniqueConstraint("hold_id", name="uq_offer_purchase_hold"),
        sa.UniqueConstraint("holder_type", "holder_id", "idempotency_key", name="uq_offer_purchase_idempotency"),
    )
    op.create_index("ix_offer_purchases_offer_status", "offer_purchases", ["offer_id", "status"])
    op.create_index("ix_offer_purchases_holder_created", "offer_purchases", ["holder_type", "holder_id", "created_at"])
    op.create_index("ix_offer_purchases_status_created", "offer_purchases", ["status", "created_at"])

    op.create_table(
        "offer_purchase_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("purchase_id", sa.Integer(), sa.ForeignKey("offer_purchases.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("action IN ('start','fulfill','reject')", name="ck_offer_purchase_decision_action"),
        sa.UniqueConstraint("purchase_id", "idempotency_key", name="uq_offer_purchase_decision_idempotency"),
    )
    op.create_index("ix_offer_purchase_decisions_purchase_created", "offer_purchase_decisions", ["purchase_id", "created_at"])

    if op.get_bind().dialect.name == "postgresql":
        runtime_user = os.getenv("WALLET_RUNTIME_USER", "wallet_app")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", runtime_user):
            raise RuntimeError("WALLET_RUNTIME_USER must be a simple PostgreSQL role name")
        exists = op.get_bind().execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": runtime_user}
        ).scalar()
        if exists:
            role = f'"{runtime_user}"'
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON platform_offers, offer_purchases TO {role}")
            op.execute(f"GRANT SELECT, INSERT ON offer_purchase_decisions TO {role}")
            op.execute(
                'GRANT USAGE ON SEQUENCE "platform_offers_id_seq", "offer_purchases_id_seq", '
                f'"offer_purchase_decisions_id_seq" TO {role}'
            )


def downgrade() -> None:
    bind = op.get_bind()
    tables = ("offer_purchase_decisions", "offer_purchases", "platform_offers")
    nonempty = [name for name in tables if bind.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {name})")).scalar()]
    if nonempty:
        raise RuntimeError(
            "Cannot downgrade 007_platform_offers while offer data exists; "
            "export or remove platform offers and purchases before retrying."
        )
    op.drop_index("ix_offer_purchase_decisions_purchase_created", table_name="offer_purchase_decisions")
    op.drop_table("offer_purchase_decisions")
    op.drop_index("ix_offer_purchases_status_created", table_name="offer_purchases")
    op.drop_index("ix_offer_purchases_holder_created", table_name="offer_purchases")
    op.drop_index("ix_offer_purchases_offer_status", table_name="offer_purchases")
    op.drop_table("offer_purchases")
    op.drop_index("ix_platform_offers_active_window", table_name="platform_offers")
    op.drop_table("platform_offers")
