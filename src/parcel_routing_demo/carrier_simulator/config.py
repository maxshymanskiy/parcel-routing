from pathlib import Path
from uuid import UUID

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SimulatorSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CARRIER_SIMULATOR__",
        hide_input_in_errors=True,
        env_ignore_empty=True,
    )

    database_path: Path
    shop_keys: dict[UUID, SecretStr] = Field(default_factory=dict)
    demo_shop_id: UUID | None = None
    ukrposhta_bearer: SecretStr

    @model_validator(mode="after")
    def check_keys(self) -> SimulatorSettings:
        if self.demo_shop_id is not None:
            self.shop_keys.setdefault(
                self.demo_shop_id, SecretStr(f"local-simulator-{self.demo_shop_id}")
            )
        values = {key.get_secret_value() for key in self.shop_keys.values()}
        if not values or "" in values or len(values) != len(self.shop_keys):
            raise ValueError("Each sandbox shop must have its own nonempty key.")
        if not self.ukrposhta_bearer.get_secret_value():
            raise ValueError("The Ukrposhta sandbox bearer must be configured.")
        return self
