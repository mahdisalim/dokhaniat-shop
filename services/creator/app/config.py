from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    auth_service_url: str = "http://auth:8000"
    catalog_service_url: str = "http://catalog:8000"
    internal_api_token: str = ""
    media_local_dir: str = "/data/creator-media"


settings = Settings()
