"""Draft files remain review-only and compatible with the article block model."""
import os
from pathlib import Path

import yaml
import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET", "test-secret")

from app.blog import clean_blocks
from app.config import settings
from app.db import Base, get_db
from app.main import app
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


def test_draft_import_via_admin_api_stays_private():
    root = Path(__file__).resolve().parents[3]
    drafts = yaml.safe_load((root / "docs/editorial/tobacco-health-drafts.yaml").read_text(encoding="utf-8"))["articles"]
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def database():
        db = session()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = database
    token = jwt.encode({"sub": "1", "role": "admin", "type": "access"}, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    try:
        with TestClient(app) as client:
            for draft in drafts:
                response = client.post("/admin/articles", headers={"Authorization": f"Bearer {token}"}, json=draft)
                assert response.status_code == 200, response.text
                article = response.json()
                assert article["status"] == "draft" and article["slug"] == draft["slug"]
                saved = client.get(f"/admin/articles/{article['id']}", headers={"Authorization": f"Bearer {token}"}).json()
                assert saved["meta_title_fa"] == draft["meta_title_fa"]
                assert any('<a href="https://' in str(block) for block in saved["blocks"])
                assert client.get(f"/articles/{draft['slug']}").status_code == 404
            assert not ({d["slug"] for d in drafts} & {item["slug"] for item in client.get("/articles").json()})
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        engine.dispose()
