from alembic import op
import sqlalchemy as sa

revision="001b_profile"
down_revision="001"
branch_labels=depends_on=None

def upgrade():
    op.add_column("creator_profiles",sa.Column("background",sa.Text,nullable=False,server_default=""))
    op.add_column("creator_profiles",sa.Column("avatar_key",sa.String(128),nullable=True))

def downgrade():
    op.drop_column("creator_profiles","avatar_key")
    op.drop_column("creator_profiles","background")
