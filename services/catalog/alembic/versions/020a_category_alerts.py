"""One pending restock subscription per category and contact."""
from alembic import op
import sqlalchemy as sa

revision = "020a_category_alerts"
down_revision = "020_platform_store"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "category_stock_alerts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("category_id", sa.Integer, sa.ForeignKey("categories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact", sa.String(254), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.UniqueConstraint("category_id", "contact", name="uq_category_stock_contact"),
    )
    op.create_index("ix_category_stock_contact", "category_stock_alerts", ["contact"])


def downgrade():
    op.drop_table("category_stock_alerts")
