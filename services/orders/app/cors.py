"""Same-origin CORS (#25): only the two shop hosts, no credentials (auth is a bearer header)."""
import os

DEFAULT_ORIGINS = "http://shop.isense.lan,http://admin.shop.isense.lan"


def cors_kwargs() -> dict:
    origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", DEFAULT_ORIGINS).split(",") if o.strip()]
    return {
        "allow_origins": origins,
        "allow_credentials": False,
        "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        "allow_headers": ["Authorization", "Content-Type", "X-Guest-Token", "Accept"],
    }
