"""White-label brand values from config (env). Code never hardcodes a brand name."""
import os

BRAND_FA: str = (os.environ.get("BRAND_NAME_FA") or "فروشگاه").strip()
BRAND_TAGLINE_FA: str = (os.environ.get("BRAND_TAGLINE_FA") or "").strip()
