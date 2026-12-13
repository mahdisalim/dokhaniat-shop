"""Anonymous daily counters for the taste tests and hookah builder."""
from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict, deque
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.security import require_admin
from app.taste.models import TasteBuilderEventDaily


public_router = APIRouter(prefix="/taste-builder", tags=["taste-builder-events"])
admin_router = APIRouter(
    prefix="/admin/taste-builder", tags=["taste-builder-events-admin"],
    dependencies=[Depends(require_admin)],
)

EVENT_RATE_LIMIT = 60
EVENT_RATE_WINDOW_SECONDS = 60
_event_rate_lock = threading.Lock()
_event_rate: OrderedDict[bytes, deque[float]] = OrderedDict()

EventName = Literal[
    "builder_start", "slot_view", "pick", "warning", "substitute", "add_all", "save", "share_open",
    "taste_start", "answer", "result", "to_specialized", "to_builder", "retake", "delete",
]
EntryKey = Literal["home", "category", "product", "menu", "test_page", "profile", "direct", "ready_set", "builder"]
class EventTrack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: EventName
    test_key: str | None = Field(default=None, max_length=32, pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    entry_key: EntryKey | None = None
    question_key: str | None = Field(default=None, max_length=48, pattern=r"^[a-z][a-z0-9_-]{0,47}$")
    slot_key: str | None = Field(default=None, max_length=64, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    warning_code: str | None = Field(default=None, max_length=32, pattern=r"^[a-z][a-z0-9_-]{0,31}$")

    @model_validator(mode="after")
    def validate_context(self):
        if self.event == "taste_start" and (not self.test_key or not self.entry_key):
            raise ValueError("taste_start needs test_key and entry_key")
        if self.event == "answer" and (not self.test_key or not self.question_key):
            raise ValueError("answer needs test_key and question_key")
        if self.event in {"result", "to_specialized", "to_builder", "retake", "delete"} and not self.test_key:
            raise ValueError("taste event needs test_key")
        if self.event in {"slot_view", "pick", "substitute"} and not self.slot_key:
            raise ValueError("builder event needs slot_key")
        if self.event == "warning" and not self.warning_code:
            raise ValueError("warning needs warning_code")
        return self


def _bucket(payload: EventTrack) -> dict:
    values = payload.model_dump(exclude={"event"}, exclude_none=True)
    # Keys are fixed schema fields and values are validated, compact tokens only.
    return {key: values.get(key, "") for key in (
        "test_key", "entry_key", "question_key", "slot_key", "warning_code"
    )}


def _enforce_event_rate_limit(request: Request) -> None:
    peer = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
    key = hashlib.sha256(peer.strip().encode("utf-8")[:128]).digest()
    now = time.monotonic()
    retry_after = 0
    with _event_rate_lock:
        while _event_rate:
            oldest_key, oldest = next(iter(_event_rate.items()))
            while oldest and oldest[0] <= now - EVENT_RATE_WINDOW_SECONDS:
                oldest.popleft()
            if oldest:
                break
            _event_rate.pop(oldest_key, None)

        bucket = _event_rate.setdefault(key, deque())
        while bucket and bucket[0] <= now - EVENT_RATE_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= EVENT_RATE_LIMIT:
            retry_after = max(1, int(EVENT_RATE_WINDOW_SECONDS - (now - bucket[0])) + 1)
        else:
            bucket.append(now)
        _event_rate.move_to_end(key)
        while len(_event_rate) > 10000:
            _event_rate.popitem(last=False)

    if retry_after:
        message = "تعداد رویدادهای ثبت‌شده بیش از حد مجاز است؛ کمی بعد دوباره تلاش کنید."
        raise HTTPException(
            status_code=429,
            detail={"code": "rate_limited", "message_fa": message, "retry_after": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


@public_router.post("/events", status_code=202)
def track_event(payload: EventTrack, request: Request, db: Session = Depends(get_db)):
    builder_events = {"builder_start", "slot_view", "pick", "warning", "substitute", "add_all", "save", "share_open"}
    enabled = settings.feature_hookah_builder if payload.event in builder_events else settings.feature_taste_test
    if not enabled:
        raise HTTPException(status_code=404, detail="Feature is disabled")
    _enforce_event_rate_limit(request)

    day = datetime.now(timezone.utc).date()
    bucket = _bucket(payload)
    filters = {
        "day": day, "event_name": payload.event,
        **{key: value or "" for key, value in bucket.items()},
    }
    changed = db.query(TasteBuilderEventDaily).filter_by(**filters).update(
        {"count": TasteBuilderEventDaily.count + 1}, synchronize_session=False
    )
    if changed:
        db.commit()
        return {"accepted": True}

    db.add(TasteBuilderEventDaily(**filters, count=1))
    try:
        db.commit()
    except IntegrityError:
        # Another request may have created the same daily bucket concurrently.
        db.rollback()
        db.query(TasteBuilderEventDaily).filter_by(**filters).update(
            {"count": TasteBuilderEventDaily.count + 1}, synchronize_session=False
        )
        db.commit()
    return {"accepted": True}


@admin_router.get("/events")
def event_report(
    from_day: date | None = None,
    to_day: date | None = None,
    event: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=250, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = db.query(TasteBuilderEventDaily)
    if from_day is not None:
        query = query.filter(TasteBuilderEventDaily.day >= from_day)
    if to_day is not None:
        query = query.filter(TasteBuilderEventDaily.day <= to_day)
    if event:
        query = query.filter(TasteBuilderEventDaily.event_name == event)
    summary = (query.with_entities(TasteBuilderEventDaily.event_name, func.sum(TasteBuilderEventDaily.count))
               .group_by(TasteBuilderEventDaily.event_name).order_by(TasteBuilderEventDaily.event_name).all())
    rows = (query.order_by(TasteBuilderEventDaily.day.desc(), TasteBuilderEventDaily.event_name,
                           TasteBuilderEventDaily.count.desc())
            .offset(offset).limit(limit).all())
    return {
        "summary": [{"event": name, "count": int(count or 0)} for name, count in summary],
        "items": [{
            "day": row.day.isoformat(), "event": row.event_name, "count": int(row.count),
            "test_key": row.test_key or None, "entry_key": row.entry_key or None,
            "question_key": row.question_key or None, "slot_key": row.slot_key or None,
            "warning_code": row.warning_code or None,
        } for row in rows],
        "offset": offset, "limit": limit,
        "total_count": int(query.count()),
        "privacy": "Only daily event counts and validated configuration keys are stored; answers and visitor identifiers are never accepted.",
    }
