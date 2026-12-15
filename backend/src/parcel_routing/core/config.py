"""Application settings read from the environment and ``.env``.

Database settings are separate so that Alembic and the import CLI need nothing else.
All other settings use the ``APP_CONFIG__`` prefix.
"""

from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from parcel_routing.shared.origin import BrowserOrigin


class DatabaseSettings(BaseSettings):
    """Database connection, read on its own so Alembic needs no other settings."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        env_prefix="APP_CONFIG__DB__",
        extra="ignore",
        hide_input_in_errors=True,
    )

    url: PostgresDsn = Field(repr=False)
    echo: bool = False


class Settings(BaseSettings):
    """Everything except the database connection."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_depth=1,
        env_file_encoding="utf-8",
        env_prefix="APP_CONFIG__",
        env_nested_delimiter="__",
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )
    order_secret_key: SecretStr | None = None
    cabinet_cookie_secure: bool = True
    demo_store_origin: BrowserOrigin | None = None
    docs_dist: Path = Path("../docs/.vitepress/dist")
    cabinet_dist: Path = Path("../frontend/dist")
    cabinet_map_tiles: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    shop_handover_kop: dict[UUID, dict[str, Annotated[int, Field(ge=0)]]] = Field(
        default_factory=dict
    )
    widget_origins: dict[UUID, BrowserOrigin] = Field(default_factory=dict)


settings = Settings()
