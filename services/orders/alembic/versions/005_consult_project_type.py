"""Round 6: consultation project type, source section and per-type details"""
from alembic import op
import sqlalchemy as sa

revision = "005_consult_project_type"
down_revision = "004_order_history_audit"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("consultation_requests", sa.Column("project_type", sa.String(32), server_default="general", nullable=False))
    op.add_column("consultation_requests", sa.Column("section_slug", sa.String(128), server_default="", nullable=False))
    op.add_column("consultation_requests", sa.Column("details_json", sa.Text(), server_default="{}", nullable=False))
    # Existing builder leads (package snapshot attached) are smart-home requests
    op.execute(
        "UPDATE consultation_requests SET project_type = 'smart_home' "
        "WHERE package_snapshot_json IS NOT NULL AND package_snapshot_json NOT IN ('', '{}')"
    )
    op.create_index("ix_consultation_requests_project_type", "consultation_requests", ["project_type"])


def downgrade():
    op.drop_index("ix_consultation_requests_project_type", table_name="consultation_requests")
    op.drop_column("consultation_requests", "details_json")
    op.drop_column("consultation_requests", "section_slug")
    op.drop_column("consultation_requests", "project_type")
