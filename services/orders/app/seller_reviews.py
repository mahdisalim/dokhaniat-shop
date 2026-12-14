"""Verified buyers can review delivered shipments. Only moderated text is public."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.b2b import fail, upstream
from app.config import settings
from app.db import get_db
from app.models import AuditLog, Order, VendorOrder
from app.rating_models import ReviewAudit, SellerReview, VendorScore, VendorScoreDaily
from app.security import get_auth_payload, require_admin
from app.seller_rating import aware, enqueue, view

router = APIRouter()
SENSITIVE = re.compile(r"https?://|www\.|(?:\+?\d[ \-]*){8,}|(?:<[^>]+>)", re.IGNORECASE)
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def now():
    return datetime.now(timezone.utc)


def review_owned(db: Session, order_id: int, suborder_id: int, customer: int) -> VendorOrder:
    suborder = db.scalar(select(VendorOrder).join(Order).where(
        Order.id == order_id, Order.user_realm == "customer", Order.user_id == customer,
        VendorOrder.id == suborder_id,
    ).with_for_update(of=VendorOrder))
    if not suborder:
        raise HTTPException(404, "مرسوله پیدا نشد")
    return suborder


def reviewable(db: Session, vo: VendorOrder, customer: int, *, for_edit: bool = False) -> dict:
    if vo.status != "delivered" or not vo.delivered_at or (
        not for_edit and now() > aware(vo.delivered_at) + timedelta(days=settings.review_window_days)
    ):
        fail(403, "not_eligible", "ثبت نظر برای این مرسوله ممکن نیست")
    contact = upstream(settings.auth_service_url, f"/internal/users/{customer}/contact")
    if vo.self_dealing or identity_match(vo, customer, contact, upstream):
        vo.self_dealing = True
        enqueue(db, {vo.vendor_id}, now())
        db.commit()
        fail(403, "self_review", "برای سفارش فروشگاه خود نمی‌توانید نظر ثبت کنید")
    return contact


def mobile_key(value):
    phone = re.sub(r"[ +()-]", "", str(value or ""))
    if phone.startswith("0098"):
        phone = phone[2:]
    if phone.startswith("98"):
        phone = "0" + phone[2:]
    return phone if re.fullmatch(r"09[0-9]{9}", phone) else None


def identity_match(vo, customer, contact, lookup):
    vendor = lookup(settings.catalog_service_url, f"/internal/vendors/{vo.vendor_id}")
    owner = vo.rating_owner_user_id or vendor.get("owner_user_id")
    buyer_phone = mobile_key(contact.get("phone")) if contact.get("phone_verified", True) else None
    seller_user_ids = {int(owner)} if owner else set()
    if vo.created_at:
        at = aware(vo.created_at)
        for membership in vendor.get("rating_memberships", []):
            start = aware(datetime.fromisoformat(membership["start"]))
            end = aware(datetime.fromisoformat(membership["end"])) if membership.get("end") else None
            if start <= at and (end is None or at < end):
                seller_user_ids.add(int(membership["user_id"]))
    if not buyer_phone:
        return False
    for seller_user_id in seller_user_ids:
        seller = lookup(settings.seller_auth_service_url, f"/internal/users/{seller_user_id}/contact")
        if buyer_phone == mobile_key(seller.get("phone")):
            return True
    return buyer_phone == mobile_key((vendor.get("contact") or {}).get("phone"))


def check_historical_identities(db, stamp, limit=50):
    from functools import lru_cache

    lookup = lru_cache(maxsize=3 * limit)(upstream)
    candidates = db.execute(select(VendorOrder, Order.user_id).join(Order).where(
        Order.user_realm == "customer", Order.paid_at.is_not(None), Order.user_id.is_not(None),
        VendorOrder.self_dealing.is_(False), VendorOrder.identity_checked_at.is_(None),
        or_(VendorOrder.identity_retry_after.is_(None), VendorOrder.identity_retry_after <= stamp),
    ).order_by(VendorOrder.id).limit(limit).with_for_update(of=VendorOrder, skip_locked=True)).all()
    for vo, customer in candidates:
        try:
            contact = lookup(settings.auth_service_url, f"/internal/users/{customer}/contact")
            if identity_match(vo, customer, contact, lookup):
                vo.self_dealing = True
                vo.review_prompt_at = None
                enqueue(db, {vo.vendor_id}, stamp)
            vo.identity_checked_at = stamp
            vo.identity_retry_after = None
        except HTTPException:
            vo.identity_retry_after = stamp + timedelta(hours=1)
    db.commit()


def masked_name(value: str) -> str:
    fields = value.strip().split()
    if not fields or any(not part.isalpha() for part in fields):
        return "خریدار"
    return (fields[0] + (" " + fields[-1][0] + "." if len(fields) > 1 else ""))[:80]


def review_view(review: SellerReview, *, private: bool = False) -> dict:
    data = {"id": review.id, "stars": review.stars, "display_name": review.display_name,
            "channel": review.channel, "created_at": review.created_at,
            "comment": review.comment if private or review.comment_status == "approved" else ""}
    if private:
        data.update(vendor_id=review.vendor_id, vendor_order_id=review.vendor_order_id,
                    comment_status=review.comment_status, score_status=review.score_status,
                    flag_reason=review.flag_reason)
    return data


class ReviewInput(BaseModel):
    stars: int = Field(ge=1, le=5, strict=True)
    comment: str = Field("", max_length=300)


def apply_review(review: SellerReview, body: ReviewInput):
    comment = body.comment.strip()
    suspicious = bool(SENSITIVE.search(comment))
    review.stars = body.stars
    review.comment = SENSITIVE.sub("…", comment) if suspicious else comment
    review.comment_status = "held" if suspicious else ("pending" if comment else "none")
    if review.score_status != "excluded":
        review.score_status = "held" if suspicious else "counted"
    review.updated_at = now()


@router.get("/me/reviews/prompts")
def review_prompts(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    rows = db.scalars(select(VendorOrder).join(Order).outerjoin(SellerReview).where(
        Order.user_realm == "customer", Order.user_id == int(payload["sub"]), VendorOrder.review_prompt_at.is_not(None),
        VendorOrder.delivered_at >= now() - timedelta(days=settings.review_window_days),
        VendorOrder.self_dealing.is_(False), SellerReview.id.is_(None),
    ).order_by(VendorOrder.review_prompt_at.desc()).limit(50))
    return [{"id": row.id, "order_id": row.order_id, "vendor_name_fa": row.vendor_name_fa} for row in rows]


@router.get("/me/reviews/pending")
def pending(db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    cutoff = now() - timedelta(days=settings.review_window_days)
    query = select(VendorOrder).join(Order).outerjoin(SellerReview).where(
        Order.user_realm == "customer", Order.user_id == int(payload["sub"]), VendorOrder.status == "delivered",
        VendorOrder.delivered_at >= cutoff, VendorOrder.self_dealing.is_(False), SellerReview.id.is_(None),
    ).order_by(VendorOrder.delivered_at.desc()).limit(50)
    return [{"order_id": vo.order_id, "vendor_order_id": vo.id, "vendor_name_fa": vo.vendor_name_fa}
            for vo in db.scalars(query)]


@router.get("/orders/{order_id}/vendor-orders/{suborder_id}/review")
def get_my_review(order_id: int, suborder_id: int, db: Session = Depends(get_db),
                  payload: dict = Depends(get_auth_payload)):
    review_owned(db, order_id, suborder_id, int(payload["sub"]))
    review = db.scalar(select(SellerReview).where(SellerReview.vendor_order_id == suborder_id))
    return review_view(review, private=True) if review else None


@router.post("/orders/{order_id}/vendor-orders/{suborder_id}/review", status_code=201)
def create_review(order_id: int, suborder_id: int, body: ReviewInput, request: Request,
                  db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    customer = int(payload["sub"])
    vo = review_owned(db, order_id, suborder_id, customer)
    if db.scalar(select(SellerReview.id).where(SellerReview.vendor_order_id == suborder_id)):
        fail(409, "already_reviewed", "برای این مرسوله قبلاً نظر ثبت شده است")
    contact = reviewable(db, vo, customer)
    review = SellerReview(vendor_order_id=vo.id, vendor_id=vo.vendor_id, customer_id=customer,
                          score_status="counted", channel=vo.channel, created_at=now(),
                          display_name=masked_name(str(contact.get("full_name") or "")))
    apply_review(review, body)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(17349, :vendor)"), {"vendor": vo.vendor_id})
    address = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    if address:
        review.source_hash = hmac.new(settings.jwt_secret.encode(), ("review-source/" + address).encode(), hashlib.sha256).hexdigest()
    created = contact.get("created_at")
    review.young_account = bool(created and aware(datetime.fromisoformat(created)) >= now() - timedelta(days=7))
    recent = db.query(SellerReview).filter(SellerReview.vendor_id == vo.vendor_id,
                                           SellerReview.created_at >= now() - timedelta(hours=24))
    limit = settings.review_burst_n
    if limit > 0 and ((review.young_account and recent.filter_by(young_account=True).count() >= limit)
                      or (review.source_hash and recent.filter_by(source_hash=review.source_hash).count() >= limit)):
        review.score_status = review.comment_status = "held"
    db.add(review)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        fail(409, "already_reviewed", "برای این مرسوله قبلاً نظر ثبت شده است")
    return review_view(review, private=True)


@router.patch("/orders/{order_id}/vendor-orders/{suborder_id}/review")
def edit_review(order_id: int, suborder_id: int, body: ReviewInput,
                db: Session = Depends(get_db), payload: dict = Depends(get_auth_payload)):
    customer = int(payload["sub"])
    vo = review_owned(db, order_id, suborder_id, customer)
    review = db.scalar(select(SellerReview).where(SellerReview.vendor_order_id == suborder_id).with_for_update())
    if not review:
        raise HTTPException(404, "نظر پیدا نشد")
    if now() > aware(review.created_at) + timedelta(days=7):
        fail(403, "not_eligible", "مهلت ویرایش نظر پایان یافته است")
    reviewable(db, vo, customer, for_edit=True)
    held = review.score_status == "held"
    apply_review(review, body)
    if held:
        review.score_status = review.comment_status = "held"
    db.add(ReviewAudit(review_id=review.id, actor_id=customer, action="edit", at=now()))
    db.commit()
    return review_view(review, private=True)


@router.get("/public/vendors/{vendor_id}/reviews")
def public_reviews(vendor_id: int, before_id: int | None = None, limit: int = Query(20, ge=1, le=50),
                   db: Session = Depends(get_db)):
    query = select(SellerReview).join(VendorOrder).where(
        SellerReview.vendor_id == vendor_id, SellerReview.comment_status == "approved",
        SellerReview.score_status == "counted", VendorOrder.self_dealing.is_(False),
    )
    if before_id is not None:
        query = query.where(SellerReview.id < before_id)
    return [review_view(review) for review in db.scalars(query.order_by(SellerReview.id.desc()).limit(limit))]


@router.get("/public/vendors/{vendor_id}/score")
def public_score(vendor_id: int, db: Session = Depends(get_db)):
    score = db.get(VendorScore, vendor_id)
    result = view(score, public=True) if score else {"vendor_id": vendor_id, "is_new": True}
    if score and not score.is_new:
        counts = dict(db.execute(select(SellerReview.stars, func.count()).join(VendorOrder).where(
            SellerReview.vendor_id == vendor_id, SellerReview.score_status == "counted",
            VendorOrder.self_dealing.is_(False),
            SellerReview.created_at >= aware(score.computed_at) - timedelta(days=score.window_days),
        ).group_by(SellerReview.stars)).all())
        result["distribution"] = [counts.get(star, 0) for star in range(1, 6)]
    return result


@router.get("/internal/vendors/{vendor_id}/reviews")
def vendor_reviews(vendor_id: int, db: Session = Depends(get_db)):
    return [review_view(review, private=True) for review in db.scalars(select(SellerReview).where(
        SellerReview.vendor_id == vendor_id,
    ).order_by(SellerReview.id.desc()).limit(100))]


def score_detail(db: Session, vendor_id: int) -> dict:
    score = db.get(VendorScore, vendor_id)
    if not score:
        return {"vendor_id": vendor_id, "is_new": True, "minimum_orders": settings.seller_score_min_orders, "history": []}
    history = db.scalars(select(VendorScoreDaily).where(VendorScoreDaily.vendor_id == vendor_id)
                         .order_by(VendorScoreDaily.day.desc()).limit(90))
    return {**view(score), "history": [{"day": day.day, "score": float(day.score) if day.score is not None else None}
                                       for day in history]}


@router.get("/internal/vendors/{vendor_id}/score-details")
def seller_score(vendor_id: int, db: Session = Depends(get_db)):
    return score_detail(db, vendor_id)


class Flag(BaseModel):
    vendor_id: int = Field(gt=0)
    actor_user_id: int = Field(gt=0)
    reason: Reason


@router.post("/internal/reviews/{review_id}/flag")
def flag_review(review_id: int, body: Flag, db: Session = Depends(get_db)):
    review = db.get(SellerReview, review_id, with_for_update=True)
    if not review or review.vendor_id != body.vendor_id:
        raise HTTPException(404, "نظر پیدا نشد")
    review.flag_reason = body.reason
    db.add(ReviewAudit(review_id=review.id, actor_id=body.actor_user_id, action="vendor_flag", reason=body.reason, at=now()))
    db.commit()
    return {"ok": True}


@router.get("/admin/seller-reviews")
def review_queue(status: Literal["pending", "held", "flagged", "approved", "excluded"] | None = None,
                 admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    query = select(SellerReview)
    if status == "flagged":
        query = query.where(SellerReview.flag_reason.is_not(None))
    elif status == "excluded":
        query = query.where(SellerReview.score_status == "excluded")
    elif status:
        query = query.where(SellerReview.comment_status == status)
    return [review_view(review, private=True)
            for review in db.scalars(query.order_by(SellerReview.id.desc()).limit(100))]


class Moderate(BaseModel):
    reason: Reason | None = None


@router.post("/admin/seller-reviews/{review_id}/{action}")
def moderate(review_id: int, action: Literal["approve-comment", "reject-comment", "exclude", "include"],
             body: Moderate, admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    review = db.get(SellerReview, review_id, with_for_update=True)
    if not review:
        raise HTTPException(404, "نظر پیدا نشد")
    if action != "approve-comment" and not body.reason:
        fail(422, "reason_required", "دلیل تصمیم را وارد کنید")
    if action == "approve-comment":
        if review.comment:
            review.comment_status = "approved"
    elif action == "reject-comment":
        review.comment_status = "rejected"
    else:
        review.score_status = "excluded" if action == "exclude" else "counted"
    review.flag_reason = None
    db.add(ReviewAudit(review_id=review.id, actor_id=int(admin["sub"]), action=action, reason=body.reason, at=now()))
    db.commit()
    return review_view(review, private=True)


@router.get("/admin/vendors/{vendor_id}/score")
def admin_score(vendor_id: int, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    return score_detail(db, vendor_id)


@router.post("/admin/vendor-scores/recompute")
def admin_recompute(vendor_id: int | None = Query(default=None, gt=0),
                    db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    vendor_ids = {vendor_id} if vendor_id else set(db.scalars(select(VendorOrder.vendor_id).distinct()))
    enqueue(db, vendor_ids, now())
    db.commit()
    return {"queued": len(vendor_ids)}

class OnTime(BaseModel):
    on_time: bool
    reason: Reason


@router.post("/admin/vendor-orders/{suborder_id}/on-time")
def correct_on_time(suborder_id: int, body: OnTime, admin: dict = Depends(require_admin),
                    db: Session = Depends(get_db)):
    suborder = db.get(VendorOrder, suborder_id, with_for_update=True)
    if not suborder:
        raise HTTPException(404, "مرسوله پیدا نشد")
    db.add(AuditLog(actor_user_id=int(admin["sub"]), action="seller_rating_on_time",
                    entity_type="vendor_order", entity_id=str(suborder_id),
                    before_json=json.dumps({"on_time": suborder.on_time}),
                    after_json=body.model_dump_json()))
    suborder.on_time = body.on_time
    db.commit()
    return {"on_time": suborder.on_time}
