"""Scope affiliate users and points balances by the identity realm."""
from alembic import op
import sqlalchemy as sa

revision = "014_typed_affiliate_accounts"
down_revision = "013_referral_qualification"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("club_accounts", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))
    op.add_column("club_ledger", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))
    op.add_column("club_batches", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))
    op.add_column("aff_partners", sa.Column("user_realm", sa.String(16), nullable=False, server_default="customer"))

    # Existing creator affiliate records are unambiguous. Orders, points and accounts
    # without such a link remain in the customer realm; no account rows are deleted.
    op.execute("UPDATE aff_partners SET user_realm = 'creator' WHERE kind IN ('creator', 'publisher')")
    op.drop_constraint("club_accounts_pkey", "club_accounts", type_="primary")
    op.create_primary_key("pk_club_accounts", "club_accounts", ["user_realm", "user_id"])

    op.drop_constraint("uq_club_ledger_ref", "club_ledger", type_="unique")
    op.create_unique_constraint("uq_club_ledger_ref", "club_ledger",
                                ["user_realm", "kind", "ref_type", "ref_id"])
    op.drop_constraint("aff_partners_user_id_key", "aff_partners", type_="unique")
    op.drop_index("ix_aff_partners_user_id", table_name="aff_partners")
    op.create_index("ix_aff_partners_user_id", "aff_partners", ["user_id"])
    op.create_unique_constraint("uq_aff_partners_realm_user", "aff_partners", ["user_realm", "user_id"])

    op.create_index("ix_club_ledger_user_realm", "club_ledger", ["user_realm"])
    op.create_index("ix_club_batches_user_realm", "club_batches", ["user_realm"])
    op.create_index("ix_aff_partners_user_realm", "aff_partners", ["user_realm"])

    # Point payouts can be traced through their payout and partner rows, even when
    # customer and creator numeric ids overlap. Preserve each balance in its own realm.
    op.execute("""
        UPDATE club_batches AS b SET user_realm = 'creator'
        WHERE EXISTS (
            SELECT 1 FROM club_ledger l
            JOIN aff_payouts p ON l.ref_type = 'affiliate_payout' AND l.ref_id = p.id
            JOIN aff_payout_items pi ON pi.payout_id = p.id
            JOIN aff_commissions c ON c.id = pi.commission_id
            JOIN aff_partners ap ON ap.id = c.partner_id AND ap.user_realm = 'creator'
            WHERE l.batch_id = b.id AND l.kind = 'affiliate' AND l.user_id = ap.user_id
        )
    """)
    op.execute("""
        UPDATE club_ledger AS l SET user_realm = 'creator'
        WHERE l.kind = 'affiliate' AND l.ref_type = 'affiliate_payout' AND EXISTS (
            SELECT 1 FROM aff_payouts p
            JOIN aff_payout_items pi ON pi.payout_id = p.id
            JOIN aff_commissions c ON c.id = pi.commission_id
            JOIN aff_partners ap ON ap.id = c.partner_id AND ap.user_realm = 'creator'
            WHERE p.id = l.ref_id AND l.user_id = ap.user_id
        )
    """)
    op.execute("""
        INSERT INTO club_accounts (user_realm, user_id, balance_cache, created_at)
        SELECT 'creator', b.user_id,
               COALESCE(SUM(CASE WHEN b.status = 'available' AND b.points_left > 0 THEN b.points_left ELSE 0 END), 0),
               NOW()
        FROM club_batches b
        WHERE b.user_realm = 'creator'
        GROUP BY b.user_id
        ON CONFLICT (user_realm, user_id) DO NOTHING
    """)
    op.execute("""
        UPDATE club_accounts a SET balance_cache = COALESCE((
            SELECT SUM(b.points_left) FROM club_batches b
            WHERE b.user_realm = a.user_realm AND b.user_id = a.user_id
              AND b.status = 'available' AND b.points_left > 0
              AND (b.expires_at IS NULL OR b.expires_at > NOW())
        ), 0)
    """)


def downgrade():
    bind = op.get_bind()
    account_overlap = bind.execute(sa.text("""
        SELECT 1 FROM club_accounts a JOIN club_accounts b ON a.user_id = b.user_id
        WHERE a.user_realm <> b.user_realm LIMIT 1
    """)).first()
    partner_overlap = bind.execute(sa.text("""
        SELECT 1 FROM aff_partners a JOIN aff_partners b ON a.user_id = b.user_id
        WHERE a.user_realm <> b.user_realm LIMIT 1
    """)).first()
    if account_overlap or partner_overlap:
        raise RuntimeError("Cannot downgrade typed realm rows while same numeric ids exist in multiple realms")
    op.drop_index("ix_aff_partners_user_realm", table_name="aff_partners")
    op.drop_index("ix_club_batches_user_realm", table_name="club_batches")
    op.drop_index("ix_club_ledger_user_realm", table_name="club_ledger")
    op.drop_constraint("uq_aff_partners_realm_user", "aff_partners", type_="unique")
    op.create_unique_constraint("aff_partners_user_id_key", "aff_partners", ["user_id"])
    op.drop_index("ix_aff_partners_user_id", table_name="aff_partners")
    op.create_index("ix_aff_partners_user_id", "aff_partners", ["user_id"], unique=True)
    op.drop_constraint("uq_club_ledger_ref", "club_ledger", type_="unique")
    op.create_unique_constraint("uq_club_ledger_ref", "club_ledger", ["kind", "ref_type", "ref_id"])
    op.drop_constraint("pk_club_accounts", "club_accounts", type_="primary")
    op.create_primary_key("club_accounts_pkey", "club_accounts", ["user_id"])
    op.drop_column("aff_partners", "user_realm")
    op.drop_column("club_batches", "user_realm")
    op.drop_column("club_ledger", "user_realm")
    op.drop_column("club_accounts", "user_realm")
