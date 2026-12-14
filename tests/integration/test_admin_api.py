from decimal import Decimal

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.admin_api.main import app

API_KEY = "test-admin-key"   # задаётся в tests/conftest.py
URL = "https://allegro.pl/oferta/phone-1"


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"X-API-Key": API_KEY}
    ) as c:
        yield c


@pytest_asyncio.fixture
async def anon_client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---------- авторизация ----------

@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/items"),
        ("POST", "/items"),
        ("GET", "/items/1"),
        ("PATCH", "/items/1"),
        ("DELETE", "/items/1"),
    ],
)
async def test_no_key_is_401(anon_client, method, path):
    response = await anon_client.request(method, path)
    assert response.status_code == 401


async def test_wrong_key_is_401(anon_client):
    response = await anon_client.get("/items", headers={"X-API-Key": "nope"})
    assert response.status_code == 401


# ---------- POST /items ----------

async def test_create_item(client):
    response = await client.post("/items", json={"name": "Phone", "url": URL})

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["name"] == "Phone"
    assert body["url"] == URL
    assert body["is_active"] is True
    assert body["last_price"] is None


async def test_create_item_normalizes_url_and_strips_name(client):
    response = await client.post(
        "/items",
        json={"name": "  Phone  ", "url": "http://ALLEGRO.pl/oferta/phone-1?utm=1#frag"},
    )

    assert response.status_code == 201
    assert response.json()["name"] == "Phone"
    assert response.json()["url"] == "https://allegro.pl/oferta/phone-1"


async def test_create_duplicate_is_409(client):
    await client.post("/items", json={"name": "A", "url": URL})
    # тот же товар, но ссылка с мусором нормализуется в такую же
    response = await client.post("/items", json={"name": "B", "url": URL + "?x=1"})
    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "A", "url": "https://example.com/oferta/x"},      # не Allegro
        {"name": "A", "url": "https://allegro.pl/"},               # нет пути
        {"name": "A", "url": "ftp://allegro.pl/oferta/x"},         # не http(s)
        {"name": "A", "url": "not a url"},
        {"name": "   ", "url": URL},                               # пустое имя
        {"name": "A"},                                             # нет url
        {"url": URL},                                              # нет name
        {"name": "A", "url": URL, "is_active": False},             # лишнее поле
    ],
)
async def test_create_validation_errors_are_422(client, payload):
    response = await client.post("/items", json=payload)
    assert response.status_code == 422


# ---------- GET /items ----------

async def test_list_items_pagination(client, make_item):
    for _ in range(5):
        await make_item()

    response = await client.get("/items", params={"offset": 1, "limit": 2})

    assert response.status_code == 200
    body = response.json()
    assert (body["total"], body["offset"], body["limit"]) == (5, 1, 2)
    assert [i["id"] for i in body["items"]] == [2, 3]


async def test_list_items_defaults_and_empty(client):
    response = await client.get("/items")
    assert response.json() == {"total": 0, "offset": 0, "limit": 20, "items": []}


@pytest.mark.parametrize(
    "params", [{"offset": -1}, {"limit": 0}, {"limit": 101}, {"limit": "abc"}]
)
async def test_list_items_bad_params_are_422(client, params):
    response = await client.get("/items", params=params)
    assert response.status_code == 422


# ---------- GET /items/{id} ----------

async def test_read_item(client, make_item):
    item = await make_item(name="Phone", last_price=Decimal("5.48"))

    response = await client.get(f"/items/{item.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == item.id
    assert body["name"] == "Phone"
    assert Decimal(str(body["last_price"])) == Decimal("5.48")


async def test_read_item_404(client):
    response = await client.get("/items/999")
    assert response.status_code == 404


@pytest.mark.parametrize("item_id", ["0", "-1", "abc", "2147483648"])
async def test_read_item_invalid_id_is_422(client, item_id):
    response = await client.get(f"/items/{item_id}")
    assert response.status_code == 422


# ---------- PATCH /items/{id} ----------

async def test_patch_name(client, make_item):
    item = await make_item(name="Old")

    response = await client.patch(f"/items/{item.id}", json={"name": "New"})

    assert response.status_code == 200
    assert response.json()["name"] == "New"
    assert (await client.get(f"/items/{item.id}")).json()["name"] == "New"


async def test_patch_is_active(client, make_item):
    item = await make_item()
    response = await client.patch(f"/items/{item.id}", json={"is_active": False})
    assert response.json()["is_active"] is False


async def test_patch_url_resets_price(client, make_item):
    item = await make_item(last_price=Decimal("9.99"))

    response = await client.patch(
        f"/items/{item.id}", json={"url": "https://allegro.pl/oferta/new?x=1"}
    )

    assert response.status_code == 200
    assert response.json()["url"] == "https://allegro.pl/oferta/new"
    assert response.json()["last_price"] is None


async def test_patch_conflict_is_409(client, make_item):
    first = await make_item()
    second = await make_item()

    response = await client.patch(f"/items/{second.id}", json={"url": first.url})

    assert response.status_code == 409


async def test_patch_missing_is_404(client):
    response = await client.patch("/items/999", json={"name": "x"})
    assert response.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {},                                      # ни одного поля
        {"name": None},                          # null запрещён
        {"is_active": None},
        {"url": "https://example.com/x"},        # не Allegro
        {"last_price": "1.00"},                  # такого поля нет
    ],
)
async def test_patch_validation_errors_are_422(client, make_item, payload):
    item = await make_item()
    response = await client.patch(f"/items/{item.id}", json=payload)
    assert response.status_code == 422


# ---------- DELETE /items/{id} ----------

async def test_delete_item(client, make_item):
    item = await make_item()

    response = await client.delete(f"/items/{item.id}")

    assert response.status_code == 204
    assert response.content == b""
    assert (await client.get(f"/items/{item.id}")).status_code == 404


async def test_delete_missing_is_404(client):
    response = await client.delete("/items/999")
    assert response.status_code == 404