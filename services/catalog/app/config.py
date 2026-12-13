from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/catalog"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    media_root: str = "/data/media"
    auth_service_url: str = "http://auth:8000"
    club_service_url: str = ""
    orders_service_url: str = ""
    vendor_service_url: str = ""
    notifications_service_url: str = ""
    feature_hookah_ready_sets: bool = False
    feature_hookah_builder: bool = False
    feature_taste_test: bool = False
    public_base_url: str = "http://shop.local"
    # Marketplace (Phase 0). Vendor #1 is the operator's own warehouse; its display name is
    # branding, so it comes from config (white-label).
    platform_vendor_id: int = 1
    platform_vendor_slug: str = "platform"
    platform_vendor_name_fa: str = "انبار مرکزی"

settings = Settings()

