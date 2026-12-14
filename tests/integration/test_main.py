import json
from decimal import Decimal

import pytest
from patchright.async_api import Error as PlaywrightError
from redis.exceptions import RedisError

from app.common import main as main_module
from app.common import script
from app.common.base import async_session
from app.common.browse import CaptchaError, extract_datalayer_script_html
from app.common.cache import INDEX_KEY, ITEMS_KEY
from app.common.models import Item

PRICE = Decimal("5.48")   # цена в tests/fixtures/page_with_datalayer.html


@pytest.fixture(autouse=True)
def fast_main(monkeypatch):
    monkeypatch.setattr(script, "RETRY_DELAY_SECONDS", 0)

    async def _noop_close():
        # настоящий close_redis закрыл бы общий клиент кеша для следующих тестов
        pass

    monkeypatch.setattr(main_module, "close_redis", _noop_close)


@pytest.fixture
def good_html(page_with_datalayer):
    return extract_datalayer_script_html(page_with_datalayer)


@pytest.fixture
def install_browser(monkeypatch):
    """handler(url) -> html либо бросает исключение. Возвращает список запрошенных url."""

    def _install(handler) -> list[str]:
        calls: list[str] = []

        async def fake(url, proxy=None, headless=False):
            calls.append(url)
            return handler(url)

        monkeypatch.setattr(script, "get_allegro_datalayer_html", fake)
        return calls

    return _install


async def fetch(item_id: int) -> Item:
    async with async_session() as session:
        return await session.get(Item, item_id)


async def test_full_cycle_updates_postgres_and_redis(
    make_item, redis_client, install_browser, good_html
):
    a = await make_item(url="https://allegro.pl/oferta/a")
    b = await make_item(url="https://allegro.pl/oferta/b")
    off = await make_item(url="https://allegro.pl/oferta/off", is_active=False)
    calls = install_browser(lambda url: good_html)

    await main_module.main()

    # неактивный товар не парсили и не трогали
    assert sorted(calls) == ["https://allegro.pl/oferta/a", "https://allegro.pl/oferta/b"]
    assert (await fetch(a.id)).last_price == PRICE
    assert (await fetch(b.id)).last_price == PRICE
    assert (await fetch(off.id)).last_price is None

    # в Redis попали только активные товары с ценой
    assert await redis_client.zrange(INDEX_KEY, 0, -1) == [str(a.id), str(b.id)]
    payload = json.loads(await redis_client.hget(ITEMS_KEY, str(a.id)))
    assert payload["price"] == "5.48"
    assert payload["url"] == "https://allegro.pl/oferta/a"
    assert payload["name"] == a.name


async def test_failed_item_keeps_old_price(
    make_item, redis_client, install_browser, good_html
):
    bad = await make_item(url="https://allegro.pl/oferta/bad", last_price=Decimal("1.00"))
    ok = await make_item(url="https://allegro.pl/oferta/ok")

    def handler(url):
        if "bad" in url:
            raise ValueError("boom")      # неожиданная ошибка: process_url вернёт None
        return good_html

    install_browser(handler)

    await main_module.main()

    assert (await fetch(bad.id)).last_price == Decimal("1.00")
    assert (await fetch(ok.id)).last_price == PRICE
    # в Redis у упавшего товара остаётся старая цена из БД
    assert json.loads(await redis_client.hget(ITEMS_KEY, str(bad.id)))["price"] == "1.00"
    assert json.loads(await redis_client.hget(ITEMS_KEY, str(ok.id)))["price"] == "5.48"


async def test_transient_errors_are_retried(make_item, install_browser, good_html):
    item = await make_item(url="https://allegro.pl/oferta/flaky")
    attempts = {"n": 0}

    def handler(url):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise PlaywrightError("timeout")
        if attempts["n"] == 2:
            raise CaptchaError("captcha")   # без прокси капча тоже повторяется
        return good_html

    install_browser(handler)

    await main_module.main()

    assert attempts["n"] == 3
    assert (await fetch(item.id)).last_price == PRICE


async def test_unparsable_page_leaves_item_untouched(
    make_item, redis_client, install_browser
):
    item = await make_item(url="https://allegro.pl/oferta/broken")
    install_browser(lambda url: "<script>dataLayer=not json</script>")

    await main_module.main()

    assert (await fetch(item.id)).last_price is None
    assert await redis_client.exists(ITEMS_KEY, INDEX_KEY) == 0


async def test_no_items_is_fine(redis_client, install_browser):
    calls = install_browser(lambda url: "unused")

    await main_module.main()

    assert calls == []
    assert await redis_client.dbsize() == 0


async def test_redis_failure_does_not_break_postgres_update(
    monkeypatch, make_item, install_browser, good_html
):
    item = await make_item(url="https://allegro.pl/oferta/a")
    install_browser(lambda url: good_html)

    async def broken_save(rows):
        raise RedisError("down")

    monkeypatch.setattr(main_module, "save_prices_to_redis", broken_save)

    await main_module.main()      # исключение наружу не вылетает

    assert (await fetch(item.id)).last_price == PRICE


async def test_second_run_overwrites_previous_prices(
    make_item, redis_client, install_browser, good_html
):
    item = await make_item(url="https://allegro.pl/oferta/a", last_price=Decimal("1.00"))
    install_browser(lambda url: good_html)

    await main_module.main()
    await main_module.main()

    assert (await fetch(item.id)).last_price == PRICE
    assert await redis_client.hlen(ITEMS_KEY) == 1