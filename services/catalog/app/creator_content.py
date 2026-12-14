import json
import os
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.blog import clean_blocks, reading_minutes
from app.db import get_db
from app.models import Article, ArticleProduct, Author, Product


def enabled():
    if os.getenv("FEATURE_CREATORS", "").lower() not in {"on", "1", "true"}:
        raise HTTPException(404)


router = APIRouter(dependencies=[Depends(enabled)])


class Byline(BaseModel):
    slug: str
    display_name: str
    bio: str
    active: bool


class Submission(BaseModel):
    user_id: int
    title: str
    excerpt: str
    blocks: list[dict]
    published: bool


@router.put("/internal/creator-authors/{user_id}")
def sync_author(user_id: int, body: Byline, db: Session = Depends(get_db)):
    author = db.scalar(
        select(Author)
        .where(Author.kind == "creator", Author.user_realm == "creator", Author.user_id == user_id)
        .with_for_update()
    )
    collision = db.scalar(select(Author).where(Author.slug == body.slug))
    if collision and collision != author:
        raise HTTPException(409)
    if not author:
        author = Author(user_id=user_id, user_realm="creator", kind="creator")
        db.add(author)
    author.slug, author.display_name_fa, author.bio_fa = (
        body.slug,
        body.display_name,
        body.bio,
    )
    author.is_active = body.active
    db.flush()
    old, new = (
        ("creator_hidden", "published")
        if body.active
        else ("published", "creator_hidden")
    )
    db.execute(
        update(Article)
        .where(
            Article.author_id == author.id,
            Article.source == "creator",
            Article.status == old,
        )
        .values(status=new)
    )
    db.commit()
    return {"id": author.id}


@router.put("/internal/creator-articles/{ref}")
def sync_article(ref: int, body: Submission, db: Session = Depends(get_db)):
    author = db.scalar(
        select(Author)
        .where(Author.kind == "creator", Author.user_realm == "creator", Author.user_id == body.user_id)
        .with_for_update()
    )
    if not author or (body.published and not author.is_active):
        raise HTTPException(409)
    row = db.scalar(select(Article).where(Article.creator_ref == ref).with_for_update())
    if row and row.author_id != author.id:
        raise HTTPException(409)
    if not row:
        row = Article(
            slug=f"creator-article-{ref}",
            source="creator",
            creator_ref=ref,
            author_id=author.id,
        )
        db.add(row)
    blocks = clean_blocks(body.blocks)
    if not blocks:
        raise HTTPException(422)
    row.status = "published" if body.published else "draft"
    row.title_fa, row.excerpt_fa, row.author_fa = (
        body.title,
        body.excerpt,
        author.display_name_fa,
    )
    row.blocks_json = json.dumps(blocks, ensure_ascii=False)
    row.reading_minutes = reading_minutes(blocks)
    row.published_at = row.published_at or datetime.now(timezone.utc)
    db.flush()
    from app.creator_videos import article_placements

    article_placements(db, row)
    db.execute(delete(ArticleProduct).where(ArticleProduct.article_id == row.id))
    ids = {b["product_id"] for b in blocks if b["type"] == "product"}
    for pid in db.scalars(
        select(Product.id).where(Product.id.in_(ids), Product.deleted_at.is_(None))
    ):
        db.add(ArticleProduct(article_id=row.id, product_id=pid))
    db.commit()
    return {"id": row.id}


@router.get("/creators/{slug}")
def public_creator(slug: str, db: Session = Depends(get_db)):
    author = db.scalar(
        select(Author).where(
            Author.slug == slug, Author.kind == "creator", Author.is_active.is_(True)
        )
    )
    if not author:
        raise HTTPException(404)
    rows = db.scalars(
        select(Article)
        .where(
            Article.author_id == author.id,
            Article.status == "published",
            Article.source == "creator",
        )
        .order_by(Article.published_at.desc())
    )
    from app.creator_videos import for_target

    return {
        "videos": for_target(db, "creator_profile", author.id),
        "id": author.id,
        "name": author.display_name_fa,
        "avatar": author.avatar_path,
        "bio": author.bio_fa,
        "articles": [{"slug": a.slug, "title": a.title_fa} for a in rows],
    }


@router.put("/internal/creator-authors/{user_id}/avatar")
async def sync_avatar(user_id: int, file: UploadFile, db: Session = Depends(get_db)):
    import secrets
    from app.media import save_upload, unlink_media

    author = db.scalar(
        select(Author)
        .where(Author.kind == "creator", Author.user_realm == "creator", Author.user_id == user_id)
        .with_for_update()
    )
    if not author:
        raise HTTPException(404)
    previous = author.avatar_path
    author.avatar_path = await save_upload(file, "creator-" + secrets.token_hex(12))
    db.commit()
    if previous:
        unlink_media(previous)
    return {"ok": True}
