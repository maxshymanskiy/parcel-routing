from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .origin import BrowserOrigin


class DemoSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="DEMO_STORE__",
        extra="ignore",
        hide_input_in_errors=True,
    )

    shop_id: UUID
    shop_key: SecretStr = Field(min_length=1)
    delivery_payer: Literal["CUSTOMER", "STORE"] = "CUSTOMER"
    parcel_routing_origin: BrowserOrigin
    parcel_routing_api_origin: BrowserOrigin | None = None
    city_katottg: str = Field(default="UA56060470010041018", pattern=r"^UA[0-9]{17}$")


settings = DemoSettings()
