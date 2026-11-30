from alembic import op
import sqlalchemy as sa

revision="022b_vendor_membership"
down_revision="022a_category_rating"
branch_labels=depends_on=None

def upgrade():
    op.create_table("vendor_memberships",sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("vendor_id",sa.Integer,sa.ForeignKey("vendors.id"),nullable=False),
        sa.Column("user_id",sa.Integer,nullable=False),sa.Column("recorded_by",sa.Integer,nullable=False),
        sa.Column("valid_from",sa.DateTime(timezone=True),nullable=False),
        sa.Column("valid_until",sa.DateTime(timezone=True)),sa.Column("evidence",sa.String(240),nullable=False))
    for k in ("vendor_id","user_id"): op.create_index("ix_vendor_memberships_"+k,"vendor_memberships",[k])

def downgrade():
    op.drop_table("vendor_memberships")
