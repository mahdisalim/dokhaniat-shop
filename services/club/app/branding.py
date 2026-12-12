"""Neutral service name and shared affiliate cookie configuration."""
import os

BRAND_NAME: str = (os.environ.get("BRAND_NAME") or "Marketplace").strip() or "Marketplace"
BRAND_KEY: str = (os.environ.get("BRAND_KEY") or "").strip()


def affiliate_cookie_name(brand_key: str, configured: str = "") -> str:
    return configured.strip() or f"{brand_key.strip() or 'mkt'}_aff"


AFFILIATE_COOKIE_NAME: str = affiliate_cookie_name(BRAND_KEY, os.environ.get("AFFILIATE_COOKIE_NAME", ""))
