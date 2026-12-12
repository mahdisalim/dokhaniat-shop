"""White-label brand values from config (env). Code never hardcodes a brand name."""
import os

BRAND_NAME: str = (os.environ.get("BRAND_NAME") or "Marketplace").strip() or "Marketplace"
BRAND_FA: str = (os.environ.get("BRAND_NAME_FA") or "فروشگاه").strip() or "فروشگاه"
BRAND_KEY: str = (os.environ.get("BRAND_KEY") or "").strip()
ORDER_CODE_PREFIX: str = (os.environ.get("ORDER_CODE_PREFIX") or "ORD").strip() or "ORD"
QUOTE_CODE_PREFIX: str = (os.environ.get("QUOTE_CODE_PREFIX") or "Q").strip() or "Q"


def affiliate_cookie_name(brand_key: str, configured: str = "") -> str:
    return configured.strip() or f"{brand_key.strip() or 'mkt'}_aff"


AFFILIATE_COOKIE_NAME: str = affiliate_cookie_name(BRAND_KEY, os.environ.get("AFFILIATE_COOKIE_NAME", ""))
