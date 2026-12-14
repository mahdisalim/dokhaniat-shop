from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    # Each deployed copy serves one identity ecosystem. ``legacy`` exists only for
    # the isolated compatibility test suite; production Compose sets an explicit realm.
    auth_realm: str = "customer"
    database_url: str = "postgresql+psycopg://marketplace:marketplace@localhost:5432/auth"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_minutes: int = 60
    jwt_refresh_ttl_days: int = 14
    admin_email: str = "admin@example.com"
    admin_password: str = ""
    admin_credentials_file: str = "/run/secrets/ADMIN_CREDENTIALS.txt"
    admin_directory_token: str = ""
    customer_auth_service_url: str = "http://auth:8000"
    creator_auth_service_url: str = "http://creator-auth:8000"
    seller_auth_service_url: str = "http://seller-auth:8000"
    admin_auth_service_url: str = "http://admin-auth:8000"
    mail_provider: str = "devlog"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@example.com"
    smtp_starttls: bool = True

settings = Settings()
