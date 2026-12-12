"""Admin proxy for the internal notifications service.

The notifications service is never exposed through nginx. The admin panel calls
these /admin/notify/* routes on orders (admin JWT required, admin host only);
orders forwards them with the internal token. Template and recipient changes
are written to the orders audit log.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import notif_client
from app.admin_ext import _audit
from app.db import get_db
from app.security import require_admin

router = APIRouter(prefix="/admin/notify", tags=["admin-notifications"])

MSG_DOWN = {"message_fa": "سرویس اعلان‌ها در دسترس نیست", "code": "notifications_unavailable"}


def _forward(method: str, path: str, *, json: dict | None = None, params: dict | None = None):
    try:
        r = notif_client.admin_call(method, path, json=json, params=params)
    except Exception:
        raise HTTPException(503, MSG_DOWN)
    try:
        data = r.json()
    except ValueError:
        data = {"detail": r.text[:300]}
    if r.status_code >= 400:
        return JSONResponse(status_code=r.status_code, content=data)
    return data


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@router.get("/status")
def status(_: dict = Depends(require_admin)):
    return _forward("GET", "/status")


@router.get("/events")
def events(_: dict = Depends(require_admin)):
    return _forward("GET", "/events")


@router.get("/messages")
def messages(request: Request, _: dict = Depends(require_admin)):
    allowed = {"status", "event", "channel", "q", "before_id", "limit"}
    params = {k: v for k, v in request.query_params.items() if k in allowed and v != ""}
    return _forward("GET", "/messages", params=params)


@router.post("/messages/expire-stale")
def expire_stale(payload: dict, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    body = {k: payload[k] for k in ("older_than_hours", "statuses", "dry_run") if k in payload}
    out = _forward("POST", "/messages/expire-stale", json=body)
    if not isinstance(out, JSONResponse) and body.get("dry_run") is False:
        _audit(db, admin, "notify_expire_stale", "notification", "stale", None,
               {"count": out.get("count"), "older_than_hours": out.get("older_than_hours"), "statuses": out.get("statuses")}, ip=_ip(request))
        db.commit()
    return out


@router.get("/messages/{message_id}")
def message(message_id: int, _: dict = Depends(require_admin)):
    return _forward("GET", f"/messages/{message_id}")


@router.post("/messages/{message_id}/retry")
def retry(message_id: int, _: dict = Depends(require_admin)):
    return _forward("POST", f"/messages/{message_id}/retry")




@router.post("/test")
def test_send(payload: dict, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    body = {k: payload.get(k) for k in ("channel", "address", "event", "message") if payload.get(k) is not None}
    out = _forward("POST", "/test", json=body)
    if not isinstance(out, JSONResponse):
        _audit(db, admin, "notify_test", "notification", out.get("id", ""), None,
               {"channel": body.get("channel"), "event": body.get("event", "test"), "status": out.get("status")}, ip=_ip(request))
        db.commit()
    return out


@router.get("/templates")
def templates(_: dict = Depends(require_admin)):
    return _forward("GET", "/templates")


@router.post("/templates/{event}/preview")
def preview(event: str, payload: dict, _: dict = Depends(require_admin)):
    return _forward("POST", f"/templates/{event}/preview", json=payload)


@router.put("/templates/{event}/{channel}")
def template_put(event: str, channel: str, payload: dict, request: Request,
                 db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    body = {k: payload.get(k) for k in ("enabled", "subject", "body_text", "body_html") if k in payload}
    body["updated_by"] = str(admin.get("email") or admin.get("sub") or "")
    out = _forward("PUT", f"/templates/{event}/{channel}", json=body)
    if not isinstance(out, JSONResponse):
        _audit(db, admin, "notify_template_update", "notification_template", f"{event}:{channel}", None,
               {"enabled": body.get("enabled")}, ip=_ip(request))
        db.commit()
    return out


@router.delete("/templates/{event}/{channel}")
def template_reset(event: str, channel: str, request: Request,
                   db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    out = _forward("DELETE", f"/templates/{event}/{channel}")
    if not isinstance(out, JSONResponse):
        _audit(db, admin, "notify_template_reset", "notification_template", f"{event}:{channel}", ip=_ip(request))
        db.commit()
    return out


@router.get("/recipients")
def recipients(_: dict = Depends(require_admin)):
    return _forward("GET", "/recipients")


@router.post("/recipients")
def recipient_add(payload: dict, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    out = _forward("POST", "/recipients", json=payload)
    if not isinstance(out, JSONResponse):
        _audit(db, admin, "notify_recipient_add", "notification_recipient", out.get("id", ""), None,
               {"channel": out.get("channel"), "address": out.get("address"), "events": out.get("events")}, ip=_ip(request))
        db.commit()
    return out


@router.patch("/recipients/{rid}")
def recipient_patch(rid: int, payload: dict, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    out = _forward("PATCH", f"/recipients/{rid}", json=payload)
    if not isinstance(out, JSONResponse):
        _audit(db, admin, "notify_recipient_update", "notification_recipient", rid, None,
               {"enabled": out.get("enabled"), "events": out.get("events")}, ip=_ip(request))
        db.commit()
    return out


@router.delete("/recipients/{rid}")
def recipient_delete(rid: int, request: Request, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    out = _forward("DELETE", f"/recipients/{rid}")
    if not isinstance(out, JSONResponse):
        _audit(db, admin, "notify_recipient_delete", "notification_recipient", rid, ip=_ip(request))
        db.commit()
    return out
