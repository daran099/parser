from datetime import datetime
from decimal import Decimal
from typing import Annotated, NamedTuple
from urllib.parse import urlsplit, urlunsplit
from fastapi import Path

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
ItemId = Annotated[int, Path(ge=1, le=2_147_483_647, description="ID товара")]


def normalize_url(value: str) -> str:
    """Проверяет, что это ссылка на Allegro, и убирает мусор (query, fragment)."""
    parts = urlsplit(value.strip())
    host = (parts.hostname or "").lower()

    if parts.scheme not in ("http", "https") or not host:
        raise ValueError("Нужна ссылка вида https://allegro.pl/...")
    if host != "allegro.pl" and not host.endswith(".allegro.pl"):
        raise ValueError("Поддерживаются только ссылки allegro.pl")
    if len(parts.path) <= 1:
        raise ValueError("В ссылке нет пути к товару")

    return urlunsplit(("https", host, parts.path, "", ""))


class ItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    url: str = Field(max_length=2048)

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        return normalize_url(value)


class ItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    url: str | None = Field(default=None, max_length=2048)
    is_active: bool | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return normalize_url(value) if value is not None else None

    @model_validator(mode="after")
    def _check_fields(self) -> "ItemUpdate":
        if not self.model_fields_set:
            raise ValueError("Передай хотя бы одно поле")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"Поле {field} не может быть null")
        return self


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    is_active: bool
    last_price: Decimal | None
    updated_at: datetime


class ItemList(BaseModel):
    total: int
    offset: int
    limit: int
    items: list[ItemOut]


class PriceRow(NamedTuple):
    id: int
    name: str
    url: str
    last_price: Decimal
    updated_at: datetime