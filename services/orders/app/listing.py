"""Shared admin list windowing (#36): date filters + keyset (cursor) pagination + CSV.

Lists keep returning a plain JSON array (so older clients keep working). Paging data
travels in response headers:
  X-Total-Count  rows matching the filters (before paging)
  X-Next-Cursor  pass back as ?before_id=... for the next (older) page; absent on the last page
Dates are Gregorian ``YYYY-MM-DD`` (the admin <input type=date>), interpreted in Tehran time;
``date_to`` is inclusive.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException, Response
from fastapi.responses import StreamingResponse

TEHRAN = timezone(timedelta(hours=3, minutes=30))
MAX_LIMIT = 500


def _day(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        raise HTTPException(422, f"{field}: تاریخ نامعتبر (YYYY-MM-DD)")


def date_bounds(date_from: str | None, date_to: str | None) -> tuple[datetime | None, datetime | None]:
    d1, d2 = _day(date_from, "date_from"), _day(date_to, "date_to")
    start = datetime.combine(d1, time.min, TEHRAN).astimezone(timezone.utc) if d1 else None
    end = datetime.combine(d2 + timedelta(days=1), time.min, TEHRAN).astimezone(timezone.utc) if d2 else None
    if start and end and end <= start:
        raise HTTPException(422, "بازه‌ی تاریخ نامعتبر است")
    return start, end


def filter_dates(query, created_col, date_from: str | None, date_to: str | None):
    start, end = date_bounds(date_from, date_to)
    if start is not None:
        query = query.filter(created_col >= start)
    if end is not None:
        query = query.filter(created_col < end)
    return query


def page(query, id_col, *, before_id: int | None, limit: int | None, default_limit: int, response: Response | None):
    """Newest first by id; returns rows and sets the paging headers."""
    lim = max(1, min(int(limit or default_limit), MAX_LIMIT))
    total = query.enable_eagerloads(False).order_by(None).count()
    if before_id:
        query = query.filter(id_col < int(before_id))
    rows = query.order_by(id_col.desc()).limit(lim + 1).all()
    more = len(rows) > lim
    rows = rows[:lim]
    if response is not None:
        response.headers["X-Total-Count"] = str(total)
        if more and rows:
            response.headers["X-Next-Cursor"] = str(getattr(rows[-1], id_col.key))
        response.headers["Access-Control-Expose-Headers"] = "X-Total-Count, X-Next-Cursor"
    return rows


def csv_response(filename: str, header: list[str], rows) -> StreamingResponse:
    """UTF-8 with BOM so Excel opens Persian text correctly."""
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(["" if v is None else _safe(v) for v in r])
    data = buf.getvalue().encode("utf-8")
    return StreamingResponse(
        iter([data]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


def _safe(v):
    # Neutralise spreadsheet formula injection (=, +, -, @ at the start of text cells).
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def iso_tehran(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TEHRAN).strftime("%Y-%m-%d %H:%M")
