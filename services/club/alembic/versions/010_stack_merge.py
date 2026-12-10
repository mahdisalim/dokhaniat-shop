"""Join vendor-growth and affiliate migration branches."""
from alembic import op

revision = "010_stack_merge"
down_revision = ("008_vendor_growth", "009_affiliate_adjustments")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
