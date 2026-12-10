"""Authenticated vendor-facing proxy for club plans and member pricing."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from app import core
from app.config import settings
from app.main import require_approved
from app.models import VendorProfile

router = APIRouter()


def _vendor_id(profile: VendorProfile) -> int:
    return int(profile.catalog_vendor_id)


@router.get("/club/plans")
def plans(_: VendorProfile = Depends(require_approved)):
    return core.call("GET", settings.club_service_url, "/internal/club/vendor-plans")


@router.get("/club/status")
def status(_: VendorProfile = Depends(require_approved)):
    return core.call("GET", settings.club_service_url, "/internal/club/vendor-program/status")


@router.get("/club")
def summary(profile: VendorProfile = Depends(require_approved)):
    return core.call("GET", settings.club_service_url,
        f"/internal/club/vendors/{_vendor_id(profile)}/summary")


@router.put("/club/member-program")
def member_program(body: dict = Body(...), profile: VendorProfile = Depends(require_approved)):
    return core.call("PUT", settings.club_service_url,
        f"/internal/club/vendors/{_vendor_id(profile)}/member-program", json=body)


@router.get("/club/member-program")
def get_member_program(profile: VendorProfile = Depends(require_approved)):
    return core.call("GET", settings.club_service_url,
        f"/internal/club/vendors/{_vendor_id(profile)}/member-program")


@router.post("/club/plans/checkout")
def checkout(body: dict = Body(...), profile: VendorProfile = Depends(require_approved)):
    payload = {**body, "vendor_id": _vendor_id(profile), "payer_user_id": profile.user_id}
    return core.call("POST", settings.club_service_url,
        f"/internal/club/vendors/{_vendor_id(profile)}/plan-checkout", json=payload, ok=(200, 201))


@router.get("/club/affiliate-invites")
def affiliate_invites(profile: VendorProfile = Depends(require_approved)):
    return core.call("GET", settings.club_service_url,
        f"/internal/club/vendors/{_vendor_id(profile)}/affiliate-invites")


@router.get("/club/affiliate-creators")
def affiliate_creators(_: VendorProfile = Depends(require_approved)):
    return core.call("GET", settings.club_service_url, "/internal/club/affiliate-creators")


@router.post("/club/affiliate-invites")
def create_affiliate_invite(body: dict = Body(...), profile: VendorProfile = Depends(require_approved)):
    return core.call("POST", settings.club_service_url,
        f"/internal/club/vendors/{_vendor_id(profile)}/affiliate-invites", json=body, ok=(200, 201))
