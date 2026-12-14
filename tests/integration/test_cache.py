import json
from datetime import datetime, timezone
from decimal import Decimal

from app.common.cache import INDEX_KEY, ITEMS_KEY, TTL_SECONDS, save_prices_to_redis
from app.common.schemas import PriceRow

UPDATED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def make_row(item_id: int, price: str = "5.48") -> PriceRow:
    return PriceRow(
        id=item_id,
        name=f"Item {item_id}",
        url=f"https://allegro.pl/oferta/item-{item_id}",
        last_price=Decimal(price),
        updated_at=UPDATED,
    )


async def test_saves_item_payload(redis_client):
    await save_prices_to_redis([make_row(1, "5.48")])

    raw = await redis_client.hget(ITEMS_KEY, "1")
    assert json.loads(raw) == {
        "name": "Item 1",
        "url": "https://allegro.pl/oferta/item-1",
        "price": "5.48",
        "updated_at": UPDATED.isoformat(),
    }


async def test_price_keeps_trailing_zeros(redis_client):
    await save_prices_to_redis([make_row(1, "10.00")])
    assert json.loads(await redis_client.hget(ITEMS_KEY, "1"))["price"] == "10.00"


async def test_index_is_sorted_by_id(redis_client):
    await save_prices_to_redis([make_row(3), make_row(1), make_row(2)])

    assert await redis_client.zrange(INDEX_KEY, 0, -1) == ["1", "2", "3"]
    assert await redis_client.zcard(INDEX_KEY) == 3
    assert await redis_client.hlen(ITEMS_KEY) == 3


async def test_ttl_is_set_on_both_keys(redis_client):
    await save_prices_to_redis([make_row(1)])

    for key in (ITEMS_KEY, INDEX_KEY):
        ttl = await redis_client.ttl(key)
        assert 0 < ttl <= TTL_SECONDS


async def test_replaces_previous_data_completely(redis_client):
    await save_prices_to_redis([make_row(1), make_row(2), make_row(3)])
    await save_prices_to_redis([make_row(2, "99.00")])

    assert set(await redis_client.hkeys(ITEMS_KEY)) == {"2"}
    assert await redis_client.zrange(INDEX_KEY, 0, -1) == ["2"]
    assert json.loads(await redis_client.hget(ITEMS_KEY, "2"))["price"] == "99.00"


async def test_empty_rows_clear_existing_keys(redis_client):
    await save_prices_to_redis([make_row(1)])
    await save_prices_to_redis([])

    assert await redis_client.exists(ITEMS_KEY, INDEX_KEY) == 0


async def test_empty_rows_on_empty_redis(redis_client):
    await save_prices_to_redis([])
    assert await redis_client.dbsize() == 0


async def test_no_tmp_keys_left_behind(redis_client):
    await save_prices_to_redis([make_row(1), make_row(2)])
    await save_prices_to_redis([])
    await save_prices_to_redis([make_row(3)])

    assert sorted(await redis_client.keys("*")) == sorted([ITEMS_KEY, INDEX_KEY])