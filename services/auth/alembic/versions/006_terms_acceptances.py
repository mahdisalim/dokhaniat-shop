"""Record versioned signup terms acceptance.

Revision ID: 006_terms_acceptances
Revises: 005_marketplace_roles
"""
from alembic import op
import sqlalchemy as sa

revision = "006_terms_acceptances"
down_revision = "005_marketplace_roles"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "terms_acceptances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("persona", sa.String(length=16), nullable=False),
        sa.Column("terms_version", sa.String(length=64), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_terms_acceptances_user_id", "terms_acceptances", ["user_id"])


def downgrade():
    op.drop_index("ix_terms_acceptances_user_id", table_name="terms_acceptances")
    op.drop_table("terms_acceptances")
