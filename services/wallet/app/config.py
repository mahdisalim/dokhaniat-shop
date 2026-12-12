from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "postgresql+psycopg://marketplace:CHANGE_ME@localhost:5432/wallet"
    internal_api_token: str = ""
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    feature_wallet: bool = False
    feature_wallet_customer_topup: bool = False
    topup_unlimited: bool = False
    feature_wallet_pay_orders: bool = False
    feature_wallet_mixed_pay: bool = False
    feature_wallet_vendor: bool = False
    feature_wallet_creator: bool = False
    feature_wallet_offers: bool = False
    feature_wallet_gifts: bool = False

    topup_min_toman: int | None = None
    topup_max_toman: int | None = None
    wallet_max_balance_toman: int | None = None
    withdraw_min_toman: int | None = None
    withdraw_max_per_day_toman: int | None = None
    withdraw_max_requests_per_day: int | None = None
    operator_review_window: str = ""
    hold_ttl_minutes: int | None = None
    payable_after_days: int | None = None
    spend_order: str = ""
    gift_refund_grace_days: int | None = None
    auto_offset_debt_from_deposit: bool = True
    debt_block_spend_above_toman: int | None = None
    debt_block_new_listings_above_toman: int | None = None
    debt_hide_products_above_toman: int | None = None
    debt_reminder_days: int | None = None
    maker_checker_enabled: bool = False
    payout_adapter: str = "csv_manual"
    # Re-read a bounded recent window so late-committing source rows are not lost.
    ledger_sync_overlap_sec: int = 900
    payments_service_url: str = "http://payments:8000"
    club_service_url: str = "http://club:8000"
    vendor_service_url: str = "http://vendor:8000"
    creator_service_url: str = "http://creator:8000"
    notifications_service_url: str = "http://notifications:8000"
    admin_base_url: str = "http://admin.shop.local"
    withdrawal_request_ttl_hours: int | None = None
    withdrawal_batch_min_toman: int | None = None


settings = Settings()
