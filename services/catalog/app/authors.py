"""Blog / guide authors (minimal): display name + avatar (preset key or uploaded image).

Avatar presets are keys, not URLs: each storefront theme ships its own artwork at
``/images/avatars/<key>.svg`` so a re-skin never needs a data change. ``default`` is the brand avatar.
Phase 4 (content_creator role) plugs in through ``Author.user_id`` / ``kind`` / ``slug`` / ``bio_fa``.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Author
from app.security import require_admin

router = APIRouter(tags=["authors"])

AVATAR_PRESETS = ("default", "hookah", "cigar", "pipe", "leaf", "ember")
AUTHOR_KINDS = ("team", "person")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MEDIA_RE = re.compile(r"^/media/[\w./-]+\.(?:webp|png|jpe?g)$")


def avatar_url(a: Author | None) -> str:
    """Theme-relative URL the storefront renders (uploaded image first, then preset, then default)."""
    if a and a.avatar_path:
        return a.avatar_path
    key = a.avatar_preset if a and a.avatar_preset in AVATAR_PRESETS else "default"
    return f"/images/avatars/{key}.svg"


def author_out(a: Author, *, admin: bool = False) -> dict:
    d = {"id": a.id, "slug": a.slug, "name_fa": a.display_name_fa, "kind": a.kind, "bio_fa": a.bio_fa or "",
         "avatar_preset": a.avatar_preset, "avatar_path": a.avatar_path, "avatar_url": avatar_url(a)}
    if admin:
        d.update({"user_id": a.user_id, "is_active": a.is_active})
    return d


def byline(a: Author | None, author_fa: str) -> dict:
    """Public author block for an article: the linked profile, else the free-text name + default avatar."""
    if a and a.is_active:
        return author_out(a)
    return {"id": None, "slug": None, "name_fa": author_fa or "", "kind": "team", "bio_fa": "",
            "avatar_preset": "default", "avatar_path": None, "avatar_url": avatar_url(None)}


class AuthorIn(BaseModel):
    slug: str = Field(min_length=2, max_length=64)
    display_name_fa: str = Field(min_length=2, max_length=128)
    bio_fa: str = Field(default="", max_length=2000)
    kind: str = "person"
    avatar_preset: str = "default"
    avatar_path: str | None = None
    user_id: int | None = None
    is_active: bool = True


def _apply(a: Author, body: AuthorIn) -> None:
    slug = body.slug.strip().lower()
    if not SLUG_RE.match(slug):
        raise HTTPException(422, "اسلاگ فقط حروف انگلیسی کوچک، عدد و خط تیره")
    if body.kind not in AUTHOR_KINDS:
        raise HTTPException(422, "نوع نویسنده نامعتبر است")
    if body.avatar_preset not in AVATAR_PRESETS:
        raise HTTPException(422, "آواتار انتخابی نامعتبر است")
    path = (body.avatar_path or "").strip() or None
    if path and (not MEDIA_RE.match(path) or ".." in path):
        raise HTTPException(422, "تصویر آواتار باید از بارگذاری رسانه باشد")
    a.slug, a.display_name_fa = slug, body.display_name_fa.strip()
    a.bio_fa, a.kind, a.avatar_preset, a.avatar_path = (body.bio_fa or "").strip(), body.kind, body.avatar_preset, path
    a.user_id, a.is_active = body.user_id, body.is_active


@router.get("/admin/authors")
def admin_authors(db: Session = Depends(get_db), _: dict = Depends(require_admin)):
    return {"presets": list(AVATAR_PRESETS), "kinds": list(AUTHOR_KINDS),
            "items": [author_out(a, admin=True) for a in db.query(Author).order_by(Author.display_name_fa, Author.id)]}


@router.post("/admin/authors")
def admin_create_author(body: AuthorIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    from app.plan import _audit
    if db.query(Author).filter(Author.slug == body.slug.strip().lower()).first():
        raise HTTPException(409, "این اسلاگ قبلاً استفاده شده است")
    a = Author()
    _apply(a, body)
    db.add(a)
    db.flush()
    _audit(db, admin, "create", "author", a.id, {"slug": a.slug}, request)
    db.commit()
    db.refresh(a)
    return author_out(a, admin=True)


@router.patch("/admin/authors/{author_id}")
def admin_patch_author(author_id: int, body: AuthorIn, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    from app.plan import _audit
    a = db.get(Author, author_id)
    if not a:
        raise HTTPException(404, "نویسنده پیدا نشد")
    other = db.query(Author).filter(Author.slug == body.slug.strip().lower(), Author.id != author_id).first()
    if other:
        raise HTTPException(409, "این اسلاگ قبلاً استفاده شده است")
    _apply(a, body)
    _audit(db, admin, "update", "author", a.id, {"slug": a.slug, "avatar_preset": a.avatar_preset, "has_upload": bool(a.avatar_path)}, request)
    db.commit()
    db.refresh(a)
    return author_out(a, admin=True)
