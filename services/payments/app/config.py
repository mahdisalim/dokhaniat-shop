from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/payments"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    payment_gateway: str = "fake"
    fake_gateway_auto_approve: bool = True
    orders_service_url: str = "http://orders:8000"
    club_service_url: str = ""
    wallet_service_url: str = "http://wallet:8000"
    notifications_service_url: str = "http://notifications:8000"
    public_base_url: str = "http://shop.local"
    vendor_panel_url: str = ""
    vendor_service_url: str = "http://vendor:8000"
    auth_service_url: str = "http://auth:8000"
    # Phase 3a: daily reconciliation (dev defaults)
    recon_auto: bool = True
    recon_timezone: str = "Asia/Tehran"
    recon_check_interval_sec: int = 3600
    # Phase 3b: seller ledger + payouts. DEV DEFAULTS — production values are owner decisions.
    payable_after_days: int = 7          # seller money becomes payable this many days after delivery (= return window)
    min_payout_toman: int = 0            # sellers below this payable balance are skipped in a payout batch
    ledger_auto: bool = True             # poll the orders settlement feed
    ledger_poll_sec: int = 60
    platform_vendor_id: int = 1
    feature_wallet: bool = False
    feature_wallet_pay_orders: bool = False
    feature_wallet_vendor: bool = False
    feature_wallet_customer_topup: bool = False
    ledger_export_lag_sec: int = 120

settings = Settings()
