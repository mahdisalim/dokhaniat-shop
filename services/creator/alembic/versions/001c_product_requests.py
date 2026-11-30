from alembic import op
import sqlalchemy as sa

revision="001c_requests"
down_revision="001b_profile"
branch_labels=depends_on=None

def upgrade():
    op.create_table("creator_product_requests",sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("profile_id",sa.Integer,sa.ForeignKey("creator_profiles.id"),nullable=False),
        sa.Column("requester_kind",sa.String(16),nullable=False),sa.Column("name",sa.String(160),nullable=False),
        sa.Column("details",sa.Text,nullable=False),sa.Column("status",sa.String(16),nullable=False),
        sa.Column("product_id",sa.Integer),sa.Column("review_note",sa.Text,nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False))
    op.create_index("ix_creator_product_requests_profile_id","creator_product_requests",["profile_id"])

def downgrade():
    op.drop_table("creator_product_requests")
