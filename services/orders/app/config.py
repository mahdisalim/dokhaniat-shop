from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/orders"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    catalog_service_url: str = "http://catalog:8000"
    payments_service_url: str = "http://payments:8000"
    club_service_url: str = ""
    auth_service_url: str = "http://auth:8000"
    seller_auth_service_url: str = "http://seller-auth:8000"
    public_base_url: str = "http://shop.local"
    # Wallet W0: new seller-pickup orders remain off unless explicitly enabled.
    vendor_pickup_enabled: bool = False
    # Hookah ready sets remain unavailable until explicitly enabled by the deployment.
    feature_hookah_ready_sets: bool = False
    # Marketplace: vendor used when catalog does not say otherwise (platform warehouse).
    platform_vendor_id: int = 1
    # #30: in compose the sweep runs in the orders-worker service, so the API sets this to 0.
    quote_sweep_in_api: bool = True
    quote_sweep_interval_sec: int = 60
    # Phase 1: vendor ecosystem webhook for suborder.upsert events (empty = keep in outbox only).
    vendor_events_url: str = ""
    vendor_events_inline: bool = True
    # Phase 2b (docs/architecture.md §13.3). Operational defaults; override per deployment.
    # Returns policy values are ⚖ pending legal review and live in config, not code.
    return_window_days: int = 7
    return_reasons_json: str = ""            # empty = app.returns.DEFAULT_REASONS
    return_allow_sealed_change_of_mind: bool = False
    sla_accept_hours: int = 24
    sla_ship_hours: int = 48
    sla_handover_hours: int = 48
    hub_processing_hours: int = 24
    consolidation_max_wait_hours: int = 48
    platform_eta_days_min: int | None = None  # carrier ETA for the platform parcel (unset = not shown)
    platform_eta_days_max: int | None = None
    carriers_json: str = "[]"                # [{"code","label_fa","tracking_url":"https://…{code}"}]
    # Phase 3a (docs/architecture.md §14). DEV DEFAULTS — production values are owner decisions.
    unpaid_order_ttl_minutes: int = 60       # unpaid cart orders are cancelled after this (0 = never)
    age_confirm_default: bool = False        # default of the admin switch "confirm 18+ at checkout" (⚖ text)

    feature_wholesale: bool = False
    b2b_doc_types_json: str = "[]"
    b2b_business_types_json: str = "[]"
    b2b_media_dir: str = "/data/orders-b2b"
    b2b_doc_max_mb: int = 0
    b2b_data_key: str = ""
    b2b_rerequest_hours: int = 0

    seller_score_config_json: str = "{}"
    seller_score_min_orders: int = 10
    seller_score_min_window: int = 5
    review_burst_n: int = 5
    review_prompt_delay_hours: int = 24
    review_window_days: int = 30

settings = Settings()
