"""Draft files remain review-only and compatible with the article block model."""
import os
from pathlib import Path

import yaml

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from app.blog import clean_blocks
from app.plan import ArticleIn


def test_review_drafts_have_unique_slugs_and_supported_content():
    root = Path(__file__).resolve().parents[3]
    drafts = yaml.safe_load((root / "docs/editorial/tobacco-health-drafts.yaml").read_text(encoding="utf-8"))["articles"]
    seed = yaml.safe_load((root / "services/catalog/content/verticals/tobacco/articles.yaml").read_text(encoding="utf-8"))["articles"]
    assert len(drafts) == 3
    assert len({item["slug"] for item in drafts}) == len(drafts)
    assert not {item["slug"] for item in drafts} & {item["slug"] for item in seed}
    for item in drafts:
        article = ArticleIn.model_validate(item)
        assert article.status == "draft" and article.meta_title_fa and article.meta_description_fa
        blocks = clean_blocks(article.blocks)
        assert len(blocks) == len(article.blocks)
        assert any('<a href="https://' in str(block) for block in blocks)
