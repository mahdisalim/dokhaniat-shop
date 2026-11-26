"""Marketplace roles (Phase 0): legacy ``admin`` becomes ``super_admin``.

Roles after this revision: super_admin | vendor | content_creator | customer.
Services still accept ``admin`` in older JWTs as an alias (app/roles.py), so no session is revoked.

Revision ID: 005_marketplace_roles
"""
from alembic import op

revision = "005_marketplace_roles"
down_revision = "004_token_version"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE users SET role = 'super_admin' WHERE role = 'admin'")


def downgrade():
    # vendor / content_creator did not exist before; fold them back into customer.
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'super_admin'")
    op.execute("UPDATE users SET role = 'customer' WHERE role IN ('vendor', 'content_creator')")
