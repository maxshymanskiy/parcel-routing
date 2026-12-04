from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://parcel_routing:parcel_routing_dev"
        "@localhost:55432/parcel_routing"
    )
