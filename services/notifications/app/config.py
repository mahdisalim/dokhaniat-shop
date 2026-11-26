from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://isense:isense@localhost:5432/notifications"
    auth_service_url: str = "http://auth:8000"
    public_base_url: str = "http://shop.isense.lan"
    admin_base_url: str = "http://admin.shop.isense.lan"
    shop_name_fa: str = "آی‌سنس"
    worker_poll_sec: float = 2.0
    max_attempts: int = 6


settings = Settings()
