import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.main import catalog, creator, own, view, Note
from app.models import Decision, MediaObject, Profile, UploadSession, Variant, Video
from app import notify_client
from app.security import require_admin
from app.storage import LocalStorage, storage

router = APIRouter()
CHUNK = 4 * 1024 * 1024


class Metadata(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    summary: str = Field(max_length=1800)
    kind: Literal["intro", "review", "comparison", "tutorial"]
    primary_product_id: int = Field(gt=0)
    tagged: list[int] = Field(default_factory=list, max_length=8)


class ReviewNote(Note):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    summary: str | None = Field(default=None, max_length=1800)


def validate_products(body):
    ids = {body.primary_product_id, *body.tagged}
    if min(ids) <= 0 or body.primary_product_id in body.tagged:
        raise HTTPException(422, "کالای اصلی و برچسب‌ها باید متفاوت باشند")
    for pid in ids:
        product = catalog("GET", f"/internal/products/{pid}")
        if product.get("deleted_at") or product.get("is_active") is False:
            raise HTTPException(422, "کالا در دسترس نیست")


def owned(db, user, vid):
    profile = own(db, user, True)
    row = db.get(Video, vid, with_for_update=True)
    if not row or row.profile_id != profile.id:
        raise HTTPException(404)
    return row


def editable(v):
    if v.deleted_at or v.status not in {"draft", "uploading", "rejected"}:
        raise HTTPException(409, "این نسخه قابل ویرایش نیست")


@router.get("/videos")
def videos(db: Session = Depends(get_db), user=Depends(creator)):
    p = own(db, user, True)
    counts = catalog("GET", f"/internal/creator-video-views/{p.user_id}")
    return [
        {**view(v), "view_count": counts.get(str(v.public_id), 0)}
        for v in db.scalars(
            select(Video).where(Video.profile_id == p.id).order_by(Video.id.desc())
        )
    ]


@router.post("/videos")
def create(body: Metadata, db: Session = Depends(get_db), user=Depends(creator)):
    p = own(db, user, True)
    validate_products(body)
    row = Video(uuid=str(uuid.uuid4()), profile_id=p.id, **body.model_dump())
    db.add(row)
    db.commit()
    return view(row)


@router.put("/videos/{vid}")
def edit(
    vid: int, body: Metadata, db: Session = Depends(get_db), user=Depends(creator)
):
    v = owned(db, user, vid)
    validate_products(body)
    if v.status == "approved" and not v.deleted_at:
        # A revision owns its own upload and rendition. Keep the published version intact.
        v = Video(
            uuid=str(uuid.uuid4()),
            profile_id=v.profile_id,
            revision_of=v.id,
            revision=v.revision + 1,
            public_id=v.public_id or v.id,
            **body.model_dump(),
        )
        db.add(v)
    else:
        editable(v)
        for k, value in body.model_dump().items():
            setattr(v, k, value)
    db.commit()
    return view(v)


def quota(db, p, total):
    for owner, limit in (
        (p, settings.creator_storage_quota_gb),
        (None, settings.creator_global_quota_gb),
    ):
        objects = select(func.coalesce(func.sum(MediaObject.size_bytes), 0))
        pending = select(func.coalesce(func.sum(UploadSession.total), 0)).join(
            Video, Video.id == UploadSession.video_id
        )
        if owner:
            objects = objects.where(MediaObject.owner_profile_id == owner)
            pending = pending.where(Video.profile_id == owner)
        if db.scalar(objects) + db.scalar(pending) + total > limit * 1024**3:
            raise HTTPException(413, "سهمیهٔ فضای ویدیو پر شده است")


@router.get("/videos/{vid}/upload")
def offset(vid: int, db: Session = Depends(get_db), user=Depends(creator)):
    v = owned(db, user, vid)
    s = db.get(UploadSession, v.id)
    return {
        "offset": s.offset if s else 0,
        "total": s.total if s else 0,
        "status": v.status,
        "chunks": [
            {
                "offset": int(key.rsplit("/", 1)[1].split("-", 1)[0]),
                "sha": key.rsplit("-", 1)[1],
            }
            for key in s.chunks
        ]
        if s
        else [],
    }


@router.post("/videos/{vid}/upload")
def upload(
    vid: int,
    offset: int = Query(ge=0),
    total: int = Query(gt=0),
    chunk: bytes = Body(media_type="application/octet-stream"),
    sha: str = Header(alias="X-Chunk-SHA256"),
    db: Session = Depends(get_db),
    user=Depends(creator),
):
    v = owned(db, user, vid)
    editable(v)
    if (
        total > settings.creator_video_max_mb * 1024**2
        or not 0 < len(chunk) <= CHUNK
        or offset + len(chunk) > total
    ):
        raise HTTPException(413)
    if hashlib.sha256(chunk).hexdigest() != sha:
        raise HTTPException(422, "اثر انگشت قطعه معتبر نیست")
    session = db.get(UploadSession, vid)
    if session is None:
        if offset or v.duration_ms:
            raise HTTPException(409)
        # Serialize reservations across profiles as well as within a creator.
        if db.bind.dialect.name == "postgresql":
            from sqlalchemy import text

            db.execute(text("SELECT pg_advisory_xact_lock(4387451)"))
        quota(db, v.profile_id, total)
        session = UploadSession(video_id=vid, total=total, offset=0, chunks=[])
        db.add(session)
    if session.total != total or session.offset != offset:
        raise HTTPException(409, {"offset": session.offset})
    key = f"chunks/{v.uuid}/{offset}-{sha}"
    local = LocalStorage(settings.media_local_dir)
    local.put(key, io.BytesIO(chunk), "application/octet-stream")
    session.chunks = [*session.chunks, key]
    session.offset += len(chunk)
    v.status = "processing" if session.offset == total else "uploading"
    db.commit()
    return {"offset": session.offset, "status": v.status}


@router.post("/videos/{vid}/submit")
def submit(vid: int, db: Session = Depends(get_db), user=Depends(creator)):
    v = owned(db, user, vid)
    editable(v)
    if not v.duration_ms:
        raise HTTPException(409, "ابتدا پردازش ویدیو باید کامل شود")
    v.status = "pending_review"
    db.commit()
    return view(v)


def media(db, v, label):
    return db.scalar(
        select(MediaObject)
        .join(Variant, Variant.media_id == MediaObject.id)
        .where(Variant.video_id == v.id, Variant.label == label)
    )


def serve(m):
    if not m:
        raise HTTPException(404)
    store = storage(m.storage_backend)
    if isinstance(store, LocalStorage):
        if not store.path(m.storage_key).is_file():
            raise HTTPException(404)
        if settings.media_accel_redirect:
            return Response(
                media_type=m.mime,
                headers={
                    "X-Accel-Redirect": "/__creator_private/" + m.storage_key,
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, no-store",
                },
            )
        return FileResponse(
            store.path(m.storage_key),
            media_type=m.mime,
            headers={
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "private, no-store",
            },
        )
    return RedirectResponse(
        store.signed(m.storage_key), headers={"Cache-Control": "no-store"}
    )


@router.get("/admin/videos")
def queue(db: Session = Depends(get_db), admin=Depends(require_admin)):
    return [
        {**view(v), "submitter": name}
        for v, name in db.execute(
            select(Video, Profile.display_name).join(Profile).order_by(Video.id.desc())
        )
    ]


@router.get("/admin/videos/{vid}/preview")
def preview(vid: int, db: Session = Depends(get_db), admin=Depends(require_admin)):
    v = db.get(Video, vid)
    if not v or v.deleted_at:
        raise HTTPException(404)
    return serve(media(db, v, "720p"))


@router.get("/published/{pid}/{revision}/{label}")
def published(
    pid: int,
    revision: int,
    label: Literal["720p", "poster"],
    db: Session = Depends(get_db),
):
    # Read the authoritative public projection first. Suspension/unpublish takes effect before file delivery.
    proj = catalog("GET", f"/videos/{pid}")
    if proj["revision_id"] != revision:
        raise HTTPException(404)
    v = db.get(Video, revision)
    if not v or v.deleted_at or v.status != "approved":
        raise HTTPException(404)
    return serve(media(db, v, label))


def publish(db, v):
    p = db.get(Profile, v.profile_id, with_for_update=True)
    if p.status != "approved":
        raise HTTPException(409)
    pid = v.public_id or v.id
    latest = db.scalar(
        select(Decision.entity_id)
        .join(Video, Video.id == Decision.entity_id)
        .where(
            Decision.entity == "videos",
            Decision.action == "approve",
            Video.public_id == pid,
        )
        .order_by(Decision.id.desc())
        .limit(1)
    )
    if latest is not None and latest not in {v.id, v.revision_of}:
        raise HTTPException(409, "نسخهٔ منتشرشده تغییر کرده است")
    catalog(
        "PUT",
        f"/internal/videos/{pid}",
        json={
            "user_id": p.user_id,
            "revision_id": v.id,
            "title": v.title,
            "summary": v.summary,
            "kind": v.kind,
            "duration_ms": v.duration_ms,
            "width": v.width,
            "height": v.height,
            "primary_product_id": v.primary_product_id,
            "tagged": v.tagged,
        },
    )
    v.public_id = pid
    if v.revision_of:
        db.get(Video, v.revision_of).status = "superseded"


@router.post("/admin/videos/{vid}/{action}")
def review(
    vid: int,
    action: Literal["approve", "reject", "unpublish"],
    body: ReviewNote,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    v = db.get(Video, vid, with_for_update=True)
    if not v or v.deleted_at:
        raise HTTPException(404)
    if v.status != ("approved" if action == "unpublish" else "pending_review"):
        raise HTTPException(409)
    if action != "approve" and not body.reason.strip():
        raise HTTPException(422)
    if action == "approve":
        if body.title is not None:
            v.title = body.title
        if body.summary is not None:
            v.summary = body.summary
        publish(db, v)
        for raw in db.scalars(
            select(MediaObject).where(
                MediaObject.video_id == vid, MediaObject.role == "raw"
            )
        ):
            raw.purge_after = datetime.now(timezone.utc) + timedelta(
                days=settings.media_raw_keep_days
            )
    if action == "unpublish":
        catalog("DELETE", f"/internal/videos/{v.public_id}")
    v.status = {"approve": "approved", "reject": "rejected", "unpublish": "draft"}[
        action
    ]
    v.reason = body.reason
    decision = Decision(
            entity="videos",
            entity_id=vid,
            actor=int(admin["sub"]),
            action=action,
            reason=body.reason,
        )
    db.add(decision)
    db.commit()
    profile = db.get(Profile, v.profile_id)
    if profile:
        notify_client.review_status(user_id=int(profile.user_id), item_fa=f"ویدیوی «{v.title}»",
                                    status_fa={"approve": "تأیید شد", "reject": "رد شد",
                                               "unpublish": "از انتشار خارج شد"}.get(action, "بررسی شد"),
                                    reason=body.reason, key=f"creator-review:{decision.id}")
    return view(v)


@router.get("/videos/{vid}/placements")
def placements(vid: int, db: Session = Depends(get_db), user=Depends(creator)):
    v = owned(db, user, vid)
    if v.status == "approved":
        rows = catalog("GET", f"/internal/videos/{v.public_id}/placements")
        present = {p["target_id"] for p in rows if p["target_type"] == "product"}
        for pid in {v.primary_product_id, *v.tagged} - present:
            rows.append(
                {
                    "target_type": "product",
                    "target_id": pid,
                    "role": "primary" if pid == v.primary_product_id else "tagged",
                    "title": "حذف شد",
                    "deleted": True,
                    "href": None,
                }
            )
        return rows
    profile = db.get(Profile, v.profile_id)
    rows = []
    for pid in [v.primary_product_id, *v.tagged]:
        try:
            product = catalog("GET", f"/internal/products/{pid}")
        except HTTPException as error:
            if error.status_code != 404:
                raise
            product = {}
        active = (
            product and not product.get("deleted_at") and product.get("is_active", True)
        )
        rows.append(
            {
                "target_type": "product",
                "target_id": pid,
                "role": "primary" if pid == v.primary_product_id else "tagged",
                "title": product.get("name_fa") if active else "حذف شد",
                "deleted": not active,
                "href": f"/product/{pid}" if active else None,
            }
        )
    rows.append(
        {
            "target_type": "creator_profile",
            "target_id": profile.id,
            "role": "profile",
            "title": profile.display_name,
            "href": "/creators/" + profile.slug,
        }
    )
    return rows


@router.delete("/videos/{vid}")
def remove(vid: int, db: Session = Depends(get_db), user=Depends(creator)):
    v = owned(db, user, vid)
    if not v.deleted_at:
        if v.status == "approved":
            catalog("DELETE", f"/internal/videos/{v.public_id}")
        v.deleted_at = datetime.now(timezone.utc)
        for m in db.scalars(select(MediaObject).where(MediaObject.video_id == vid)):
            m.purge_after = v.deleted_at + timedelta(
                days=settings.media_purge_grace_days
            )
    db.commit()
    return {"ok": True}


@router.post("/videos/{vid}/restore")
def restore(vid: int, db: Session = Depends(get_db), user=Depends(creator)):
    v = owned(db, user, vid)
    if not v.deleted_at or v.deleted_at + timedelta(
        days=settings.media_purge_grace_days
    ) <= datetime.now(timezone.utc):
        raise HTTPException(409)
    v.deleted_at = None
    v.status = "draft"
    for m in db.scalars(select(MediaObject).where(MediaObject.video_id == vid)):
        m.purge_after = None
    db.commit()
    return view(v)


@router.get("/videos/{vid}/cover")
def cover(vid: int, db: Session = Depends(get_db), user=Depends(creator)):
    v = owned(db, user, vid)
    poster = media(db, v, "poster")
    if v.deleted_at or not poster:
        raise HTTPException(404)
    with storage(poster.storage_backend).open(poster.storage_key) as source:
        return Response(
            source.read(),
            media_type="image/webp",
            headers={"Cache-Control": "private, no-store"},
        )


@router.put("/videos/{vid}/cover")
def set_cover(
    vid: int, file: UploadFile, db: Session = Depends(get_db), user=Depends(creator)
):
    from PIL import Image, ImageOps, UnidentifiedImageError

    v = owned(db, user, vid)
    editable(v)
    m = media(db, v, "poster")
    if not m:
        raise HTTPException(409, "ابتدا پردازش ویدیو باید کامل شود")
    data = file.file.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise HTTPException(413)
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as src:
            if src.width * src.height > 16_000_000:
                raise HTTPException(413)
            image = ImageOps.exif_transpose(src).convert("RGB")
            image.thumbnail((1280, 720))
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, "تصویر معتبر نیست")
    buf = io.BytesIO()
    image.save(buf, "WEBP", quality=85)
    buf.seek(0)
    m.size_bytes, m.sha256 = storage(m.storage_backend).put(
        m.storage_key, buf, "image/webp"
    )
    variant = db.scalar(select(Variant).where(Variant.media_id == m.id))
    variant.width, variant.height = image.size
    db.commit()
    return {"ok": True}
