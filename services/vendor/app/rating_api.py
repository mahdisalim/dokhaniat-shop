"""Expose scores and review flags to the authenticated seller."""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app import core
from app.db import get_db
from app.main import require_approved
from app.models import VendorProfile, VendorScoreSnapshot

router = APIRouter()


def apply_snapshot(db: Session, sequence: int, data: dict) -> bool:
    vendor_id = int(data["vendor_id"])
    if sequence <= 0:
        raise HTTPException(422, "Missing event sequence")
    if not db.scalar(select(VendorProfile.id).where(VendorProfile.catalog_vendor_id == vendor_id)):
        return False
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    write = insert(VendorScoreSnapshot).values(vendor_id=vendor_id, event_sequence=sequence,
                                               payload_json=json.dumps(data, ensure_ascii=False))
    result = db.execute(write.on_conflict_do_update(
        index_elements=[VendorScoreSnapshot.vendor_id],
        set_={"payload_json": write.excluded.payload_json, "event_sequence": write.excluded.event_sequence},
        where=VendorScoreSnapshot.event_sequence < sequence,
    ))
    return bool(result.rowcount)


@router.get("/me/score")
def score(profile: VendorProfile = Depends(require_approved), db: Session = Depends(get_db)):
    row = db.get(VendorScoreSnapshot, profile.catalog_vendor_id)
    return json.loads(row.payload_json) if row else None


@router.get("/me/score/details")
def score_details(profile: VendorProfile = Depends(require_approved)):
    return core.orders("GET", f"/internal/vendors/{profile.catalog_vendor_id}/score-details")


@router.get("/me/reviews")
def list_reviews(profile: VendorProfile = Depends(require_approved)):
    return core.orders("GET", f"/internal/vendors/{profile.catalog_vendor_id}/reviews")


class FlagInput(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/me/reviews/{review_id}/flag")
def flag_review(review_id: int, body: FlagInput, profile: VendorProfile = Depends(require_approved)):
    return core.orders("POST", f"/internal/reviews/{review_id}/flag", json={
        "vendor_id": profile.catalog_vendor_id, "actor_user_id": profile.user_id, "reason": body.reason,
    })
