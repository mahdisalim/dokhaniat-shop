"""Join independently deployed rating-membership and creator-article migrations."""
revision="023b_merge_creator_membership"
down_revision=("022b_vendor_membership","023_creator_articles")
branch_labels=depends_on=None

def upgrade():
    pass

def downgrade():
    pass
