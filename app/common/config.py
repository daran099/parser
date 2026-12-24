import json
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    MAX_PROXY_ATTEMPTS: int = Field(default=3, ge=1)
    RETRIES_PER_PROXY: int = Field(default=3, ge=1)
    RETRY_DELAY_SECONDS: float = Field(default=2.0, ge=0)
    MAX_CONCURRENT_REQUESTS: int = Field(default=3, ge=1)
    PROXY_COOLDOWN_SECONDS: int = Field(default=300, ge=0)

    PROXIES: Annotated[list[dict[str, str]], NoDecode] = Field(default_factory=list)

    DATABASE_URL: str = ""

    @field_validator("PROXIES", mode="before")
    @classmethod
    def _parse_proxies(_cls, value: Any) -> Any:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                # Pydantic v2 не превращает TypeError из валидатора в ValidationError
                raise ValueError(  # noqa: TRY004
                    "PROXIES в .env должен быть JSON-списком объектов"
                )
            return parsed
        return value


settings = Settings()

MAX_PROXY_ATTEMPTS = settings.MAX_PROXY_ATTEMPTS
RETRIES_PER_PROXY = settings.RETRIES_PER_PROXY
RETRY_DELAY_SECONDS = settings.RETRY_DELAY_SECONDS
MAX_CONCURRENT_REQUESTS = settings.MAX_CONCURRENT_REQUESTS
PROXY_COOLDOWN_SECONDS = settings.PROXY_COOLDOWN_SECONDS

PROXIES = settings.PROXIES

DATABASE_URL = settings.DATABASE_URL
