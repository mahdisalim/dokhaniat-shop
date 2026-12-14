import os
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.creator_content import enabled
from app.db import get_db
from app.models import Article, Author, Product, ProductVideo, VideoPlacement
from app.blog import clean_blocks

router = APIRouter(dependencies=[Depends(enabled)])


class Projection(BaseModel):
    user_id: int
    revision_id: int
    title: str
    summary: str
    kind: str
    duration_ms: int
    width: int
    height: int
    primary_product_id: int
    tagged: list[int]


def card(v):
    base = os.getenv("MEDIA_PUBLIC_BASE_URL", "/media/creator").rstrip("/")
    path = f"{base}/{v.id}/{v.revision_id}"
    return {
        "id": v.id,
        "revision_id": v.revision_id,
        "title": v.title,
        "summary": v.summary,
        "kind": v.kind,
        "duration_ms": v.duration_ms,
        "width": v.width,
        "height": v.height,
        "views": v.views,
        "published_at": v.published_at,
        "cover": path + "/poster",
        "src": path + "/720p",
    }


def place(db, vid, target, ident, role, source):
    db.add(
        VideoPlacement(
            video_id=vid, target_type=target, target_id=ident, role=role, source=source
        )
    )


def article_placements(db, article):
    db.execute(
        delete(VideoPlacement).where(
            VideoPlacement.target_type == "article",
            VideoPlacement.target_id == article.id,
        )
    )
    if article.status != "published":
        return
    ids = {
        b["video_id"] for b in clean_blocks(article.blocks_json) if b["type"] == "video"
    }
    for vid in db.scalars(
        select(ProductVideo.id).where(
            ProductVideo.id.in_(ids), ProductVideo.active.is_(True)
        )
    ):
        place(db, vid, "article", article.id, "embedded", "article_block")


def targets(db, vid):
    result = []
    for p in db.scalars(select(VideoPlacement).where(VideoPlacement.video_id == vid)):
        item = {
            "target_type": p.target_type,
            "target_id": p.target_id,
            "role": p.role,
            "source": p.source,
        }
        if p.target_type == "product":
            row = db.get(Product, p.target_id)
            if not row or row.deleted_at or not row.is_active:
                item.update(deleted=True, title="حذف شد", href=None)
            else:
                item.update(title=row.name_fa, href=f"/product/{row.id}")
        elif p.target_type == "article":
            row = db.get(Article, p.target_id)
            if not row or row.status != "published":
                continue
            item.update(title=row.title_fa, href="/guides/" + row.slug)
        else:
            row = db.get(Author, p.target_id)
            item.update(title=row.display_name_fa, href="/creators/" + row.slug)
        result.append(item)
    return result


@router.put("/internal/videos/{vid}")
def sync(vid: int, body: Projection, db: Session = Depends(get_db)):
    author = db.scalar(
        select(Author)
        .where(
            Author.kind == "creator",
            Author.user_realm == "creator", Author.user_id == body.user_id,
            Author.is_active.is_(True),
        )
        .with_for_update()
    )
    if not author:
        raise HTTPException(409)
    row = db.get(ProductVideo, vid, with_for_update=True)
    if row and row.author_id != author.id:
        raise HTTPException(409)
    if not row:
        row = ProductVideo(id=vid, author_id=author.id)
        db.add(row)
    for key, value in body.model_dump(
        exclude={"user_id", "primary_product_id", "tagged"}
    ).items():
        setattr(row, key, value)
    row.active = True
    db.flush()
    db.execute(
        delete(VideoPlacement).where(
            VideoPlacement.video_id == vid, VideoPlacement.target_type != "article"
        )
    )
    for pid in {body.primary_product_id, *body.tagged}:
        prod = db.get(Product, pid)
        if not prod or prod.deleted_at or not prod.is_active:
            raise HTTPException(422, "کالا در دسترس نیست")
        place(
            db,
            vid,
            "product",
            pid,
            "primary" if pid == body.primary_product_id else "tagged",
            "creator",
        )
    place(db, vid, "creator_profile", author.id, "profile", "auto_profile")
    sync_embeds(db, vid)
    db.commit()
    return card(row)


@router.delete("/internal/videos/{vid}")
def hide(vid: int, db: Session = Depends(get_db)):
    v = db.get(ProductVideo, vid, with_for_update=True)
    if v:
        v.active = False
        db.execute(delete(VideoPlacement).where(VideoPlacement.video_id == vid))
        db.commit()
    return {"ok": True}


@router.get("/internal/creator-video-views/{user_id}")
def creator_views(user_id: int, db: Session = Depends(get_db)):
    return dict(
        db.execute(
            select(ProductVideo.id, ProductVideo.views)
            .join(Author)
            .where(Author.kind == "creator", Author.user_realm == "creator", Author.user_id == user_id)
        ).all()
    )


@router.get("/internal/videos/{vid}/placements")
def placements(vid: int, db: Session = Depends(get_db)):
    return targets(db, vid)


def public_query():
    return (
        select(ProductVideo)
        .join(Author)
        .where(ProductVideo.active.is_(True), Author.is_active.is_(True))
    )


def for_target(db, kind, target):
    q = (
        public_query()
        .add_columns(VideoPlacement.role, Author)
        .join(VideoPlacement, VideoPlacement.video_id == ProductVideo.id)
        .where(VideoPlacement.target_type == kind, VideoPlacement.target_id == target)
    )
    if kind == "product":
        q = q.order_by(
            (VideoPlacement.role == "primary").desc(), ProductVideo.published_at.desc()
        ).limit(12)
    else:
        q = q.order_by(ProductVideo.published_at.desc())
    return [
        {
            **card(v),
            "role": role,
            "author": {"name": author.display_name_fa, "avatar": author.avatar_path},
        }
        for v, role, author in db.execute(q)
    ]


@router.get("/products/{pid}/videos")
def for_product(pid: int, db: Session = Depends(get_db)):
    p = db.get(Product, pid)
    if not p or p.deleted_at or not p.is_active:
        raise HTTPException(404)
    return for_target(db, "product", pid)


@router.get("/videos/{vid}")
def public(vid: int, db: Session = Depends(get_db)):
    v = db.scalar(public_query().where(ProductVideo.id == vid))
    if not v:
        raise HTTPException(404)
    return {
        **card(v),
        "placements": [p for p in targets(db, vid) if not p.get("deleted")],
    }


@router.get("/creator-sitemap")
def sitemap(db: Session = Depends(get_db)):
    return {
        "videos": list(db.scalars(public_query().with_only_columns(ProductVideo.id))),
        "creators": list(
            db.scalars(
                select(Author.slug).where(
                    Author.kind == "creator", Author.is_active.is_(True)
                )
            )
        ),
    }


from collections import OrderedDict, deque
from datetime import datetime, timezone
import hmac
import threading
import time
from fastapi import Request

_seen = OrderedDict()
_rate = OrderedDict()
_view_lock = threading.Lock()


@router.post("/videos/{vid}/view")
def count(vid: int, request: Request, db: Session = Depends(get_db)):
    from app.models import VideoViewsDaily
    from app.config import settings

    peer = request.headers.get("X-Real-IP") or (
        request.client.host if request.client else ""
    )
    secret = settings.jwt_secret.encode()
    rate_key = hmac.digest(secret, peer.encode(), "sha256")
    session = hmac.digest(
        secret,
        rate_key + request.headers.get("user-agent", "").encode()[:400],
        "sha256",
    )
    key = (vid, session)
    now = time.monotonic()
    with _view_lock:
        while _seen and (
            next(iter(_seen.values())) <= now - 86400 or len(_seen) > 100000
        ):
            _seen.popitem(last=False)
        while _rate and (
            next(iter(_rate.values()))[-1] <= now - 60 or len(_rate) > 20000
        ):
            _rate.popitem(last=False)
        bucket = _rate.setdefault(rate_key, deque())
        while bucket and bucket[0] <= now - 60:
            bucket.popleft()
        if len(bucket) >= 30:
            raise HTTPException(429)
        bucket.append(now)
        _rate.move_to_end(rate_key)
        v = db.scalar(
            public_query()
            .where(ProductVideo.id == vid)
            .with_for_update(of=ProductVideo)
        )
        if not v:
            raise HTTPException(404)
        if key not in _seen:
            day = datetime.now(timezone.utc).date()
            daily = db.get(VideoViewsDaily, (vid, day))
            if not daily:
                daily = VideoViewsDaily(video_id=vid, day=day, views=0)
                db.add(daily)
            daily.views += 1
            v.views += 1
            db.commit()
            _seen[key] = now
    return {"ok": True}


def product_removed(db, pid):
    from app.models import PlacementNotice

    q = select(VideoPlacement).where(
        VideoPlacement.target_type == "product", VideoPlacement.target_id == pid
    )
    for row in db.scalars(q):
        if row.role == "primary":
            db.merge(PlacementNotice(video_id=row.video_id, product_id=pid))
        db.delete(row)


def sync_embeds(db, vid):
    q = select(Article).where(Article.status == "published")
    for a in db.scalars(q):
        if any(
            b["type"] == "video" and b["video_id"] == vid
            for b in clean_blocks(a.blocks_json)
        ):
            db.merge(
                VideoPlacement(
                    video_id=vid,
                    target_type="article",
                    target_id=a.id,
                    role="embedded",
                    source="article_block",
                )
            )


@router.post("/internal/placements/reconcile")
def reconcile(db: Session = Depends(get_db)):
    from app.models import PlacementNotice
    import httpx

    old = db.scalar(select(func.count()).select_from(VideoPlacement))
    for row in db.scalars(select(VideoPlacement)):
        if row.target_type == "product":
            p = db.get(Product, row.target_id)
            if not p or p.deleted_at:
                product_removed(db, row.target_id)
        elif row.target_type == "article":
            a = db.get(Article, row.target_id)
            if not a or a.status != "published":
                db.delete(row)
    for a in db.scalars(select(Article).where(Article.status == "published")):
        article_placements(db, a)
    db.commit()
    new = db.scalar(select(func.count()).select_from(VideoPlacement))
    delivered = 0
    for msg in db.scalars(
        select(PlacementNotice).limit(100).with_for_update(skip_locked=True)
    ):
        url = (
            os.getenv("CREATOR_SERVICE_URL", "http://creator:8000").rstrip("/")
            + "/internal/placements/changed"
        )
        try:
            r = httpx.post(
                url,
                headers={"X-Internal-Token": os.environ["INTERNAL_API_TOKEN"]},
                json={"video_id": msg.video_id, "product_id": msg.product_id},
                timeout=4,
            )
            r.raise_for_status()
        except httpx.HTTPError:
            continue
        db.delete(msg)
        delivered += 1
    db.commit()
    return {"before": old, "after": new, "delivered": delivered}
