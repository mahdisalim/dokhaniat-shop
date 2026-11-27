from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/payments"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    payment_gateway: str = "fake"
    fake_gateway_auto_approve: bool = True
    orders_service_url: str = "http://orders:8000"
    public_base_url: str = "http://shop.local"
    auth_service_url: str = "http://auth:8000"
    # Phase 3a: daily reconciliation (dev defaults)
    recon_auto: bool = True
    recon_timezone: str = "Asia/Tehran"
    recon_check_interval_sec: int = 3600

settings = Settings()
