from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/notifications"
    auth_service_url: str = "http://auth:8000"
    public_base_url: str = "http://shop.local"
    admin_base_url: str = "http://admin.shop.local"
    # White-label: env SHOP_NAME_FA (compose passes BRAND_NAME_FA).
    shop_name_fa: str = "فروشگاه"
    worker_poll_sec: float = 2.0
    max_attempts: int = 6
    # Non-OTP SMS remains off until the event-specific Verify Lookup templates exist.
    notif_sms_non_otp_enabled: bool = False


settings = Settings()
