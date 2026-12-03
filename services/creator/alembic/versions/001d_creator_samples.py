from alembic import op
import sqlalchemy as sa

revision="001d_samples"
down_revision="001c_requests"
branch_labels=depends_on=None

def upgrade():
    op.create_table("creator_samples",sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("profile_id",sa.Integer,sa.ForeignKey("creator_profiles.id"),nullable=False,unique=True),
        sa.Column("storage_key",sa.String(128),nullable=False),sa.Column("mime",sa.String(64),nullable=False))

def downgrade():
    op.drop_table("creator_samples")
