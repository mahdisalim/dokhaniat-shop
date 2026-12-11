import uuid
from pathlib import Path
from typing import Literal
from app.completion import require_verified_email
import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Article, Decision, Profile, ProductRequest, Video
from app import notify_client
from app.security import require_admin, require_roles
from app.branding import BRAND_NAME

app = FastAPI(title=f"{BRAND_NAME} Creator Service")
creator = require_roles("content_creator")


def catalog(method, path, **kwargs):
    try:
        response = httpx.request(
            method,
            settings.catalog_service_url.rstrip("/") + path,
            headers={"X-Internal-Token": settings.internal_api_token},
            timeout=8,
            **kwargs,
        )
    except httpx.RequestError:
        raise HTTPException(503, "ارتباط با کاتالوگ برقرار نشد")
    if not response.is_success:
        raise HTTPException(
            response.status_code if response.is_client_error else 503,
            "درخواست کاتالوگ انجام نشد",
        )
    return response.json()


def club_call(method: str, path: str, request: Request, body: dict | None = None):
    base = (settings.club_service_url or "").strip().rstrip("/")
    if not base or not settings.internal_api_token:
        raise HTTPException(503, detail={"code": "club_service_unavailable"})
    headers = {"X-Internal-Token": settings.internal_api_token}
    authorization = request.headers.get("authorization")
    if authorization:
        headers["Authorization"] = authorization
    try:
        response = httpx.request(method, base + path, headers=headers, json=body, timeout=8)
    except httpx.RequestError as exc:
        raise HTTPException(503, detail={"code": "club_service_unavailable"}) from exc
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if not response.is_success:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        raise HTTPException(response.status_code if response.status_code < 500 else 503,
                            detail=detail or {"code": "club_request_failed"})
    return payload


def view(row):
    return {col.name: getattr(row, col.name) for col in row.__table__.columns
            if col.name != "idempotency_key"}


def own(db, user, approved=False):
    row = db.scalar(
        select(Profile).where(Profile.user_id == int(user["sub"])).with_for_update()
    )
    if approved:
        require_verified_email(int(user["sub"]))
    if approved and (not row or row.status != "approved"):
        raise HTTPException(
            403,
            {
                "code": "creator_not_approved",
                "message_fa": "ابتدا پروفایل باید تأیید شود",
            },
        )
    return row


class ProfileForm(BaseModel):
    display_name: str = Field(default="", max_length=128)
    slug: str = Field(default="", pattern=r"^(?:[a-z0-9][a-z0-9-]{0,62})?$")
    bio: str = Field(default="", max_length=1800)
    background: str = Field(default="", max_length=3000)
    topics: list[int] = Field(default_factory=list, max_length=40)
    content_kinds: list[Literal["article", "video"]] = Field(
        default_factory=list, max_length=2
    )
    links: list[HttpUrl] = Field(default_factory=list, max_length=5)
    consent: bool = False

    @field_validator("links")
    @classmethod
    def https_only(cls, values):
        if any(v.scheme != "https" or v.username or v.password for v in values):
            raise ValueError("پیوند باید HTTPS باشد")
        return values


class ArticleForm(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    excerpt: str = Field(max_length=1600)
    blocks_json: list[dict] = Field(min_length=1, max_length=100)


class Note(BaseModel):
    reason: str = Field(default="", max_length=1200)


@app.get("/health")
def health():
    return {"ok": True, "service": "creator"}


@app.get("/me/affiliate")
def get_my_affiliate(request: Request, db: Session = Depends(get_db), user=Depends(creator)):
    own(db, user, True)
    return club_call("GET", "/club/affiliate/me", request)


@app.post("/me/affiliate/apply")
def apply_my_affiliate(body: dict, request: Request, db: Session = Depends(get_db), user=Depends(creator)):
    own(db, user, True)
    return club_call("POST", "/club/affiliate/apply", request, body)


@app.post("/me/affiliate/links")
def create_my_affiliate_link(body: dict, request: Request, db: Session = Depends(get_db), user=Depends(creator)):
    own(db, user, True)
    return club_call("POST", "/club/affiliate/links", request, body)


@app.get("/me/affiliate/report")
def my_affiliate_report(request: Request, db: Session = Depends(get_db), user=Depends(creator)):
    own(db, user, True)
    return club_call("GET", "/club/affiliate/report", request)


@app.get("/me/affiliate/invites")
def my_affiliate_invites(request: Request, db: Session = Depends(get_db), user=Depends(creator)):
    own(db, user, True)
    return club_call("GET", "/club/affiliate/invites", request)


@app.put("/me/affiliate/invites/{invite_id}")
def respond_my_affiliate_invite(invite_id: int, body: dict, request: Request,
                                db: Session = Depends(get_db), user=Depends(creator)):
    own(db, user, True)
    return club_call("PUT", f"/club/affiliate/invites/{int(invite_id)}", request, body)


@app.get("/me/profile")
def get_profile(db: Session = Depends(get_db), user=Depends(creator)):
    row = own(db, user)
    return view(row) if row else None


@app.put("/me/profile")
def save_profile(
    body: ProfileForm, db: Session = Depends(get_db), user=Depends(creator)
):
    row = own(db, user)
    if row and row.status not in {"draft", "needs_changes", "rejected"}:
        raise HTTPException(409, "پروفایل در این وضعیت قابل ویرایش نیست")
    values = body.model_dump(mode="json", exclude={"consent"})
    values["display_name"] = values["display_name"].strip() or (
        row.display_name if row else "تولیدکننده"
    )
    values["slug"] = values["slug"] or (
        row.slug if row else "creator-" + uuid.uuid4().hex[:12]
    )
    if row is None:
        row = Profile(user_id=int(user["sub"]), **values)
        db.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "نشانی پروفایل قبلاً ثبت شده است")
    return view(row)


@app.post("/me/submit")
def submit_profile(db: Session = Depends(get_db), user=Depends(creator)):
    require_verified_email(int(user["sub"]))
    row = own(db, user)
    if not row or row.status not in {"draft", "needs_changes", "rejected"}:
        raise HTTPException(409, "پروفایل قابل ارسال نیست")
    row.status = "submitted"
    db.commit()
    return view(row)


@app.get("/categories")
def categories(user=Depends(creator)):
    return catalog("GET", "/categories")


@app.get("/products/search")
def products(q: str = Query(min_length=1, max_length=150), user=Depends(creator)):
    return catalog("GET", "/internal/reference-products/search", params={"q": q})


@app.get("/articles")
def articles(db: Session = Depends(get_db), user=Depends(creator)):
    profile = own(db, user, True)
    return [
        view(a)
        for a in db.scalars(
            select(Article)
            .where(Article.profile_id == profile.id)
            .order_by(Article.id.desc())
        )
    ]


@app.post("/articles")
def create_article(
    body: ArticleForm, db: Session = Depends(get_db), user=Depends(creator)
):
    profile = own(db, user, True)
    row = Article(profile_id=profile.id, **body.model_dump())
    db.add(row)
    db.commit()
    return view(row)


def editable(db, user, article_id):
    profile = own(db, user, True)
    row = db.scalar(
        select(Article)
        .where(Article.id == article_id, Article.profile_id == profile.id)
        .with_for_update()
    )
    if not row:
        raise HTTPException(404)
    if row.status not in {"draft", "needs_changes", "rejected"}:
        raise HTTPException(409)
    return row


@app.put("/articles/{article_id}")
def edit(
    article_id: int,
    body: ArticleForm,
    db: Session = Depends(get_db),
    user=Depends(creator),
):
    row = editable(db, user, article_id)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    db.commit()
    return view(row)


@app.post("/articles/{article_id}/submit")
def submit_article(
    article_id: int, db: Session = Depends(get_db), user=Depends(creator)
):
    row = editable(db, user, article_id)
    row.status = "submitted"
    db.commit()
    return view(row)


@app.get("/admin/creators")
def profiles(
    status: str | None = None,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    from app.models import Sample

    query = select(Profile, Sample.id).outerjoin(Sample).order_by(Profile.id.desc())
    if status:
        query = query.where(Profile.status == status)
    return [
        {**view(profile), "has_sample": sample_id is not None}
        for profile, sample_id in db.execute(query)
    ]


@app.get("/admin/moderation")
def moderation(db: Session = Depends(get_db), admin=Depends(require_admin)):
    return [
        {**view(a), "submitter": name}
        for a, name in db.execute(
            select(Article, Profile.display_name)
            .join(Profile)
            .order_by(Article.id.desc())
        )
    ]


def decide(db, row, action, reason, actor, transitions):
    targets = transitions.get(action, {})
    if not row or row.status not in targets:
        raise HTTPException(409, "این تصمیم در وضعیت کنونی ممکن نیست")
    if (
        action in {"reject", "request-changes", "suspend", "unpublish"}
        and not reason.strip()
    ):
        raise HTTPException(422, "ثبت دلیل الزامی است")
    row.status, row.review_note = targets[row.status], reason
    decision = Decision(
            entity=row.__tablename__,
            entity_id=row.id,
            actor=int(actor["sub"]),
            action=action,
            reason=reason,
        )
    db.add(decision)
    return decision


def _review_status_fa(status: str) -> str:
    return {
        "approved": "تأیید شد",
        "published": "تأیید و منتشر شد",
        "needs_changes": "نیاز به اصلاح دارد",
        "rejected": "رد شد",
        "suspended": "تعلیق شد",
        "draft": "از انتشار خارج شد",
    }.get(status, "وضعیت بررسی به‌روز شد")


@app.post("/admin/creators/{profile_id}/{action}")
def review_profile(
    profile_id: int,
    action: str,
    body: Note,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    row = db.get(Profile, profile_id, with_for_update=True)
    decision = decide(
        db,
        row,
        action,
        body.reason,
        admin,
        {
            "approve": {"submitted": "approved"},
            "request-changes": {"submitted": "needs_changes"},
            "reject": {"submitted": "rejected"},
            "suspend": {"approved": "suspended"},
            "reactivate": {"suspended": "approved"},
        },
    )
    if action in {"approve", "reactivate", "suspend"}:
        catalog(
            "PUT",
            f"/internal/creator-authors/{row.user_id}",
            json={
                "slug": row.slug,
                "display_name": row.display_name,
                "bio": row.bio,
                "active": row.status == "approved",
            },
        )
    if action in {"approve", "reactivate"} and row.avatar_key:
        with (Path(settings.media_local_dir) / "avatars" / row.avatar_key).open(
            "rb"
        ) as avatar:
            catalog(
                "PUT",
                f"/internal/creator-authors/{row.user_id}/avatar",
                files={"file": ("avatar.webp", avatar, "image/webp")},
            )
    db.commit()
    notify_client.review_status(user_id=int(row.user_id), item_fa="پروفایل تولیدکننده",
                                status_fa=_review_status_fa(row.status), reason=body.reason,
                                key=f"creator-review:{decision.id}")
    return view(row)


@app.post("/admin/moderation/article/{article_id}/{action}")
def review_article(
    article_id: int,
    action: str,
    body: Note,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    row = db.get(Article, article_id, with_for_update=True)
    if not row:
        raise HTTPException(404)
    profile = db.get(Profile, row.profile_id, with_for_update=True)
    if action == "approve" and profile.status != "approved":
        raise HTTPException(409)
    decision = decide(
        db,
        row,
        action,
        body.reason,
        admin,
        {
            "approve": {"submitted": "published"},
            "reject": {"submitted": "rejected"},
            "request-changes": {"submitted": "needs_changes"},
            "unpublish": {"published": "draft"},
        },
    )
    if action in {"approve", "unpublish"}:
        catalog(
            "PUT",
            f"/internal/creator-articles/{row.id}",
            json={
                "user_id": profile.user_id,
                "title": row.title,
                "excerpt": row.excerpt,
                "blocks": row.blocks_json,
                "published": action == "approve",
            },
        )
    db.commit()
    notify_client.review_status(user_id=int(profile.user_id), item_fa=f"مقالهٔ «{row.title}»",
                                status_fa=_review_status_fa(row.status), reason=body.reason,
                                key=f"creator-review:{decision.id}")
    return view(row)


@app.get("/me/notifications")
def notifications(db: Session = Depends(get_db), user=Depends(creator)):
    profile = own(db, user)
    if not profile:
        return []
    ids = select(Article.id).where(Article.profile_id == profile.id)
    vids = select(Video.id).where(Video.profile_id == profile.id)
    return [
        view(event)
        for event in db.scalars(
            select(Decision)
            .where(
                ((Decision.entity == "videos") & Decision.entity_id.in_(vids))
                | (
                    (Decision.entity == Profile.__tablename__)
                    & (Decision.entity_id == profile.id)
                )
                | (
                    (Decision.entity == Article.__tablename__)
                    & Decision.entity_id.in_(ids)
                )
            )
            .order_by(Decision.id.desc())
            .limit(50)
        )
    ]


from app.video_api import router as video_router

app.include_router(video_router)


@app.post("/me/avatar")
def avatar(file: UploadFile, db: Session = Depends(get_db), user=Depends(creator)):
    """Keep the original private. Only publish a re-encoded image after moderator approval."""
    import io
    from PIL import Image, ImageOps, UnidentifiedImageError

    profile = own(db, user)
    if not profile or profile.status not in {"draft", "needs_changes", "rejected"}:
        raise HTTPException(409)
    data = file.file.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise HTTPException(413)
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > 16_000_000:
                raise HTTPException(413)
            safe = ImageOps.exif_transpose(im).convert("RGB")
            safe.thumbnail((512, 512))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "تصویر معتبر نیست")
    root = Path(settings.media_local_dir) / "avatars"
    root.mkdir(exist_ok=True, parents=True)
    name = uuid.uuid4().hex + ".webp"
    old = profile.avatar_key
    safe.save(root / name, "WEBP", quality=85)
    try:
        profile.avatar_key = name
        db.commit()
    except Exception:
        (root / name).unlink(missing_ok=True)
        raise
    if old:
        (root / old).unlink(missing_ok=True)
    return view(profile)


class RequestedProduct(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    details: str = Field(default="", max_length=1200)


class ProductDecision(Note):
    product_id: int | None = Field(default=None, gt=0)


@app.post("/product-requests")
def request_product(
    body: RequestedProduct, db: Session = Depends(get_db), user=Depends(creator)
):
    profile = own(db, user, True)
    request = ProductRequest(profile_id=profile.id, **body.model_dump())
    db.add(request)
    db.commit()
    return view(request)


@app.get("/admin/product-requests")
def product_requests(db: Session = Depends(get_db), admin=Depends(require_admin)):
    return [
        {**view(row), "title": row.name, "submitter": name, "excerpt": row.details}
        for row, name in db.execute(
            select(ProductRequest, Profile.display_name)
            .join(Profile)
            .order_by(ProductRequest.id.desc())
        )
    ]


@app.post("/admin/product-requests/{rid}/{action}")
def resolve_product(
    rid: int,
    action: Literal["approve", "reject"],
    body: ProductDecision,
    db: Session = Depends(get_db),
    admin=Depends(require_admin),
):
    request = db.get(ProductRequest, rid, with_for_update=True)
    if not request or request.status != "submitted":
        raise HTTPException(409)
    if action == "approve":
        if not body.product_id:
            raise HTTPException(422, "شناسهٔ کالای مرجع لازم است")
        catalog("GET", f"/internal/products/{body.product_id}")
        request.product_id = body.product_id
    decide(
        db,
        request,
        action,
        body.reason,
        admin,
        {"approve": {"submitted": "approved"}, "reject": {"submitted": "rejected"}},
    )
    db.commit()
    return view(request)


from app.placement_events import router as placement_router

app.include_router(placement_router)

from app.wallet import router as wallet_router

app.include_router(wallet_router)


@app.post("/me/sample")
def save_sample(file: UploadFile, db: Session = Depends(get_db), user=Depends(creator)):
    from app.models import Sample

    profile = own(db, user)
    if not profile or profile.status not in {"draft", "rejected", "needs_changes"}:
        raise HTTPException(409)
    raw = file.file.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise HTTPException(413)
    if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-1024:]:
        raise HTTPException(422, "نمونه‌کار باید فایل PDF باشد")
    parent = Path(settings.media_local_dir) / "samples"
    parent.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex + ".pdf"
    sample = db.scalar(select(Sample).where(Sample.profile_id == profile.id))
    old = sample.storage_key if sample else None
    if not sample:
        sample = Sample(profile_id=profile.id, mime="application/pdf")
        db.add(sample)
    sample.storage_key = key
    (parent / key).write_bytes(raw)
    try:
        db.commit()
    except Exception:
        (parent / key).unlink(missing_ok=True)
        raise
    if old:
        (parent / old).unlink(missing_ok=True)
    return {"ok": True}


@app.get("/admin/creators/{pid}/sample")
def get_sample(pid: int, db: Session = Depends(get_db), admin=Depends(require_admin)):
    from app.models import Sample
    from fastapi.responses import FileResponse

    row = db.scalar(select(Sample).where(Sample.profile_id == pid))
    if not row:
        raise HTTPException(404)
    return FileResponse(
        Path(settings.media_local_dir) / "samples" / row.storage_key,
        media_type=row.mime,
        filename="portfolio.pdf",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
