from datetime import datetime, timezone
from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.common.cache import save_prices_to_redis
from app.common.schemas import PriceRow
from app.public_api.main import app

UPDATED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def make_row(item_id: int, price: str = "5.48") -> PriceRow:
    return PriceRow(
        id=item_id,
        name=f"Item {item_id}",
        url=f"https://allegro.pl/oferta/item-{item_id}",
        last_price=Decimal(price),
        updated_at=UPDATED,
    )


@pytest_asyncio.fixture
async def client():
    # lifespan не запускается (ASGITransport его не вызывает), поэтому
    # общий redis-клиент приложения не закрывается между тестами
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---------- GET /prices ----------

async def test_list_prices_empty(client):
    response = await client.get("/prices")
    assert response.status_code == 200
    assert response.json() == {"total": 0, "offset": 0, "limit": 10, "items": []}


async def test_list_prices_returns_items(client):
    await save_prices_to_redis([make_row(1, "5.48"), make_row(2, "10.00")])

    response = await client.get("/prices")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["items"] == [
        {
            "id": 1,
            "name": "Item 1",
            "url": "https://allegro.pl/oferta/item-1",
            "price": "5.48",
            "updated_at": UPDATED.isoformat(),
        },
        {
            "id": 2,
            "name": "Item 2",
            "url": "https://allegro.pl/oferta/item-2",
            "price": "10.00",
            "updated_at": UPDATED.isoformat(),
        },
    ]


async def test_list_prices_pagination(client):
    await save_prices_to_redis([make_row(i) for i in range(1, 6)])

    response = await client.get("/prices", params={"offset": 2, "limit": 2})

    body = response.json()
    assert (body["total"], body["offset"], body["limit"]) == (5, 2, 2)
    assert [i["id"] for i in body["items"]] == [3, 4]


async def test_list_prices_offset_past_end(client):
    await save_prices_to_redis([make_row(1)])

    response = await client.get("/prices", params={"offset": 10})

    assert response.json()["items"] == []
    assert response.json()["total"] == 1


async def test_list_prices_ids_are_sorted_numerically(client):
    # индекс — sorted set со score = id, так что 10 должно идти после 2, а не после 1
    await save_prices_to_redis([make_row(10), make_row(2), make_row(1)])

    response = await client.get("/prices")

    assert [i["id"] for i in response.json()["items"]] == [1, 2, 10]


@pytest.mark.parametrize(
    "params", [{"offset": -1}, {"limit": 0}, {"limit": 101}, {"limit": "abc"}]
)
async def test_list_prices_bad_params_are_422(client, params):
    response = await client.get("/prices", params=params)
    assert response.status_code == 422


# ---------- GET /prices/{id} ----------

async def test_get_price(client):
    await save_prices_to_redis([make_row(1, "5.48"), make_row(2, "7.00")])

    response = await client.get("/prices/2")

    assert response.status_code == 200
    assert response.json() == {
        "id": 2,
        "name": "Item 2",
        "url": "https://allegro.pl/oferta/item-2",
        "price": "7.00",
        "updated_at": UPDATED.isoformat(),
    }


async def test_get_price_404(client):
    await save_prices_to_redis([make_row(1)])
    response = await client.get("/prices/999")
    assert response.status_code == 404


async def test_get_price_404_when_cache_is_empty(client):
    response = await client.get("/prices/1")
    assert response.status_code == 404


@pytest.mark.parametrize("item_id", ["0", "-1", "abc"])
async def test_get_price_invalid_id_is_422(client, item_id):
    response = await client.get(f"/prices/{item_id}")
    assert response.status_code == 422