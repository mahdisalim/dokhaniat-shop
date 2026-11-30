"""Receive catalog product deletion notifications idempotently."""

import hmac
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.models import Decision, Video

router = APIRouter()


class PlacementChange(BaseModel):
    video_id: int
    product_id: int


@router.post("/internal/placements/changed")
def changed(
    body: PlacementChange,
    db: Session = Depends(get_db),
    token: str = Header(default="", alias="X-Internal-Token"),
):
    if not settings.internal_api_token or not hmac.compare_digest(
        token.encode(), settings.internal_api_token.encode()
    ):
        raise HTTPException(403)
    v = db.scalar(
        select(Video)
        .where(
            Video.public_id == body.video_id,
            Video.primary_product_id == body.product_id,
            Video.status == "approved",
        )
        .with_for_update()
    )
    if v:
        reason = (
            f"کالای اصلی این ویدیو حذف شد؛ کالای دیگری انتخاب کنید ({body.product_id})"
        )
        old = db.scalar(
            select(Decision.id).where(
                Decision.entity == "videos",
                Decision.entity_id == v.id,
                Decision.action == "product_removed",
                Decision.reason == reason,
            )
        )
        if not old:
            db.add(
                Decision(
                    entity="videos",
                    entity_id=v.id,
                    action="product_removed",
                    actor=0,
                    reason=reason,
                )
            )
        db.commit()
    return {"ok": True}
