import asyncio
import json
import random
from decimal import Decimal

from patchright.async_api import async_playwright
from selectolax.lexbor import LexborHTMLParser


CAPTCHA_MARKERS = ("captcha-delivery.com", "allegrocaptcha.com")


class CaptchaError(RuntimeError):
    """Выбрасывается при обнаружении капчи DataDome."""


class DataLayerNotFoundError(LookupError):
    """Выбрасывается, если тег со script dataLayer не найден."""


def raise_if_captcha(html: str) -> None:
    if any(marker in html for marker in CAPTCHA_MARKERS):
        raise CaptchaError("Обнаружена капча")



def extract_datalayer_script_html(html: str) -> str | None:
    tree = LexborHTMLParser(html)
    for script in tree.css("script"):
        if "dataLayer=" in script.text():
            return script.html
    raise DataLayerNotFoundError("Тег <script> с dataLayer= не найден")


async def get_allegro_datalayer_html(
    url: str,
    proxy: dict[str, str] | None = None,
    headless: bool = False,
) -> str | None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=headless,
            proxy=proxy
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
            raise_if_captcha(html)

            return extract_datalayer_script_html(html)
        finally:
            await browser.close()


def get_price(html: str) -> Decimal:
    text = LexborHTMLParser(html).css_first("script").text()
    json_str = text.strip().removeprefix("dataLayer=")
    data = json.loads(json_str, parse_float=Decimal)
    return Decimal(data[0]["price"])