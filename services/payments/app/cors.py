"""Same-origin CORS (#25): only the configured shop/admin hosts, no credentials (auth is a bearer header)."""
import os

# White-label: origins come from config. CORS_ORIGINS wins; otherwise the public shop/admin URLs.
DEFAULT_ORIGINS = ",".join(
    u.rstrip("/") for u in (os.environ.get("PUBLIC_BASE_URL", ""), os.environ.get("ADMIN_BASE_URL", "")) if u
)


def cors_kwargs() -> dict:
    origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]
    return {
        "allow_origins": origins,
        "allow_credentials": False,
        "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        "allow_headers": ["Authorization", "Content-Type", "X-Guest-Token", "Accept"],
    }
