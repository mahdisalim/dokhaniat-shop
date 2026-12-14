"""Affiliate application, first-party attribution, reports and payout requests."""
from __future__ import annotations

import hashlib
import json
import secrets
import csv
import io
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.identity_security import decode_access_token, require_creator, require_customer
from app.db import get_db
from app.points.models import (AffiliateAttribution, AffiliateClick, AffiliateCommission, AffiliateLink,
    AffiliateCashBatch, AffiliateCashBatchItem, AffiliateCommissionAdjustment, AffiliatePartner,
    AffiliatePayout, AffiliatePayoutItem, AffiliateCategoryRate, AffiliateLevel,
    AffiliateTargetedInvite, ClubSettings)
from app.points.affiliate_engine import _rate_bp
from app.admin import require_admin
from app.subscriptions import _internal
from app.branding import AFFILIATE_COOKIE_NAME

router = APIRouter(tags=["affiliate"])
bearer = HTTPBearer(auto_error=False)


def _principal(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if not creds:
        raise HTTPException(401, detail={"code": "auth_required"})
    try:
        p = decode_access_token(creds.credentials)
        realm = "customer" if p.get("role") == "customer" else "creator" if p.get("role") == "content_creator" else ""
        if not realm:
            raise ValueError("affiliate principal required")
        p = require_customer(p) if realm == "customer" else require_creator(p)
        if p.get("type") != "access": raise ValueError("invalid token type")
        return {"user_id": int(p["sub"]), "user_realm": realm}
    except Exception as exc:
        raise HTTPException(401, detail={"code": "invalid_token"}) from exc


def _user_id(principal: dict = Depends(_principal)) -> int:
    return int(principal["user_id"])


def _user_realm(principal: dict = Depends(_principal)) -> str:
    return str(principal["user_realm"])


def _enabled(db: Session) -> ClubSettings:
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.affiliate_enabled:
        raise HTTPException(404, detail={"code": "affiliate_disabled"})
    return cfg


def _wallet_creator_payouts_enabled() -> bool:
    return bool(settings.feature_wallet and settings.feature_wallet_creator)


@router.get("/internal/affiliate/commissions/export")
def export_commissions(after_id: int = 0, limit: int = 300, db: Session = Depends(get_db)):
    """Read-only full-scan feed; nested adjustments make status changes observable on every pass."""
    limit = min(500, max(1, int(limit)))
    rows = (db.query(AffiliateCommission).filter(AffiliateCommission.id > max(0, after_id))
            .order_by(AffiliateCommission.id.asc()).limit(limit + 1).all())
    more = len(rows) > limit
    rows = rows[:limit]
    out = []
    for commission in rows:
        partner = db.get(AffiliatePartner, commission.partner_id)
        adjustments = db.query(AffiliateCommissionAdjustment).filter_by(
            commission_id=commission.id
        ).order_by(AffiliateCommissionAdjustment.id.asc()).all()
        out.append({
            "row_type": "commission",
            "id": commission.id,
            "partner_id": commission.partner_id,
            "creator_user_id": partner.user_id if partner else None,
            "creator_user_realm": partner.user_realm if partner else None,
            "payout_mode": commission.payout_mode,
            "amount_toman": int(commission.amount_toman or 0),
            "status": commission.status,
            "commission_status": commission.status,
            "created_at": commission.created_at.isoformat() if commission.created_at else None,
            "adjustments": [{
                "id": adjustment.id,
                "amount_toman": int(adjustment.amount_toman or 0),
                "status": adjustment.status,
                "reason": adjustment.reason,
            } for adjustment in adjustments],
        })
    return {"rows": out, "next_id": rows[-1].id if rows else max(0, after_id), "more": more}


@router.get("/internal/affiliate/payouts/export")
def export_open_cash_payouts(after_id: int = 0, limit: int = 300, db: Session = Depends(get_db)):
    """Read-only export of legacy cash payout requests that still need settlement."""
    limit = min(500, max(1, int(limit)))
    rows = (db.query(AffiliatePayout)
            .filter(AffiliatePayout.id > max(0, after_id), AffiliatePayout.mode == "cash",
                    AffiliatePayout.status.in_(("requested", "approved", "exported")))
            .order_by(AffiliatePayout.id.asc()).limit(limit + 1).all())
    more = len(rows) > limit
    rows = rows[:limit]
    out = []
    for payout in rows:
        partner = db.get(AffiliatePartner, payout.partner_id)
        legacy_item = db.query(AffiliateCashBatchItem).filter_by(payout_id=payout.id).first()
        out.append({
            "id": payout.id,
            "partner_id": payout.partner_id,
            "creator_user_id": partner.user_id if partner else None,
            "amount_toman": int(payout.amount_toman or 0),
            "status": payout.status,
            "cash_batch_id": legacy_item.batch_id if legacy_item else None,
            "created_at": payout.created_at.isoformat() if payout.created_at else None,
        })
    return {"payouts": out, "next_id": rows[-1].id if rows else max(0, after_id), "more": more}


class ApplyIn(BaseModel):
    kind: str = Field(default="customer", pattern="^(customer|creator|publisher)$")
    age_confirmed: bool


class LinkIn(BaseModel):
    target_path: str = Field(default="/", max_length=500)
    product_id: int | None = Field(default=None, ge=1)
    vendor_id: int | None = Field(default=None, ge=1)


class PayoutIn(BaseModel):
    mode: str = Field(pattern="^(points|cash)$")


@router.post("/club/affiliate/apply")
def apply(body: ApplyIn, user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    if not body.age_confirmed:
        raise HTTPException(422, detail={"code": "age_confirmation_required"})
    if (user_realm == "customer" and body.kind != "customer") or (user_realm == "creator" and body.kind == "customer"):
        raise HTTPException(403, detail={"code": "affiliate_kind_realm_mismatch"})
    row = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id).first()
    if row:
        return {"id": row.id, "status": row.status, "kind": row.kind}
    row = AffiliatePartner(user_realm=user_realm, user_id=user_id, kind=body.kind, age_confirmed_at=datetime.now(timezone.utc))
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "status": row.status, "kind": row.kind}


@router.get("/club/affiliate/me")
def me(user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id).first()
    if not partner: return {"applied": False}
    links = db.query(AffiliateLink).filter_by(partner_id=partner.id).order_by(AffiliateLink.id.desc()).all()
    return {"applied": True, "id": partner.id, "status": partner.status, "kind": partner.kind,
        "payout_mode": partner.payout_mode,
        "links": [{"code": x.code, "target_path": x.target_path, "active": x.active} for x in links]}


@router.post("/club/affiliate/links")
def create_link(body: LinkIn, user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id, status="active").first()
    if not partner: raise HTTPException(403, detail={"code": "affiliate_not_active"})
    path = body.target_path.strip()
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        raise HTTPException(422, detail={"code": "invalid_target_path"})
    if body.vendor_id:
        invite = db.query(AffiliateTargetedInvite).filter_by(
            partner_id=partner.id, vendor_id=body.vendor_id, status="accepted").first()
        if not invite:
            raise HTTPException(403, detail={"code": "vendor_invitation_required"})
    code = secrets.token_urlsafe(8).replace("-", "").replace("_", "")[:12].upper()
    row = AffiliateLink(partner_id=partner.id, code=code, target_path=path,
        product_id=body.product_id, vendor_id=body.vendor_id)
    db.add(row); db.commit()
    return {"code": code, "url": f"/r/{code}", "target_path": path}


class TargetedInviteDecisionIn(BaseModel):
    action: str = Field(pattern="^(accept|decline)$")


def _invite_out(row: AffiliateTargetedInvite) -> dict:
    return {"id": row.id, "vendor_id": row.vendor_id, "scope": row.scope, "scope_id": row.scope_id,
        "rate_bp": row.rate_bp, "terms_text_fa": row.terms_text_fa,
        "starts_at": row.starts_at.isoformat() if row.starts_at else None,
        "ends_at": row.ends_at.isoformat() if row.ends_at else None, "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None}


@router.get("/club/affiliate/invites")
def affiliate_invites(user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id, status="active", kind="creator").first()
    if not partner:
        return []
    rows = db.query(AffiliateTargetedInvite).filter_by(partner_id=partner.id).order_by(
        AffiliateTargetedInvite.id.desc()).limit(200).all()
    return [_invite_out(row) for row in rows]


@router.put("/club/affiliate/invites/{invite_id}")
def respond_affiliate_invite(invite_id: int, body: TargetedInviteDecisionIn,
    user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id, status="active", kind="creator").first()
    if not partner:
        raise HTTPException(403, detail={"code": "affiliate_not_active"})
    row = db.query(AffiliateTargetedInvite).filter_by(id=invite_id, partner_id=partner.id).with_for_update().first()
    if not row:
        raise HTTPException(404, detail={"code": "affiliate_invite_not_found"})
    if row.status != "invited":
        raise HTTPException(409, detail={"code": "affiliate_invite_already_resolved"})
    row.status = "accepted" if body.action == "accept" else "declined"
    row.responded_at = datetime.now(timezone.utc)
    db.commit()
    return _invite_out(row)


@router.get("/r/{code}")
def redirect(code: str, request: Request, db: Session = Depends(get_db)):
    cfg = _enabled(db)
    link = db.query(AffiliateLink).filter_by(code=code, active=True).first()
    if not link: raise HTTPException(404, detail={"code": "affiliate_link_not_found"})
    partner = db.get(AffiliatePartner, link.partner_id)
    if not partner or partner.status != "active": raise HTTPException(404, detail={"code": "affiliate_link_not_found"})
    ua = request.headers.get("user-agent", "")[:512]
    ip = request.client.host if request.client else ""
    secret = settings.internal_api_token or settings.jwt_secret
    digest = lambda s: hashlib.sha256((secret + s).encode()).hexdigest()
    db.add(AffiliateClick(link_id=link.id, ip_hash=digest(ip), ua_hash=digest(ua)))
    visitor = request.cookies.get(AFFILIATE_COOKIE_NAME) or secrets.token_urlsafe(24)
    attribution_days = int(cfg.affiliate_attribution_days or 0)
    if attribution_days <= 0:
        db.commit()
        return RedirectResponse(link.target_path, status_code=302)
    expiry = datetime.now(timezone.utc) + timedelta(days=attribution_days)
    attr = db.query(AffiliateAttribution).filter_by(visitor_key=digest(visitor)).first()
    if attr:
        attr.link_id, attr.partner_id, attr.expires_at = link.id, link.partner_id, expiry
    else:
        db.add(AffiliateAttribution(link_id=link.id, partner_id=link.partner_id,
            visitor_key=digest(visitor), expires_at=expiry))
    db.commit()
    response = RedirectResponse(link.target_path, status_code=302)
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    secure_cookie = forwarded_proto == "https" if forwarded_proto else request.url.scheme == "https"
    response.set_cookie(AFFILIATE_COOKIE_NAME, visitor, max_age=attribution_days * 86400,
        httponly=True, secure=secure_cookie, samesite="lax", path="/")
    return response


@router.get("/internal/club/affiliate/resolve", dependencies=[Depends(_internal)])
def resolve_attribution(visitor: str, user_id: int, db: Session = Depends(get_db)):
    _enabled(db)
    secret = settings.internal_api_token or settings.jwt_secret
    visitor_hash = hashlib.sha256((secret + visitor).encode()).hexdigest()
    now = datetime.now(timezone.utc)
    attribution = db.query(AffiliateAttribution).filter(AffiliateAttribution.visitor_key == visitor_hash,
        AffiliateAttribution.expires_at > now).first()
    if not attribution: return {"affiliate_code": None}
    partner = db.get(AffiliatePartner, attribution.partner_id)
    link = db.get(AffiliateLink, attribution.link_id)
    if not partner or not link or not link.active or partner.status != "active" or partner.user_id == user_id:
        return {"affiliate_code": None}
    attribution.user_id = int(user_id)
    db.commit()
    return {"affiliate_code": link.code}


class TargetedInviteIn(BaseModel):
    partner_id: int = Field(ge=1)
    scope: str = Field(default="all", pattern="^(all|category|product)$")
    scope_id: int | None = Field(default=None, ge=1)
    rate_bp: int = Field(ge=1, le=10000)
    terms_text_fa: str = Field(default="", max_length=2000)
    starts_at: datetime | None = None
    ends_at: datetime | None = None


@router.get("/internal/club/affiliate-creators", dependencies=[Depends(_internal)])
def internal_active_affiliate_creators(db: Session = Depends(get_db)):
    rows = db.query(AffiliatePartner).filter_by(kind="creator", status="active").order_by(
        AffiliatePartner.id.desc()).limit(500).all()
    return [{"partner_id": row.id, "creator_user_id": row.user_id} for row in rows]


def _validate_targeted_invite(body: TargetedInviteIn) -> None:
    if (body.scope == "all") != (body.scope_id is None) or (body.starts_at and body.ends_at and body.ends_at <= body.starts_at):
        raise HTTPException(422, detail={"code": "invalid_affiliate_invite"})


def _validate_targeted_rate(db: Session, partner: AffiliatePartner, rate_bp: int) -> None:
    rates = db.query(AffiliateCategoryRate).filter_by(active=True).all()
    category_bp = max((_rate_bp(row) for row in rates), default=0)
    level = db.get(AffiliateLevel, partner.level_id) if partner.level_id else None
    level_bp = (int(level.bonus_bp or 0) or int(level.bonus_percent or 0) * 100) if level and level.active else 0
    cfg = db.get(ClubSettings, 1)
    direct_bp = max(0, int(cfg.affiliate_direct_bonus_bp or 0)) if cfg else 0
    platform_bp = min(10000, category_bp + level_bp + direct_bp)
    remaining_vendor_bp = 10000 - platform_bp
    if rate_bp > remaining_vendor_bp:
        raise HTTPException(422, detail={
            "code": "targeted_rate_exceeds_vendor_share",
            "message_fa": "نرخ همکاری هدفمند از سهم باقی‌مانده فروشنده بیشتر است",
            "remaining_vendor_rate_bp": remaining_vendor_bp,
        })


@router.get("/internal/club/vendors/{vendor_id}/affiliate-invites", dependencies=[Depends(_internal)])
def internal_vendor_affiliate_invites(vendor_id: int, db: Session = Depends(get_db)):
    rows = db.query(AffiliateTargetedInvite).filter_by(vendor_id=vendor_id).order_by(
        AffiliateTargetedInvite.id.desc()).limit(300).all()
    out = []
    for row in rows:
        partner = db.get(AffiliatePartner, row.partner_id)
        out.append({**_invite_out(row), "partner_id": row.partner_id,
            "creator_user_id": partner.user_id if partner else None,
            "creator_status": partner.status if partner else "missing"})
    return out


@router.post("/internal/club/vendors/{vendor_id}/affiliate-invites", dependencies=[Depends(_internal)])
def internal_create_vendor_affiliate_invite(vendor_id: int, body: TargetedInviteIn, db: Session = Depends(get_db)):
    _enabled(db)
    _validate_targeted_invite(body)
    partner = db.get(AffiliatePartner, body.partner_id)
    if not partner or partner.status != "active" or partner.kind != "creator":
        raise HTTPException(404, detail={"code": "active_creator_not_found"})
    _validate_targeted_rate(db, partner, body.rate_bp)
    existing = db.query(AffiliateTargetedInvite).filter(
        AffiliateTargetedInvite.vendor_id == vendor_id,
        AffiliateTargetedInvite.partner_id == body.partner_id,
        AffiliateTargetedInvite.scope == body.scope,
        AffiliateTargetedInvite.scope_id.is_(None) if body.scope_id is None
        else AffiliateTargetedInvite.scope_id == body.scope_id,
        AffiliateTargetedInvite.status.in_(("invited", "accepted")),
    ).order_by(AffiliateTargetedInvite.id.desc()).first()
    if existing:
        return _invite_out(existing)
    values = body.model_dump(exclude={"partner_id"})
    row = AffiliateTargetedInvite(vendor_id=vendor_id, partner_id=body.partner_id, **values)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _invite_out(row)


@router.get("/club/affiliate/report")
def report(user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id).first()
    if not partner: raise HTTPException(404, detail={"code": "affiliate_not_found"})
    clicks = db.query(func.count(AffiliateClick.id)).join(AffiliateLink, AffiliateLink.id == AffiliateClick.link_id).filter(AffiliateLink.partner_id == partner.id).scalar() or 0
    comms = db.query(AffiliateCommission).filter_by(partner_id=partner.id).order_by(AffiliateCommission.id.desc()).limit(100).all()
    return {"clicks": int(clicks), "commissions": [{"order_id": x.order_id, "base_toman": x.base_toman,
        "rate_percent": x.rate_percent, "rate_bp": x.rate_bp,
        "platform_amount_toman": x.platform_amount_toman, "vendor_amount_toman": x.vendor_amount_toman,
        "amount_toman": x.amount_toman, "status": x.status} for x in comms],
        "pending_toman": sum(x.amount_toman for x in comms if x.status == "pending"),
        "approved_toman": sum(x.amount_toman for x in comms if x.status == "approved")}


@router.put("/club/affiliate/me/payout")
def payout(body: PayoutIn, user_id: int = Depends(_user_id), user_realm: str = Depends(_user_realm), db: Session = Depends(get_db)):
    _enabled(db)
    if body.mode == "cash" and _wallet_creator_payouts_enabled():
        raise HTTPException(409, detail={"code": "wallet_payouts_only", "message_fa": "واریزها از بخش کیف پول انجام می‌شود."})
    partner = db.query(AffiliatePartner).filter_by(user_realm=user_realm, user_id=user_id, status="active").first()
    if not partner: raise HTTPException(403, detail={"code": "affiliate_not_active"})
    commissions = db.query(AffiliateCommission).filter(
        AffiliateCommission.partner_id == partner.id,
        AffiliateCommission.status.in_(["approved", "payout_rejected"]),
    ).all()
    if not commissions: raise HTTPException(409, detail={"code": "no_approved_commissions"})
    total = sum(int(c.amount_toman) for c in commissions)
    row = AffiliatePayout(partner_id=partner.id, mode=body.mode, amount_toman=total)
    db.add(row); db.flush()
    for c in commissions:
        db.add(AffiliatePayoutItem(payout_id=row.id, commission_id=c.id)); c.status = "payout_requested"
    partner.payout_mode = body.mode
    db.commit()
    return {"payout_id": row.id, "amount_toman": total, "mode": body.mode, "status": row.status}


@router.get("/admin/club/affiliate/partners")
def admin_partners(_admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id": p.id, "user_id": p.user_id, "user_realm": p.user_realm, "kind": p.kind, "status": p.status,
             "suspended_reason": p.suspended_reason} for p in db.query(AffiliatePartner).order_by(AffiliatePartner.id.desc()).limit(500)]


class PartnerStatusIn(BaseModel):
    status: str = Field(pattern="^(active|suspended|rejected)$")
    reason: str = Field(default="", max_length=1000)


@router.put("/admin/club/affiliate/partners/{partner_id}")
def admin_partner_status(partner_id: int, body: PartnerStatusIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(AffiliatePartner, partner_id)
    if not row: raise HTTPException(404, detail={"code": "affiliate_not_found"})
    row.status, row.suspended_reason = body.status, body.reason if body.status == "suspended" else ""
    db.commit(); return {"id": row.id, "status": row.status}


@router.get("/admin/club/affiliate/payouts")
def admin_payouts(_admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(AffiliatePayout).order_by(AffiliatePayout.id.desc()).limit(500).all()
    return [{"id": x.id, "partner_id": x.partner_id, "mode": x.mode, "amount_toman": x.amount_toman, "status": x.status} for x in rows]


@router.post("/admin/club/affiliate/payouts/cash-batch.csv")
def export_cash_payout_batch(admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    if _wallet_creator_payouts_enabled():
        raise HTTPException(409, detail={"code": "wallet_payouts_only", "message_fa": "واریزها از بخش کیف پول انجام می‌شود."})
    rows = (db.query(AffiliatePayout).filter_by(mode="cash", status="approved")
        .order_by(AffiliatePayout.id).with_for_update().all())
    if not rows:
        raise HTTPException(409, detail={"code": "no_approved_cash_payouts"})
    batch = AffiliateCashBatch(created_by_admin_id=int(admin.get("sub") or 0) or None)
    db.add(batch)
    db.flush()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["batch_id", "payout_id", "partner_id", "user_id", "amount_toman", "requested_at"])
    for row in rows:
        partner = db.get(AffiliatePartner, row.partner_id)
        db.add(AffiliateCashBatchItem(batch_id=batch.id, payout_id=row.id))
        row.status = "exported"
        writer.writerow([batch.id, row.id, row.partner_id, partner.user_id if partner else "",
                         int(row.amount_toman or 0), row.created_at.isoformat() if row.created_at else ""])
    db.commit()
    filename = f"affiliate-cash-batch-{batch.id}.csv"
    return Response(content="\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})


class AffiliateSettingsIn(BaseModel):
    direct_bonus_bp: int = Field(default=0, ge=0, le=10000)


@router.get("/admin/club/affiliate/settings")
def admin_affiliate_settings(_: dict = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    return {"enabled": bool(cfg and cfg.affiliate_enabled),
            "attribution_days": int(cfg.affiliate_attribution_days or 0) if cfg else 0,
            "direct_bonus_bp": int(cfg.affiliate_direct_bonus_bp or 0) if cfg else 0}


@router.put("/admin/club/affiliate/settings")
def set_affiliate_settings(body: AffiliateSettingsIn, _: dict = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.affiliate_enabled:
        raise HTTPException(409, detail={"code": "affiliate_disabled"})
    cfg.affiliate_direct_bonus_bp = body.direct_bonus_bp
    db.commit()
    return {"direct_bonus_bp": cfg.affiliate_direct_bonus_bp}


class RateIn(BaseModel):
    category_id: int | None = Field(default=None, ge=1)
    rate_percent: int = Field(default=0, ge=0, le=100)
    rate_bp: int = Field(default=0, ge=0, le=10000)
    active: bool = False


@router.put("/admin/club/affiliate/rates/{category_id}")
def set_rate(category_id: int, body: RateIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    key = None if category_id == 0 else category_id
    row = db.query(AffiliateCategoryRate).filter(AffiliateCategoryRate.category_id.is_(None) if key is None
        else AffiliateCategoryRate.category_id == key).first()
    if row is None:
        row = AffiliateCategoryRate(category_id=key); db.add(row)
    row.rate_percent, row.rate_bp, row.active = body.rate_percent, body.rate_bp, body.active
    db.commit(); return {"category_id": row.category_id, "rate_percent": row.rate_percent,
                         "rate_bp": row.rate_bp, "active": row.active}


class LevelIn(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern="^[a-z0-9_-]+$")
    name_fa: str = Field(min_length=1, max_length=80)
    min_orders: int = Field(default=0, ge=0)
    bonus_percent: int = Field(default=0, ge=0, le=100)
    bonus_bp: int = Field(default=0, ge=0, le=10000)
    active: bool = False


@router.put("/admin/club/affiliate/levels/{code}")
def set_level(code: str, body: LevelIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.query(AffiliateLevel).filter_by(code=code).first()
    if row is None:
        row = AffiliateLevel(code=code, name_fa=body.name_fa, min_orders=body.min_orders,
                             bonus_percent=body.bonus_percent, bonus_bp=body.bonus_bp, active=body.active); db.add(row)
    else: row.name_fa, row.min_orders, row.bonus_percent, row.bonus_bp, row.active = (
        body.name_fa, body.min_orders, body.bonus_percent, body.bonus_bp, body.active)
    db.commit(); return {"code": row.code, "name_fa": row.name_fa, "min_orders": row.min_orders,
                         "bonus_percent": row.bonus_percent, "bonus_bp": row.bonus_bp, "active": row.active}


class PayoutStatusIn(BaseModel):
    status: str = Field(pattern="^(approved|paid|rejected)$")


@router.put("/admin/club/affiliate/payouts/{payout_id}")
def set_payout_status(payout_id: int, body: PayoutStatusIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(AffiliatePayout, payout_id)
    if not row: raise HTTPException(404, detail={"code": "payout_not_found"})
    if row.mode == "cash" and _wallet_creator_payouts_enabled():
        raise HTTPException(409, detail={"code": "wallet_payouts_only", "message_fa": "واریزها از بخش کیف پول انجام می‌شود."})
    if row.status not in {"requested", "approved", "exported"}: raise HTTPException(409, detail={"code": "payout_already_resolved"})
    if row.status == "exported" and body.status == "approved":
        raise HTTPException(409, detail={"code": "cash_payout_already_exported"})
    if row.status == "approved" and row.mode == "points":
        raise HTTPException(409, detail={"code": "points_payout_already_credited"})
    if body.status == "paid" and row.mode == "points":
        raise HTTPException(409, detail={"code": "points_payout_uses_approval"})
    if body.status == "approved" and row.mode == "points":
        cfg = _enabled(db)
        points_per_toman = int(cfg.affiliate_points_per_toman or 0)
        if points_per_toman <= 0:
            raise HTTPException(409, detail={"code": "affiliate_points_conversion_not_configured"})
        partner = db.get(AffiliatePartner, row.partner_id)
        if not partner:
            raise HTTPException(409, detail={"code": "affiliate_partner_not_found"})
        from app.points import core
        core.credit(db, partner.user_id, row.amount_toman * points_per_toman, "affiliate",
            "affiliate_payout", row.id, "retail", note="Affiliate payout", actor="admin",
            user_realm=partner.user_realm)
    row.status = body.status
    if body.status in {"approved", "paid", "rejected"}:
        ids = [x.commission_id for x in db.query(AffiliatePayoutItem).filter_by(payout_id=row.id).all()]
        for commission in db.query(AffiliateCommission).filter(AffiliateCommission.id.in_(ids)).all():
            commission.status = ("paid" if body.status == "paid" or (body.status == "approved" and row.mode == "points")
                else ("payout_rejected" if body.status == "rejected" else "payout_requested"))
    db.commit(); return {"id": row.id, "status": row.status}


@router.get("/admin/club/affiliate/adjustments")
def admin_commission_adjustments(_admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    rows = (db.query(AffiliateCommissionAdjustment)
        .filter_by(status="needs_review")
        .order_by(AffiliateCommissionAdjustment.id.asc()).limit(500).all())
    return [{"id": x.id, "commission_id": x.commission_id, "amount_toman": x.amount_toman,
        "reason": x.reason, "status": x.status, "created_at": x.created_at.isoformat() if x.created_at else None}
        for x in rows]


class AdjustmentStatusIn(BaseModel):
    status: str = Field(pattern="^(accepted|dismissed)$")


@router.put("/admin/club/affiliate/adjustments/{adjustment_id}")
def resolve_commission_adjustment(adjustment_id: int, body: AdjustmentStatusIn,
    _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(AffiliateCommissionAdjustment, adjustment_id)
    if not row:
        raise HTTPException(404, detail={"code": "affiliate_adjustment_not_found"})
    if row.status != "needs_review":
        raise HTTPException(409, detail={"code": "affiliate_adjustment_already_resolved"})
    row.status = body.status
    row.resolved_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": row.id, "status": row.status}

