"""Affiliate application, first-party attribution, reports and payout requests."""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.points.models import (AffiliateAttribution, AffiliateClick, AffiliateCommission, AffiliateLink,
    AffiliatePartner, AffiliatePayout, AffiliatePayoutItem, AffiliateCategoryRate, AffiliateLevel, ClubAccount, ClubLedger, ClubSettings)
from app.admin import require_admin

router = APIRouter(tags=["affiliate"])
bearer = HTTPBearer(auto_error=False)


def _user_id(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> int:
    if not creds:
        raise HTTPException(401, detail={"code": "auth_required"})
    try:
        p = jwt.decode(creds.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if p.get("type") != "access": raise ValueError("invalid token type")
        return int(p["sub"])
    except Exception as exc:
        raise HTTPException(401, detail={"code": "invalid_token"}) from exc


def _enabled(db: Session) -> ClubSettings:
    cfg = db.get(ClubSettings, 1)
    if not cfg or not cfg.affiliate_enabled:
        raise HTTPException(404, detail={"code": "affiliate_disabled"})
    return cfg


def _internal(request: Request):
    import hmac
    expected = settings.internal_api_token.strip()
    presented = request.headers.get("X-Internal-Token", "").strip()
    if not expected or not presented or not hmac.compare_digest(expected.encode(), presented.encode()):
        raise HTTPException(403, detail="Forbidden")


def _internal(request: Request):
    import hmac
    expected = settings.internal_api_token.strip()
    presented = request.headers.get("X-Internal-Token", "").strip()
    if not expected or not presented or not hmac.compare_digest(expected.encode(), presented.encode()):
        raise HTTPException(403, detail="Forbidden")


def _internal(request: Request):
    import hmac
    expected = settings.internal_api_token.strip()
    presented = request.headers.get("X-Internal-Token", "").strip()
    if not expected or not presented or not hmac.compare_digest(expected.encode(), presented.encode()):
        raise HTTPException(403, detail="Forbidden")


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
def apply(body: ApplyIn, user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _enabled(db)
    if not body.age_confirmed:
        raise HTTPException(422, detail={"code": "age_confirmation_required"})
    row = db.query(AffiliatePartner).filter_by(user_id=user_id).first()
    if row:
        return {"id": row.id, "status": row.status, "kind": row.kind}
    row = AffiliatePartner(user_id=user_id, kind=body.kind, age_confirmed_at=datetime.now(timezone.utc))
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "status": row.status, "kind": row.kind}


@router.get("/club/affiliate/me")
def me(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_id=user_id).first()
    if not partner: return {"applied": False}
    links = db.query(AffiliateLink).filter_by(partner_id=partner.id).order_by(AffiliateLink.id.desc()).all()
    return {"applied": True, "id": partner.id, "status": partner.status, "kind": partner.kind,
        "payout_mode": partner.payout_mode,
        "links": [{"code": x.code, "target_path": x.target_path, "active": x.active} for x in links]}


@router.post("/club/affiliate/links")
def create_link(body: LinkIn, user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_id=user_id, status="active").first()
    if not partner: raise HTTPException(403, detail={"code": "affiliate_not_active"})
    path = body.target_path.strip()
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        raise HTTPException(422, detail={"code": "invalid_target_path"})
    code = secrets.token_urlsafe(8).replace("-", "").replace("_", "")[:12].upper()
    row = AffiliateLink(partner_id=partner.id, code=code, target_path=path,
        product_id=body.product_id, vendor_id=body.vendor_id)
    db.add(row); db.commit()
    return {"code": code, "url": f"/club/r/{code}", "target_path": path}


@router.get("/r/{code}")
@router.get("/club/r/{code}")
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
    visitor = request.cookies.get("dkh_aff") or secrets.token_urlsafe(24)
    expiry = datetime.now(timezone.utc) + timedelta(days=max(1, min(90, int(cfg.affiliate_attribution_days or 30))))
    attr = db.query(AffiliateAttribution).filter_by(visitor_key=digest(visitor)).first()
    if attr:
        attr.link_id, attr.partner_id, attr.expires_at = link.id, link.partner_id, expiry
    else:
        db.add(AffiliateAttribution(link_id=link.id, partner_id=link.partner_id,
            visitor_key=digest(visitor), expires_at=expiry))
    db.commit()
    response = RedirectResponse(link.target_path, status_code=302)
    response.set_cookie("dkh_aff", visitor, max_age=max(86400, min(90, int(cfg.affiliate_attribution_days or 30)) * 86400),
        httponly=True, secure=True, samesite="lax", path="/")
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


@router.get("/club/affiliate/report")
def report(user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_id=user_id).first()
    if not partner: raise HTTPException(404, detail={"code": "affiliate_not_found"})
    clicks = db.query(func.count(AffiliateClick.id)).join(AffiliateLink, AffiliateLink.id == AffiliateClick.link_id).filter(AffiliateLink.partner_id == partner.id).scalar() or 0
    comms = db.query(AffiliateCommission).filter_by(partner_id=partner.id).order_by(AffiliateCommission.id.desc()).limit(100).all()
    return {"clicks": int(clicks), "commissions": [{"order_id": x.order_id, "base_toman": x.base_toman,
        "rate_percent": x.rate_percent, "amount_toman": x.amount_toman, "status": x.status} for x in comms],
        "pending_toman": sum(x.amount_toman for x in comms if x.status == "pending"),
        "approved_toman": sum(x.amount_toman for x in comms if x.status == "approved")}


@router.put("/club/affiliate/me/payout")
def payout(body: PayoutIn, user_id: int = Depends(_user_id), db: Session = Depends(get_db)):
    _enabled(db)
    partner = db.query(AffiliatePartner).filter_by(user_id=user_id, status="active").first()
    if not partner: raise HTTPException(403, detail={"code": "affiliate_not_active"})
    commissions = db.query(AffiliateCommission).filter_by(partner_id=partner.id, status="approved").all()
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
    return [{"id": p.id, "user_id": p.user_id, "kind": p.kind, "status": p.status,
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


class RateIn(BaseModel):
    category_id: int | None = Field(default=None, ge=1)
    rate_percent: int = Field(ge=0, le=100)
    active: bool = True


@router.put("/admin/club/affiliate/rates/{category_id}")
def set_rate(category_id: int, body: RateIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    key = None if category_id == 0 else category_id
    row = db.query(AffiliateCategoryRate).filter(AffiliateCategoryRate.category_id.is_(None) if key is None
        else AffiliateCategoryRate.category_id == key).first()
    if row is None:
        row = AffiliateCategoryRate(category_id=key, rate_percent=body.rate_percent, active=body.active); db.add(row)
    else: row.rate_percent, row.active = body.rate_percent, body.active
    db.commit(); return {"category_id": row.category_id, "rate_percent": row.rate_percent, "active": row.active}


class LevelIn(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern="^[a-z0-9_-]+$")
    name_fa: str = Field(min_length=1, max_length=80)
    min_orders: int = Field(default=0, ge=0)
    bonus_percent: int = Field(default=0, ge=0, le=100)
    active: bool = True


@router.put("/admin/club/affiliate/levels/{code}")
def set_level(code: str, body: LevelIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.query(AffiliateLevel).filter_by(code=code).first()
    if row is None:
        row = AffiliateLevel(code=code, name_fa=body.name_fa, min_orders=body.min_orders,
                             bonus_percent=body.bonus_percent, active=body.active); db.add(row)
    else: row.name_fa, row.min_orders, row.bonus_percent, row.active = body.name_fa, body.min_orders, body.bonus_percent, body.active
    db.commit(); return {"code": row.code, "name_fa": row.name_fa, "min_orders": row.min_orders,
                         "bonus_percent": row.bonus_percent, "active": row.active}


class PayoutStatusIn(BaseModel):
    status: str = Field(pattern="^(approved|paid|rejected)$")


@router.put("/admin/club/affiliate/payouts/{payout_id}")
def set_payout_status(payout_id: int, body: PayoutStatusIn, _admin: dict = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(AffiliatePayout, payout_id)
    if not row: raise HTTPException(404, detail={"code": "payout_not_found"})
    if row.status not in {"requested", "approved"}: raise HTTPException(409, detail={"code": "payout_already_resolved"})
    if body.status == "paid" and row.mode == "points":
        raise HTTPException(409, detail={"code": "points_payout_uses_approval"})
    if body.status == "approved" and row.mode == "points":
        partner = db.get(AffiliatePartner, row.partner_id)
        cfg = _enabled(db)
        points = row.amount_toman * max(1, int(cfg.affiliate_points_per_toman or 1))
        account = db.get(ClubAccount, partner.user_id)
        if not account: account = ClubAccount(user_id=partner.user_id, balance_cache=0); db.add(account); db.flush()
        account.balance_cache = int(account.balance_cache or 0) + points
        db.add(ClubLedger(user_id=partner.user_id, kind="affiliate", channel="retail", points=points,
            ref_type="affiliate_payout", ref_id=row.id, note="پاداش همکار فروش", actor="admin"))
    row.status = body.status
    if body.status in {"approved", "paid", "rejected"}:
        ids = [x.commission_id for x in db.query(AffiliatePayoutItem).filter_by(payout_id=row.id).all()]
        for commission in db.query(AffiliateCommission).filter(AffiliateCommission.id.in_(ids)).all():
            commission.status = "paid" if body.status == "paid" or (body.status == "approved" and row.mode == "points") else ("approved" if body.status == "rejected" else "payout_requested")
    db.commit(); return {"id": row.id, "status": row.status}

