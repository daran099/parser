import asyncio
import json
import random
from decimal import Decimal
from typing import cast

from patchright.async_api import ProxySettings, async_playwright
from selectolax.lexbor import LexborHTMLParser

CAPTCHA_MARKERS = ("captcha-delivery.com", "allegrocaptcha.com")


class CaptchaError(RuntimeError):
    """Выбрасывается при обнаружении капчи DataDome."""


class DataLayerNotFoundError(LookupError):
    """Выбрасывается, если тег со script dataLayer не найден."""


def _raise_if_captcha(html: str) -> None:
    if any(marker in html for marker in CAPTCHA_MARKERS):
        raise CaptchaError("Обнаружена капча")


def _extract_datalayer_script_html(html: str) -> str:
    tree = LexborHTMLParser(html)
    for script in tree.css("script"):
        if "dataLayer=" in script.text():
            script_html = script.html
            if script_html is not None:
                return script_html
    raise DataLayerNotFoundError("Тег <script> с dataLayer= не найден")


async def get_allegro_datalayer_html(
    url: str,
    proxy: dict[str, str] | None = None,
    headless: bool = False,
) -> str:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=headless,
            proxy=cast(ProxySettings | None, proxy),
        )

        try:
            context = await browser.new_context(
                locale="pl-PL",
                timezone_id="Europe/Warsaw",
                viewport={"width": 1366, "height": 768},
            )
            page = await context.new_page()

            await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(random.uniform(3.0, 5.0))
            await page.mouse.wheel(0, random.randint(300, 700))
            await asyncio.sleep(random.uniform(1.0, 2.0))

            html = await page.content()
            _raise_if_captcha(html)

            return _extract_datalayer_script_html(html)
        finally:
            await browser.close()


def get_price(html: str) -> Decimal:
    if not html:
        raise ValueError("Empty or None HTML passed to get_price")

    script = LexborHTMLParser(html).css_first("script")
    if script is None:
        raise ValueError("В HTML нет тега <script> с dataLayer")

    text = script.text()
    json_str = text.strip().removeprefix("dataLayer=")
    data = json.loads(json_str, parse_float=Decimal)
    return Decimal(data[0]["price"])
