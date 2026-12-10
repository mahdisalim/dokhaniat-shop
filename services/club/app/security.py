import hmac
from fastapi import Request
from fastapi.responses import JSONResponse
from app.config import settings


def install_internal_guard(app):
    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path.startswith("/internal/"):
            token = settings.internal_api_token.strip()
            presented = request.headers.get("X-Internal-Token", "").strip()
            if not token or not presented or not hmac.compare_digest(token.encode(), presented.encode()):
                return JSONResponse({"detail": "Forbidden"}, status_code=403)
        return await call_next(request)
