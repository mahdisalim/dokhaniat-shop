from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://isense:isense@localhost:5432/catalog"
    jwt_secret: str = "dev-secret"
    jwt_algorithm: str = "HS256"
    media_root: str = "/data/media"
    auth_service_url: str = "http://auth:8000"

settings = Settings()
