from datetime import datetime
from decimal import Decimal
from typing import Mapping, NamedTuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.common.base import async_session
from app.common.models import Item


class ItemAlreadyExistsError(Exception):
    """Товар с таким url уже есть в базе."""


class PriceRow(NamedTuple):
    id: int
    name: str
    url: str
    last_price: Decimal
    updated_at: datetime


async def add_item(name: str, url: str) -> Item:
    """Добавляет товар и возвращает его уже с id из базы."""
    async with async_session() as session:
        item = Item(name=name, url=url)
        session.add(item)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise ItemAlreadyExistsError(url) from exc
        await session.refresh(item)
        return item


async def get_item(item_id: int) -> Item | None:
    """Возвращает товар по id или None."""
    async with async_session() as session:
        return await session.get(Item, item_id)


async def get_items(offset: int = 0, limit: int = 20) -> tuple[list[Item], int]:
    """Страница товаров и общее количество."""
    async with async_session() as session:
        total = await session.scalar(select(func.count()).select_from(Item))
        result = await session.scalars(
            select(Item).order_by(Item.id).offset(offset).limit(limit)
        )
        return list(result.all()), total or 0


async def update_item(item_id: int, fields: Mapping[str, object]) -> Item | None:
    """Обновляет переданные поля. None, если товара нет."""
    async with async_session() as session:
        item = await session.get(Item, item_id)
        if item is None:
            return None

        # у другого url другой товар, старая цена ему не принадлежит
        if "url" in fields and fields["url"] != item.url:
            item.last_price = None

        for name, value in fields.items():
            setattr(item, name, value)

        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise ItemAlreadyExistsError(str(fields.get("url"))) from exc
        await session.refresh(item)
        return item


async def delete_item(item_id: int) -> bool:
    """Удаляет товар по id. True, если товар был и удалён."""
    async with async_session() as session:
        result = await session.execute(
            delete(Item).where(Item.id == item_id).returning(Item.id)
        )
        deleted_id = result.scalar_one_or_none()
        await session.commit()
        return deleted_id is not None


async def get_all_urls_for_update() -> list[tuple[int, str]]:
    """id и url активных товаров, которые нужно спарсить."""
    async with async_session() as session:
        result = await session.execute(select(Item.id, Item.url).where(Item.is_active))
        return [(row.id, row.url) for row in result.all()]


async def update_prices(prices: dict[int, Decimal]) -> None:
    """Записывает новые цены одной транзакцией."""
    if not prices:
        return
    async with async_session() as session, session.begin():
        for item_id, price in prices.items():
            await session.execute(
                update(Item)
                .where(Item.id == item_id)
                .values(last_price=price, updated_at=func.now())
            )


async def get_all_prices() -> list[PriceRow]:
    """Активные товары с известной ценой, для записи в Redis."""
    async with async_session() as session:
        result = await session.execute(
            select(Item.id, Item.name, Item.url, Item.last_price, Item.updated_at)
            .where(Item.is_active, Item.last_price.is_not(None))
            .order_by(Item.id)
        )
        return [PriceRow(*row) for row in result.all()]