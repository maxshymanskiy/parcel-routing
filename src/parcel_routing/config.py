from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+psycopg://parcel_routing:parcel_routing_dev"
        "@localhost:55432/parcel_routing"
    )
