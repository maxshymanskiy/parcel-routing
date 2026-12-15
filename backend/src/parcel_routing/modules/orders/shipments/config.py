"""Where the carrier simulator is and which keys each shop uses for it."""

from uuid import UUID

from pydantic import AnyHttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class RegistrationSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_depth=1,
        env_file_encoding="utf-8",
        env_prefix="SHIPMENT_SANDBOX__",
        extra="ignore",
        hide_input_in_errors=True,
    )

    url: AnyHttpUrl | None = None
    shop_keys: dict[UUID, SecretStr] = {}
    ukrposhta_bearer: SecretStr = SecretStr("")


registration_settings = RegistrationSettings()
