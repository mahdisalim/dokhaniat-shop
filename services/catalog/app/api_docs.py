"""OpenAPI/Swagger are off unless ENABLE_API_DOCS=1 (never on in the shop deploy)."""
import os


def docs_kwargs() -> dict:
    if (os.environ.get("ENABLE_API_DOCS") or "").strip().lower() in ("1", "true", "yes"):
        return {}
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}
