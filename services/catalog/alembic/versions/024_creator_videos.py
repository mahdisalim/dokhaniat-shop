from alembic import op
import sqlalchemy as sa

revision="024_creator_videos"
down_revision="023b_merge_creator_membership"
branch_labels=depends_on=None


def upgrade():
    op.create_table("product_videos",sa.Column("id",sa.Integer,primary_key=True,autoincrement=False),
        sa.Column("revision_id",sa.Integer,nullable=False),sa.Column("author_id",sa.Integer,sa.ForeignKey("authors.id"),nullable=False),
        sa.Column("title",sa.String(180),nullable=False),sa.Column("summary",sa.Text,nullable=False),
        sa.Column("kind",sa.String(16),nullable=False),*[sa.Column(k,sa.Integer,nullable=False) for k in ["duration_ms","width","height","views"]],
        sa.Column("active",sa.Boolean,nullable=False),sa.Column("published_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False))
    op.create_index("ix_product_videos_author_id","product_videos",["author_id"])
    op.create_table("video_placements",sa.Column("video_id",sa.Integer,sa.ForeignKey("product_videos.id",ondelete="CASCADE"),primary_key=True),
        sa.Column("target_type",sa.String(20),primary_key=True),sa.Column("target_id",sa.Integer,primary_key=True),
        sa.Column("role",sa.String(16),nullable=False),sa.Column("source",sa.String(20),nullable=False))
    op.create_table("video_views_daily",sa.Column("video_id",sa.Integer,sa.ForeignKey("product_videos.id",ondelete="CASCADE"),primary_key=True),
        sa.Column("day",sa.Date,primary_key=True),sa.Column("views",sa.Integer,nullable=False))
    op.create_index("ix_video_placements_target","video_placements",["target_type","target_id"])


def downgrade():
    op.drop_table("video_views_daily")
    op.drop_table("video_placements")
    op.drop_table("product_videos")
