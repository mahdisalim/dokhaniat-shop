from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/club"
    internal_api_token: str = ""
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    orders_service_url: str = "http://orders:8000"
    catalog_service_url: str = ""
    payments_service_url: str = ""
    notifications_service_url: str = "http://notifications:8000"
    worker_interval_sec: int = 60
    order_feed_lag_sec: int = 300
    feature_wallet: bool = False
    feature_wallet_creator: bool = False


settings = Settings()
