from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    auth_service_url: str = "http://auth:8000"
    catalog_service_url: str = "http://catalog:8000"
    club_service_url: str = "http://club:8000"
    wallet_service_url: str = "http://wallet:8000"
    notifications_service_url: str = "http://notifications:8000"
    feature_wallet: bool = False
    feature_wallet_creator: bool = False
    feature_wallet_offers: bool = False
    internal_api_token: str = ""
    creator_data_key: str = ""
    media_accel_redirect: bool = False
    media_storage: str = "local"
    media_s3_endpoint: str = ""
    media_s3_region: str = "us-east-1"
    media_s3_bucket: str = ""
    media_public_base_url: str = "/media/creator"
    creator_video_max_mb: int = 128
    creator_video_max_seconds: int = 300
    creator_storage_quota_gb: int = 1
    creator_global_quota_gb: int = 10
    media_purge_grace_days: int = 7
    media_raw_keep_days: int = 7
    media_local_dir: str = "/data/creator-media"


settings = Settings()
