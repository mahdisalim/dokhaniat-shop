from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Vendor ecosystem service. Every core URL is config so the stack can run on another host."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://vendor:vendor@localhost:5432/vendor"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    catalog_service_url: str = "http://catalog:8000"
    orders_service_url: str = "http://orders:8000"
    auth_service_url: str = "http://auth:8000"
    notifications_service_url: str = "http://notifications:8000"
    # Public URL of the vendor panel (links in vendor notifications).
    vendor_panel_url: str = "http://seller.local"
    core_timeout_sec: float = 10.0
    resync_interval_sec: int = 300


settings = Settings()
