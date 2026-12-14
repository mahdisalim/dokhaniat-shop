from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/notifications"
    auth_service_url: str = "http://auth:8000"
    customer_auth_service_url: str = "http://auth:8000"
    creator_auth_service_url: str = "http://creator-auth:8000"
    seller_auth_service_url: str = "http://seller-auth:8000"
    admin_auth_service_url: str = "http://admin-auth:8000"
    public_base_url: str = "http://shop.local"
    admin_base_url: str = "http://admin.shop.local"
    # White-label: env SHOP_NAME_FA (compose passes BRAND_NAME_FA).
    shop_name_fa: str = "فروشگاه"
    order_code_prefix: str = "ORD"
    quote_code_prefix: str = "Q"
    mail_brand_color: str = "#a67730"
    mail_bg_color: str = "#fcf9f5"
    mail_text_color: str = "#2a1c0f"
    mail_muted_color: str = "#877868"
    mail_border_color: str = "#f0e9e2"
    mail_soft_bg_color: str = "#fbf7f2"
    mail_footer_bg_color: str = "#fcfaf8"
    mail_logo_url: str = ""
    worker_poll_sec: float = 2.0
    max_attempts: int = 6
    # Non-OTP SMS remains off until the event-specific Verify Lookup templates exist.
    notif_sms_non_otp_enabled: bool = False


settings = Settings()
