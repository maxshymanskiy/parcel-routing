from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from parcel_routing.partner_api.schemas import DeliveryPayer
from parcel_routing.pickup_points import CITY_KATOTTG_PATTERN
from parcel_routing.web.origin import BrowserOrigin


class DemoSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="DEMO_STORE__",
        extra="ignore",
        hide_input_in_errors=True,
    )

    shop_id: UUID
    shop_key: SecretStr = Field(min_length=1)
    delivery_payer: DeliveryPayer = DeliveryPayer.CUSTOMER
    parcel_routing_origin: BrowserOrigin
    city_katottg: str = Field(
        default="UA56060470010041018", pattern=CITY_KATOTTG_PATTERN
    )


settings = DemoSettings()
