from decimal import Decimal

import pytest
from sqlalchemy import select

from app.common import queries
from app.common.base import async_session
from app.common.models import Item
from app.common.schemas import PriceRow


async def fetch(item_id: int) -> Item | None:
    """Читает товар напрямую из БД, в обход тестируемых функций."""
    async with async_session() as session:
        return await session.get(Item, item_id)


async def count() -> int:
    async with async_session() as session:
        return len((await session.scalars(select(Item))).all())


# ---------- add_item ----------

async def test_add_item_returns_item_with_id_and_defaults():
    item = await queries.add_item("Phone", "https://allegro.pl/oferta/phone-1")

    assert item.id == 1
    assert item.is_active is True
    assert item.last_price is None
    assert item.updated_at is not None

    stored = await fetch(item.id)
    assert stored.name == "Phone"
    assert stored.url == "https://allegro.pl/oferta/phone-1"


async def test_add_item_duplicate_url_raises_and_session_stays_usable():
    await queries.add_item("A", "https://allegro.pl/oferta/dup")

    with pytest.raises(queries.ItemAlreadyExistsError):
        await queries.add_item("B", "https://allegro.pl/oferta/dup")

    assert await count() == 1
    # после ошибки новые вставки по-прежнему работают
    await queries.add_item("C", "https://allegro.pl/oferta/other")
    assert await count() == 2


# ---------- get_item ----------

async def test_get_item_found(make_item):
    created = await make_item(name="X")
    item = await queries.get_item(created.id)
    assert item is not None and item.name == "X"


async def test_get_item_missing_returns_none():
    assert await queries.get_item(999) is None


# ---------- get_items ----------

async def test_get_items_empty():
    items, total = await queries.get_items()
    assert items == [] and total == 0


async def test_get_items_pagination_and_order(make_item):
    for _ in range(5):
        await make_item()

    items, total = await queries.get_items(offset=0, limit=2)
    assert total == 5
    assert [i.id for i in items] == [1, 2]

    items, total = await queries.get_items(offset=2, limit=2)
    assert total == 5
    assert [i.id for i in items] == [3, 4]

    items, total = await queries.get_items(offset=4, limit=10)
    assert [i.id for i in items] == [5]


async def test_get_items_offset_past_end(make_item):
    await make_item()
    items, total = await queries.get_items(offset=10, limit=10)
    assert items == [] and total == 1


# ---------- update_item ----------

async def test_update_item_changes_only_given_fields(make_item):
    created = await make_item(name="Old", last_price=Decimal("9.99"))

    item = await queries.update_item(created.id, {"name": "New"})

    assert item.name == "New"
    assert item.url == created.url
    assert item.last_price == Decimal("9.99")
    stored = await fetch(created.id)
    assert stored.name == "New"


async def test_update_item_is_active(make_item):
    created = await make_item()
    item = await queries.update_item(created.id, {"is_active": False})
    assert item.is_active is False
    assert (await fetch(created.id)).is_active is False


async def test_update_item_new_url_resets_last_price(make_item):
    created = await make_item(last_price=Decimal("9.99"))

    item = await queries.update_item(created.id, {"url": "https://allegro.pl/oferta/new"})

    assert item.url == "https://allegro.pl/oferta/new"
    assert item.last_price is None
    assert (await fetch(created.id)).last_price is None


async def test_update_item_same_url_keeps_last_price(make_item):
    created = await make_item(last_price=Decimal("9.99"))

    item = await queries.update_item(created.id, {"url": created.url, "name": "Renamed"})

    assert item.last_price == Decimal("9.99")


async def test_update_item_url_conflict_raises_and_changes_nothing(make_item):
    first = await make_item()
    second = await make_item(name="Second", last_price=Decimal("1.00"))

    with pytest.raises(queries.ItemAlreadyExistsError):
        await queries.update_item(second.id, {"url": first.url, "name": "Changed"})

    stored = await fetch(second.id)
    assert stored.name == "Second"
    assert stored.url == second.url
    assert stored.last_price == Decimal("1.00")


async def test_update_item_missing_returns_none():
    assert await queries.update_item(999, {"name": "x"}) is None


# ---------- delete_item ----------

async def test_delete_item(make_item):
    created = await make_item()
    assert await queries.delete_item(created.id) is True
    assert await fetch(created.id) is None


async def test_delete_item_missing_returns_false():
    assert await queries.delete_item(999) is False


async def test_delete_item_leaves_others(make_item):
    a = await make_item()
    b = await make_item()
    await queries.delete_item(a.id)
    assert await fetch(b.id) is not None
    assert await count() == 1


# ---------- get_all_urls_for_update ----------

async def test_get_all_urls_only_active(make_item):
    a = await make_item(url="https://allegro.pl/oferta/a")
    await make_item(url="https://allegro.pl/oferta/off", is_active=False)
    c = await make_item(url="https://allegro.pl/oferta/c")

    result = await queries.get_all_urls_for_update()

    assert sorted(result) == [
        (a.id, "https://allegro.pl/oferta/a"),
        (c.id, "https://allegro.pl/oferta/c"),
    ]


async def test_get_all_urls_empty():
    assert await queries.get_all_urls_for_update() == []


# ---------- update_prices ----------

async def test_update_prices_writes_all_and_bumps_updated_at(make_item):
    a = await make_item()
    b = await make_item(last_price=Decimal("1.00"))

    await queries.update_prices({a.id: Decimal("5.48"), b.id: Decimal("20.00")})

    stored_a, stored_b = await fetch(a.id), await fetch(b.id)
    assert stored_a.last_price == Decimal("5.48")
    assert stored_b.last_price == Decimal("20.00")
    assert stored_a.updated_at > a.updated_at
    assert stored_b.updated_at > b.updated_at


async def test_update_prices_empty_dict_is_noop(make_item):
    a = await make_item(last_price=Decimal("1.00"))
    await queries.update_prices({})
    stored = await fetch(a.id)
    assert stored.last_price == Decimal("1.00")
    assert stored.updated_at == a.updated_at


async def test_update_prices_unknown_id_is_ignored(make_item):
    a = await make_item()
    await queries.update_prices({a.id: Decimal("3.00"), 999: Decimal("1.00")})
    assert (await fetch(a.id)).last_price == Decimal("3.00")
    assert await count() == 1


# ---------- get_all_prices ----------

async def test_get_all_prices_filters_and_orders(make_item):
    await make_item(last_price=None)                                     # нет цены
    b = await make_item(name="B", last_price=Decimal("2.50"))
    await make_item(last_price=Decimal("3.00"), is_active=False)         # неактивный
    d = await make_item(name="D", last_price=Decimal("4.00"))

    rows = await queries.get_all_prices()

    assert [r.id for r in rows] == [b.id, d.id]
    assert all(isinstance(r, PriceRow) for r in rows)
    assert rows[0].name == "B"
    assert rows[0].url == b.url
    assert rows[0].last_price == Decimal("2.50")
    assert rows[0].updated_at is not None


async def test_get_all_prices_empty():
    assert await queries.get_all_prices() == []