"""Shared-secret guard for service-to-service /internal/* routes.

The gateway already returns 404 for /api/<svc>/internal/ publicly; this is
defense in depth. Every /internal/* request must carry X-Internal-Token equal
to INTERNAL_API_TOKEN. If the token is not configured, internal routes are
closed (fail-closed), never open.
"""
from __future__ import annotations

import hmac
import os

from fastapi import Request
from fastapi.responses import JSONResponse

HEADER = "X-Internal-Token"
PREFIX = "/internal/"


def internal_token() -> str:
    return (os.environ.get("INTERNAL_API_TOKEN") or "").strip()


def internal_headers() -> dict[str, str]:
    tok = internal_token()
    return {HEADER: tok} if tok else {}


def is_valid(presented: str | None) -> bool:
    expected = internal_token()
    if not expected or not presented:
        return False
    return hmac.compare_digest(expected.encode(), presented.strip().encode())


def install(app) -> None:
    @app.middleware("http")
    async def _internal_guard(request: Request, call_next):
        if request.url.path.startswith(PREFIX) and not is_valid(request.headers.get(HEADER)):
            return JSONResponse({"detail": "Forbidden"}, status_code=403)
        return await call_next(request)
