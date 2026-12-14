import asyncio

import pytest
from patchright.async_api import Error as PlaywrightError

from app.common import script
from app.common.browse import CaptchaError, extract_datalayer_script_html, get_price

RETRIES = 3
PROXY_SLOTS = 2
A = {"server": "http://a"}
B = {"server": "http://b"}


class FakePool:
    """Заменяет ProxyPool: раздаёт прокси по кругу и запоминает, какие 'забанены'."""

    def __init__(self, proxies=None):
        self.proxies = proxies or []
        self.failed = []
        self._next = 0

    @property
    def enabled(self):
        return bool(self.proxies)

    async def acquire(self):
        if not self.proxies:
            return None
        proxy = self.proxies[self._next % len(self.proxies)]
        self._next += 1
        return proxy

    def mark_failed(self, proxy):
        if proxy:
            self.failed.append(proxy)


class FakeBrowser:
    """Заменяет get_allegro_datalayer_html: отдаёт ответы по очереди, последний повторяется."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []                     # какие прокси передавали

    async def __call__(self, url, proxy=None, headless=False):
        self.calls.append(proxy)
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, BaseException):
            raise response
        return response


@pytest.fixture(autouse=True)
def fast_settings(monkeypatch):
    monkeypatch.setattr(script, "RETRIES_PER_PROXY", RETRIES)
    monkeypatch.setattr(script, "MAX_PROXY_ATTEMPTS", PROXY_SLOTS)
    monkeypatch.setattr(script, "RETRY_DELAY_SECONDS", 0)     # без пауз между повторами


@pytest.fixture
def good_html(page_with_datalayer):
    return extract_datalayer_script_html(page_with_datalayer)


def install_browser(monkeypatch, *responses) -> FakeBrowser:
    browser = FakeBrowser(*responses)
    monkeypatch.setattr(script, "get_allegro_datalayer_html", browser)
    return browser


async def run(pool=None):
    pool = pool if pool is not None else FakePool()
    return await script.process_url(1, "https://allegro.pl/oferta/x-1", asyncio.Semaphore(1), pool)


async def test_success_first_try(monkeypatch, good_html):
    browser = install_browser(monkeypatch, good_html)
    assert await run() == (1, get_price(good_html))
    assert len(browser.calls) == 1


async def test_transient_error_then_success_without_proxy(monkeypatch, good_html):
    browser = install_browser(monkeypatch, PlaywrightError("timeout"), good_html)
    assert await run() == (1, get_price(good_html))
    assert len(browser.calls) == 2


async def test_all_retries_fail_without_proxy(monkeypatch):
    browser = install_browser(monkeypatch, PlaywrightError("timeout"))
    assert await run() is None
    assert len(browser.calls) == RETRIES


async def test_retries_same_proxy_then_switches(monkeypatch):
    pool = FakePool([A, B])
    browser = install_browser(monkeypatch, PlaywrightError("timeout"))
    assert await run(pool) is None
    assert browser.calls == [A] * RETRIES + [B] * RETRIES
    assert pool.failed == [A, B]


async def test_captcha_switches_proxy_immediately(monkeypatch):
    pool = FakePool([A, B])
    browser = install_browser(monkeypatch, CaptchaError("captcha"))
    assert await run(pool) is None
    assert browser.calls == [A, B]            # без повторов на забаненном прокси
    assert pool.failed == [A, B]


async def test_captcha_without_proxy_is_retried(monkeypatch):
    browser = install_browser(monkeypatch, CaptchaError("captcha"))
    assert await run() is None
    assert len(browser.calls) == RETRIES      # менять нечего, значит повторяем


async def test_success_after_proxy_switch(monkeypatch, good_html):
    pool = FakePool([A, B])
    browser = install_browser(monkeypatch, CaptchaError("captcha"), good_html)
    assert await run(pool) == (1, get_price(good_html))
    assert browser.calls == [A, B]
    assert pool.failed == [A]


async def test_unexpected_error_is_not_retried(monkeypatch):
    browser = install_browser(monkeypatch, ValueError("boom"))
    assert await run() is None
    assert len(browser.calls) == 1


async def test_unparsable_price_returns_none(monkeypatch):
    browser = install_browser(monkeypatch, "<script>dataLayer=not json</script>")
    assert await run() is None
    assert len(browser.calls) == 1