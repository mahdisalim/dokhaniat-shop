from alembic import op
import sqlalchemy as sa

revision="025_creator_placements"
down_revision="024_creator_videos"
branch_labels=depends_on=None

def upgrade():
    op.create_table("creator_placement_notices",sa.Column("video_id",sa.Integer,primary_key=True),sa.Column("product_id",sa.Integer,primary_key=True))

def downgrade():
    op.drop_table("creator_placement_notices")
