from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: str = Field(alias="BOT_TOKEN")
    database_url: str = Field(
        default="postgresql+asyncpg://ozon:ozon@localhost:5432/ozon_profit_guard",
        alias="DATABASE_URL",
    )
    fernet_key: str = Field(alias="FERNET_KEY")
    yookassa_shop_id: str = Field(default="", alias="YOOKASSA_SHOP_ID")
    yookassa_secret_key: str = Field(default="", alias="YOOKASSA_SECRET_KEY")
    yookassa_webhook_url: str = Field(default="", alias="YOOKASSA_WEBHOOK_URL")
    ozon_api_base: str = Field(default="https://api-seller.ozon.ru", alias="OZON_API_BASE")
    sync_hour_msk: int = Field(default=5, alias="SYNC_HOUR_MSK")
    digest_hour_local: int = Field(default=9, alias="DIGEST_HOUR_LOCAL")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    env: str = Field(default="dev", alias="ENV")

    @property
    def is_prod(self) -> bool:
        return self.env.lower() in {"prod", "production"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
