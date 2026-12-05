from pydantic import Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        env_prefix="APP_CONFIG__DB__",
        extra="ignore",
        hide_input_in_errors=True,
    )

    url: PostgresDsn = Field(repr=False)
    echo: bool = False


settings = DatabaseSettings()  # type: ignore
