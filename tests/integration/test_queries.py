from decimal import Decimal

import pytest
from sqlalchemy import select

from app.common import storage
from app.common.base import async_session
from app.common.models import Item
from app.common.schemas import PriceRow, Prices


async def fetch(item_id: int) -> Item | None:
    """Читает товар напрямую из БД, в обход тестируемых функций."""
    async with async_session() as session:
        return await session.get(Item, item_id)


async def count() -> int:
    async with async_session() as session:
        return len((await session.scalars(select(Item))).all())


# ---------- add_item ----------


async def test_add_item_returns_item_with_id_and_defaults():
    async with async_session() as session, session.begin():
        item = await storage.add_item(
            session, "Phone", "https://allegro.pl/oferta/phone-1"
        )

    assert item.id == 1
    assert item.last_price is None
    assert item.updated_at is not None

    stored = await fetch(item.id)
    assert stored.name == "Phone"
    assert stored.url == "https://allegro.pl/oferta/phone-1"


async def test_add_item_duplicate_url_returns_existing():
    url = "https://allegro.pl/oferta/dup"

    async with async_session() as session, session.begin():
        first = await storage.add_item(session, "A", url)
        same_session = await storage.add_item(session, "B", url)
        assert same_session.id == first.id

    async with async_session() as session, session.begin():
        other_session = await storage.add_item(session, "C", url)
        assert other_session.id == first.id
        assert other_session.name == "A"

    async with async_session() as session, session.begin():
        await storage.add_item(session, "D", "https://allegro.pl/oferta/other")

    assert await count() == 2


# ---------- get_item ----------


async def test_get_item_found(make_item):
    created = await make_item(name="X")
    async with async_session() as session:
        item = await storage.get_item(session, created.id)
    assert item is not None and item.name == "X"


async def test_get_item_missing_returns_none():
    async with async_session() as session:
        assert await storage.get_item(session, 999) is None


# ---------- get_items ----------


async def test_get_items_empty():
    async with async_session() as session:
        items, total = await storage.get_items(session)
    assert items == [] and total == 0


async def test_get_items_pagination_and_order(make_item):
    for _ in range(5):
        await make_item()

    async with async_session() as session:
        items, total = await storage.get_items(session, offset=0, limit=2)
        assert total == 5
        assert [i.id for i in items] == [1, 2]

        items, total = await storage.get_items(session, offset=2, limit=2)
        assert total == 5
        assert [i.id for i in items] == [3, 4]

        items, total = await storage.get_items(session, offset=4, limit=10)
        assert [i.id for i in items] == [5]


async def test_get_items_offset_past_end(make_item):
    await make_item()
    async with async_session() as session:
        items, total = await storage.get_items(session, offset=10, limit=10)
    assert items == [] and total == 1


# ---------- update_item ----------


async def test_update_item_changes_only_given_fields(make_item):
    created = await make_item(name="Old", last_price=Decimal("9.99"))

    async with async_session() as session, session.begin():
        item = await storage.update_item(session, created.id, {"name": "New"})

    assert item.name == "New"
    assert item.url == created.url
    assert item.last_price == Decimal("9.99")
    stored = await fetch(created.id)
    assert stored.name == "New"


async def test_update_item_new_url_resets_last_price(make_item):
    created = await make_item(last_price=Decimal("9.99"))

    async with async_session() as session, session.begin():
        item = await storage.update_item(
            session, created.id, {"url": "https://allegro.pl/oferta/new"}
        )

    assert item.url == "https://allegro.pl/oferta/new"
    assert item.last_price is None
    assert (await fetch(created.id)).last_price is None


async def test_update_item_same_url_keeps_last_price(make_item):
    created = await make_item(last_price=Decimal("9.99"))

    async with async_session() as session, session.begin():
        item = await storage.update_item(
            session, created.id, {"url": created.url, "name": "Renamed"}
        )

    assert item.last_price == Decimal("9.99")


async def test_update_item_url_conflict_raises_and_changes_nothing(make_item):
    first = await make_item()
    second = await make_item(name="Second", last_price=Decimal("1.00"))

    with pytest.raises(storage.ItemAlreadyExistsError):
        async with async_session() as session, session.begin():
            await storage.update_item(
                session, second.id, {"url": first.url, "name": "Changed"}
            )

    stored = await fetch(second.id)
    assert stored.name == "Second"
    assert stored.url == second.url
    assert stored.last_price == Decimal("1.00")


async def test_update_item_missing_returns_none():
    async with async_session() as session:
        assert await storage.update_item(session, 999, {"name": "x"}) is None


# ---------- delete_item ----------


async def test_delete_item(make_item):
    created = await make_item()
    async with async_session() as session, session.begin():
        deleted = await storage.delete_item(session, created.id)
    assert deleted is True
    assert await fetch(created.id) is None


async def test_delete_item_missing_returns_false():
    async with async_session() as session:
        assert await storage.delete_item(session, 999) is False


async def test_delete_item_leaves_others(make_item):
    a = await make_item()
    b = await make_item()
    async with async_session() as session, session.begin():
        await storage.delete_item(session, a.id)
    assert await fetch(b.id) is not None
    assert await count() == 1


# ---------- get_all_urls_for_update ----------


async def test_get_all_urls_returns_all(make_item):
    a = await make_item(url="https://allegro.pl/oferta/a")
    b = await make_item(url="https://allegro.pl/oferta/b")
    c = await make_item(url="https://allegro.pl/oferta/c")

    async with async_session() as session:
        result = await storage.get_all_urls_for_update(session)

    assert sorted((row.id, row.url) for row in result.root) == [
        (a.id, "https://allegro.pl/oferta/a"),
        (b.id, "https://allegro.pl/oferta/b"),
        (c.id, "https://allegro.pl/oferta/c"),
    ]


async def test_get_all_urls_empty():
    async with async_session() as session:
        result = await storage.get_all_urls_for_update(session)
    assert result.root == []


# ---------- update_prices ----------


async def test_update_prices_writes_all_and_bumps_updated_at(make_item):
    a = await make_item()
    b = await make_item(last_price=Decimal("1.00"))
    prices = Prices.model_validate({a.id: Decimal("5.48"), b.id: Decimal("20.00")})

    async with async_session() as session, session.begin():
        await storage.update_prices(session, prices)

    stored_a, stored_b = await fetch(a.id), await fetch(b.id)
    assert stored_a.last_price == Decimal("5.48")
    assert stored_b.last_price == Decimal("20.00")
    assert stored_a.updated_at > a.updated_at
    assert stored_b.updated_at > b.updated_at


async def test_update_prices_empty_dict_is_noop(make_item):
    a = await make_item(last_price=Decimal("1.00"))
    async with async_session() as session, session.begin():
        await storage.update_prices(session, Prices.model_validate({}))
    stored = await fetch(a.id)
    assert stored.last_price == Decimal("1.00")
    assert stored.updated_at == a.updated_at


async def test_update_prices_unknown_id_is_ignored(make_item):
    a = await make_item()
    prices = Prices.model_validate({a.id: Decimal("3.00"), 999: Decimal("1.00")})
    async with async_session() as session, session.begin():
        await storage.update_prices(session, prices)
    assert (await fetch(a.id)).last_price == Decimal("3.00")
    assert await count() == 1


# ---------- get_all_prices ----------


async def test_get_all_prices_filters_and_orders(make_item):
    await make_item(last_price=None)  # нет цены
    b = await make_item(name="B", last_price=Decimal("2.50"))
    d = await make_item(name="D", last_price=Decimal("4.00"))

    async with async_session() as session:
        rows = (await storage.get_all_prices(session)).root

    assert [r.id for r in rows] == [b.id, d.id]
    assert all(isinstance(r, PriceRow) for r in rows)
    assert rows[0].name == "B"
    assert rows[0].url == b.url
    assert rows[0].last_price == Decimal("2.50")
    assert rows[0].updated_at is not None


async def test_get_all_prices_empty():
    async with async_session() as session:
        rows = await storage.get_all_prices(session)
    assert rows.root == []
