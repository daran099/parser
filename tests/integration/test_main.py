from decimal import Decimal

import pytest
from patchright.async_api import Error as PlaywrightError

from app.common import main as main_module
from app.common import script
from app.common.base import async_session
from app.common.browse import CaptchaError, _extract_datalayer_script_html
from app.common.models import Item

PRICE = Decimal("5.48")  # цена в tests/fixtures/page_with_datalayer.html


@pytest.fixture(autouse=True)
def fast_main(monkeypatch):
    monkeypatch.setattr(script, "RETRY_DELAY_SECONDS", 0)


@pytest.fixture
def good_html(page_with_datalayer):
    return _extract_datalayer_script_html(page_with_datalayer)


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


async def fetch(item_id: int) -> Item | None:
    async with async_session() as session:
        return await session.get(Item, item_id)


async def test_full_cycle_updates_postgres(make_item, install_browser, good_html):
    a = await make_item(url="https://allegro.pl/oferta/a")
    b = await make_item(url="https://allegro.pl/oferta/b")
    calls = install_browser(lambda url: good_html)

    await main_module.main()

    assert sorted(calls) == [
        "https://allegro.pl/oferta/a",
        "https://allegro.pl/oferta/b",
    ]
    assert (await fetch(a.id)).last_price == PRICE
    assert (await fetch(b.id)).last_price == PRICE


async def test_failed_item_keeps_old_price(make_item, install_browser, good_html):
    bad = await make_item(
        url="https://allegro.pl/oferta/bad", last_price=Decimal("1.00")
    )
    ok = await make_item(url="https://allegro.pl/oferta/ok")

    def handler(url):
        if "bad" in url:
            raise ValueError("boom")  # неожиданная ошибка: process_url вернёт None
        return good_html

    install_browser(handler)

    await main_module.main()

    assert (await fetch(bad.id)).last_price == Decimal("1.00")
    assert (await fetch(ok.id)).last_price == PRICE


async def test_transient_errors_are_retried(make_item, install_browser, good_html):
    item = await make_item(url="https://allegro.pl/oferta/flaky")
    attempts = {"n": 0}

    def handler(url):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise PlaywrightError("timeout")
        if attempts["n"] == 2:
            raise CaptchaError("captcha")  # без прокси капча тоже повторяется
        return good_html

    install_browser(handler)

    await main_module.main()

    assert attempts["n"] == 3
    assert (await fetch(item.id)).last_price == PRICE


async def test_unparsable_page_leaves_item_untouched(make_item, install_browser):
    item = await make_item(url="https://allegro.pl/oferta/broken")
    install_browser(lambda url: "<script>dataLayer=not json</script>")

    await main_module.main()

    assert (await fetch(item.id)).last_price is None


async def test_no_items_is_fine(install_browser):
    calls = install_browser(lambda url: "unused")

    await main_module.main()

    assert calls == []


async def test_second_run_overwrites_previous_prices(
    make_item, install_browser, good_html
):
    item = await make_item(
        url="https://allegro.pl/oferta/a", last_price=Decimal("1.00")
    )
    install_browser(lambda url: good_html)

    await main_module.main()
    await main_module.main()

    assert (await fetch(item.id)).last_price == PRICE
