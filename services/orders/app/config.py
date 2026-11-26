from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/orders"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    catalog_service_url: str = "http://catalog:8000"
    payments_service_url: str = "http://payments:8000"
    auth_service_url: str = "http://auth:8000"
    public_base_url: str = "http://shop.local"
    # Marketplace: vendor used when catalog does not say otherwise (platform warehouse).
    platform_vendor_id: int = 1
    # #30: in compose the sweep runs in the orders-worker service, so the API sets this to 0.
    quote_sweep_in_api: bool = True
    quote_sweep_interval_sec: int = 60
    # Phase 1: vendor ecosystem webhook for suborder.upsert events (empty = keep in outbox only).
    vendor_events_url: str = ""
    vendor_events_inline: bool = True

settings = Settings()
