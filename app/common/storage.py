from collections.abc import Mapping

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.models import Item
from app.common.schemas import Items, PriceRow, Prices, Rows


class ItemAlreadyExistsError(Exception):
    """Товар с таким url уже есть в базе."""


async def add_item(session: AsyncSession, name: str, url: str) -> Item:
    """Возвращает существующий товар с таким url или добавляет новый.

    Транзакцию коммитит вызывающий код.
    """
    existing = await session.scalar(select(Item).where(Item.url == url))
    if existing is not None:
        return existing

    item = Item(name=name, url=url)
    session.add(item)
    await session.flush()
    await session.refresh(item)
    return item


async def get_item(session: AsyncSession, item_id: int) -> Item | None:
    """Возвращает товар по id или None."""
    return await session.get(Item, item_id)


async def get_items(
    session: AsyncSession, offset: int = 0, limit: int = 20
) -> tuple[list[Item], int]:
    """Страница товаров и общее количество."""
    total = await session.scalar(select(func.count()).select_from(Item))
    result = await session.scalars(
        select(Item).order_by(Item.id).offset(offset).limit(limit)
    )
    return list(result.all()), total or 0


async def update_item(
    session: AsyncSession, item_id: int, fields: Mapping[str, object]
) -> Item | None:
    """Обновляет переданные поля. None, если товара нет.

    Транзакцию коммитит вызывающий код.
    """
    item = await session.get(Item, item_id)
    if item is None:
        return None

    # у другого url другой товар, старая цена ему не принадлежит
    if "url" in fields and fields["url"] != item.url:
        item.last_price = None

    for name, value in fields.items():
        setattr(item, name, value)

    try:
        await session.flush()
    except IntegrityError as exc:
        raise ItemAlreadyExistsError(str(fields.get("url"))) from exc

    await session.refresh(item)
    return item


async def delete_item(session: AsyncSession, item_id: int) -> bool:
    """Удаляет товар по id. True, если товар был и удалён.

    Транзакцию коммитит вызывающий код.
    """
    result = await session.execute(
        delete(Item).where(Item.id == item_id).returning(Item.id)
    )
    deleted_id = result.scalar_one_or_none()
    return deleted_id is not None


async def get_all_urls_for_update(session: AsyncSession) -> Items:
    """id и url всех товаров, которые нужно спарсить."""
    result = await session.execute(select(Item.id, Item.url))
    return Items.model_validate(row._mapping for row in result.all())


async def update_prices(session: AsyncSession, prices: Prices) -> None:
    """Записывает новые цены в рамках транзакции вызывающего кода."""
    if not prices.root:
        return

    for item_id, price in prices.root.items():
        await session.execute(
            update(Item)
            .where(Item.id == item_id)
            .values(last_price=price, updated_at=func.now())
        )


async def get_all_prices(session: AsyncSession) -> Rows:
    """Товары с известной ценой."""
    result = await session.execute(
        select(Item.id, Item.name, Item.url, Item.last_price, Item.updated_at)
        .where(Item.last_price.is_not(None))
        .order_by(Item.id)
    )
    return Rows.model_validate(
        [PriceRow.model_validate(row._mapping) for row in result.all()]
    )
