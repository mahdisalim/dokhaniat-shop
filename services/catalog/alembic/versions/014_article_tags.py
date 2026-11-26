"""Normalize existing article tags (Persian ی/ک, ZWNJ, spaces, case-insensitive dedupe).

Revision ID: 014_article_tags
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "014_article_tags"
down_revision = "013_plan_content"
branch_labels = None
depends_on = None


def upgrade():
    from app.blog import normalize_tags
    conn = op.get_bind()
    for aid, raw in conn.execute(sa.text("SELECT id, tags_json FROM articles")).fetchall():
        try:
            tags = json.loads(raw or "[]")
        except Exception:  # noqa: BLE001
            tags = []
        new = json.dumps(normalize_tags(tags if isinstance(tags, list) else []), ensure_ascii=False)
        if new != (raw or "[]"):
            conn.execute(sa.text("UPDATE articles SET tags_json = :t WHERE id = :i"), {"t": new, "i": aid})


def downgrade():
    pass
