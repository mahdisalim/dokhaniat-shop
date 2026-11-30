"""Private buyer document endpoints. Files are never published under a media route."""
from hashlib import sha256
from pathlib import Path
from secrets import token_hex

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.b2b import (
    audit, buyer, buyer_profile, document_types, document_view, emit, enabled, fail, find_access,
    missing, now, profile_for_id, required_kinds, seller_policy,
)
from app.b2b_models import BusinessDocument, BusinessProfile, WholesaleAccess
from app.config import settings
from app.db import get_db
from app.security import require_admin
from app.vendor_orders import kick_delivery

router = APIRouter(dependencies=[Depends(enabled)])


def document_mime(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    fail(422, "bad_file_type", "فقط پرونده‌های PDF، JPEG، PNG و WebP پذیرفته می‌شوند")


def get_document(db: Session, profile_id: int, document_id: int) -> BusinessDocument:
    document = db.get(BusinessDocument, document_id)
    if not document or document.profile_id != profile_id or document.deleted_at is not None:
        missing()
    return document


def path_for(document: BusinessDocument) -> Path:
    base = Path(settings.b2b_media_dir).resolve()
    path = (base / document.file_name_random).resolve()
    if not path.is_relative_to(base):
        missing()
    return path


def file_response(db: Session, profile: BusinessProfile, document: BusinessDocument,
                  actor_id: int, actor_role: str) -> FileResponse:
    path = path_for(document)
    if not path.is_file():
        missing()
    audit(db, profile, actor_id, actor_role, "view_doc", document_id=document.id, kind=document.kind)
    db.commit()
    return FileResponse(path, media_type=document.mime, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    })


def docs_changed(db: Session, profile: BusinessProfile):
    profile.profile_version += 1
    profile.updated_at = now()
    db.flush()
    for access in db.scalars(select(WholesaleAccess).where(WholesaleAccess.profile_id == profile.id)):
        emit(db, profile, access)


@router.post("/b2b/me/documents", status_code=201)
def upload(kind: str = Form(max_length=64), file: UploadFile = File(),
           user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    if kind not in {row["code"] for row in document_types()}:
        fail(422, "document_kind_invalid", "نوع مدرک را از فهرست انتخاب کنید")
    limit = settings.b2b_doc_max_mb * 1024 * 1024
    if limit <= 0:
        fail(503, "document_upload_off", "بارگذاری مدرک در دسترس نیست")
    data = file.file.read(limit + 1)
    if len(data) > limit:
        fail(413, "file_too_large", "حجم پرونده بیش از حد مجاز است", max_mb=settings.b2b_doc_max_mb)
    mime = document_mime(data)
    profile = buyer_profile(db, user_id, lock=True)
    if not profile:
        missing()
    document = BusinessDocument(
        profile_id=profile.id, kind=kind, file_name_random=token_hex(24), mime=mime,
        sha256=sha256(data).hexdigest(), size=len(data), uploaded_at=now(),
    )
    path = path_for(document)
    try:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with path.open("xb") as target:
            target.write(data)
    except OSError as exc:
        raise HTTPException(503, "ذخیرهٔ پرونده ممکن نیست") from exc
    try:
        db.add(document)
        db.flush()
        result = document_view(document)
        audit(db, profile, user_id, "buyer", "upload_doc", document_id=document.id, kind=kind)
        docs_changed(db, profile)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    kick_delivery()
    return result


@router.delete("/b2b/me/documents/{document_id}")
def delete_document(document_id: int, user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    profile = buyer_profile(db, user_id, lock=True)
    if not profile:
        missing()
    document = get_document(db, profile.id, document_id)
    document.deleted_at = now()
    audit(db, profile, user_id, "buyer", "delete_doc", document_id=document.id, kind=document.kind)
    docs_changed(db, profile)
    db.commit()
    kick_delivery()
    return {"ok": True}


@router.get("/b2b/me/documents/{document_id}/file")
def my_document(document_id: int, user_id: int = Depends(buyer), db: Session = Depends(get_db)):
    profile = buyer_profile(db, user_id)
    if not profile:
        missing()
    return file_response(db, profile, get_document(db, profile.id, document_id), user_id, "buyer")


@router.get("/internal/wholesale-access/{access_id}/documents/{document_id}/file")
def vendor_document(access_id: int, document_id: int, vendor_id: int = Query(gt=0),
                    actor_user_id: int = Query(gt=0), db: Session = Depends(get_db)):
    access = find_access(db, access_id, vendor_id=vendor_id)
    if access.status not in ("requested", "approved", "rejected", "suspended"):
        missing()
    profile = profile_for_id(db, access.profile_id)
    document = get_document(db, profile.id, document_id)
    if document.kind not in required_kinds(seller_policy(vendor_id)):
        missing()
    return file_response(db, profile, document, actor_user_id, "vendor")


@router.get("/admin/wholesale/profiles/{profile_id}/documents/{document_id}/file")
def admin_document(profile_id: int, document_id: int, admin: dict = Depends(require_admin),
                   db: Session = Depends(get_db)):
    profile = profile_for_id(db, profile_id)
    return file_response(db, profile, get_document(db, profile.id, document_id), int(admin["sub"]), "admin")
