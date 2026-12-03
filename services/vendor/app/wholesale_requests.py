"""Seller wholesale inbox projection. All reads of private files and writes go through Orders."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app import core
from app.config import settings
from app.db import get_db
from app.internal_auth import internal_headers
from app.main import require_approved, wholesale_enabled
from app.models import VendorNotification, VendorProfile, VendorWholesaleRequest

router = APIRouter()


def apply_snapshot(db: Session, sequence: int, snapshot: dict) -> bool:
    access_id, vendor_id = int(snapshot["id"]), int(snapshot["vendor_id"])
    if sequence <= 0:
        raise HTTPException(422, "Missing event sequence")
    statement = select(VendorProfile.id).where(VendorProfile.catalog_vendor_id == vendor_id)
    profile_id = db.scalar(statement)
    if profile_id is None:
        return False
    values = {key: snapshot[key] for key in (
        "id", "vendor_id", "business_name", "business_type", "city", "status", "requested_at", "updated_at",
        "profile_updated",
    )}
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    write = insert(VendorWholesaleRequest).values(
        access_id=access_id, catalog_vendor_id=vendor_id, event_sequence=sequence,
        status=values["status"], snapshot_json=json.dumps(values, ensure_ascii=False),
    )
    result = db.execute(write.on_conflict_do_update(
        index_elements=[VendorWholesaleRequest.access_id],
        set_={"event_sequence": write.excluded.event_sequence,
              "snapshot_json": write.excluded.snapshot_json, "status": write.excluded.status},
        where=(VendorWholesaleRequest.catalog_vendor_id == vendor_id)
        & (VendorWholesaleRequest.event_sequence < sequence),
    ))
    if result.rowcount and snapshot.get("new_request") and values["status"] == "requested":
        notice = insert(VendorNotification).values(
            profile_id=profile_id, event="wholesale_request_new", group="orders",
            title_fa="درخواست خرید عمده", body_fa=values["business_name"],
            link="/orders/wholesale-buyers", dedupe_key=f"wholesale_request_new:{sequence}",
            channels="in_app",
        )
        db.execute(notice.on_conflict_do_nothing(index_elements=["profile_id", "dedupe_key"]))
    return bool(result.rowcount)


def seller(profile: VendorProfile = Depends(require_approved)) -> VendorProfile:
    if not wholesale_enabled():
        raise HTTPException(404, {"code": "wholesale_off", "message_fa": "فروش عمده فعال نیست"})
    return profile


@router.get("/wholesale-requests")
def inbox(status: Literal["requested", "approved", "rejected", "suspended", "withdrawn"] | None = None,
          profile: VendorProfile = Depends(seller), db: Session = Depends(get_db)):
    query = select(VendorWholesaleRequest).where(VendorWholesaleRequest.catalog_vendor_id == profile.catalog_vendor_id)
    if status:
        query = query.where(VendorWholesaleRequest.status == status)
    return [json.loads(row.snapshot_json) for row in db.scalars(query.order_by(
        VendorWholesaleRequest.event_sequence.desc(),
    ).limit(200))]


@router.get("/wholesale-requests/{access_id}")
def detail(access_id: int, profile: VendorProfile = Depends(seller)):
    return core.orders("GET", f"/internal/wholesale-access/{access_id}",
                       params={"vendor_id": profile.catalog_vendor_id})


class DecisionInput(BaseModel):
    action: Literal["approve", "reject", "suspend", "reactivate"]
    reason: str | None = Field(default=None, max_length=500)


@router.post("/wholesale-requests/{access_id}/decision")
def decide(access_id: int, body: DecisionInput, profile: VendorProfile = Depends(seller)):
    code, data = core.request("POST", settings.orders_service_url, f"/internal/wholesale-access/{access_id}/decision",
                              json={**body.model_dump(), "vendor_id": profile.catalog_vendor_id,
                                    "actor_user_id": profile.user_id})
    if code != 200:
        raise HTTPException(code if code < 500 else 502, data.get("detail") if isinstance(data, dict) else None)
    return data


@router.get("/wholesale-requests/{access_id}/documents/{document_id}")
def document(access_id: int, document_id: int, profile: VendorProfile = Depends(seller)):
    path = f"/internal/wholesale-access/{access_id}/documents/{document_id}/file"
    try:
        result = httpx.get(settings.orders_service_url.rstrip("/") + path, headers=internal_headers(),
                           params={"vendor_id": profile.catalog_vendor_id, "actor_user_id": profile.user_id},
                           timeout=settings.core_timeout_sec)
    except httpx.HTTPError as exc:
        raise HTTPException(502, "پرونده در دسترس نیست") from exc
    if result.status_code != 200:
        raise HTTPException(result.status_code if result.status_code < 500 else 502, "پرونده در دسترس نیست")
    return Response(result.content, media_type=result.headers.get("content-type", "application/octet-stream"),
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'none'; sandbox"})
