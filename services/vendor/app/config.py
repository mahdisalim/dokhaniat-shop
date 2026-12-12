from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Vendor ecosystem service. Every core URL is config so the stack can run on another host."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://vendor:vendor@localhost:5432/vendor"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    catalog_service_url: str = "http://catalog:8000"
    orders_service_url: str = "http://orders:8000"
    payments_service_url: str = "http://payments:8000"  # Phase 3b: seller ledger («مالی»)
    club_service_url: str = "http://club:8000"
    wallet_service_url: str = "http://wallet:8000"
    feature_wallet: bool = False
    feature_wallet_vendor: bool = False
    feature_wallet_offers: bool = False
    auth_service_url: str = "http://auth:8000"
    notifications_service_url: str = "http://notifications:8000"
    # Public URL of the vendor panel (links in vendor notifications).
    vendor_panel_url: str = "http://seller.local"
    core_timeout_sec: float = 10.0
    resync_interval_sec: int = 300
    # Phase 2a onboarding / KYC (docs/architecture.md §13.2). VENDOR_DATA_KEY encrypts national IDs and
    # IBANs at rest (ops-generated, never committed). Empty = sensitive fields cannot be saved (503).
    vendor_data_key: str = ""
    vendor_media_dir: str = "/data/vendor-media"
    vendor_doc_max_mb: int = 8
    vendor_logo_max_mb: int = 2
    # Licence types for this vertical (white-label: set LICENSE_TYPES_JSON in the vendor env / vertical
    # pack). "required" licences must be valid (approved, not expired) for the vendor to sell.
    # Which licences are legally mandatory needs legal review.
    license_types_json: str = ""  # empty = DEFAULT_LICENSE_TYPES
    license_reminder_days: str = "30,7,1"
    license_sweep_interval_sec: int = 3600
    # Vendor notification email (Step 2a.1). OFF by default: the email system is not live yet. When off, vendors
    # can still save an email and pick email preferences; nothing is sent and verification waits.
    vendor_email_enabled: bool = False
    # Non-OTP SMS remains off until approved event-specific Verify Lookup templates exist.
    notif_sms_non_otp_enabled: bool = False
    # Seller pickup can be re-enabled independently; disabled by default for new orders.
    vendor_pickup_enabled: bool = False
    vendor_email_code_ttl_min: int = 15
    vendor_email_resend_sec: int = 60


DEFAULT_LICENSE_TYPES = (
    '[{"key":"business_license","label_fa":"پروانه کسب","required":true},'
    '{"key":"sales_permit","label_fa":"مجوز فروش","required":true},'
    '{"key":"other","label_fa":"سایر مجوزها","required":false}]'
)

settings = Settings()
