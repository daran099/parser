import asyncio
import random
import sys
from pathlib import Path

from patchright.async_api import async_playwright

URL = sys.argv[1]
OUT = Path("/srv/debug")


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        try:
            context = await browser.new_context(
                locale="pl-PL",
                timezone_id="Europe/Warsaw",
                viewport={"width": 1366, "height": 768},
            )
            page = await context.new_page()
            response = await page.goto(URL, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(random.uniform(3.0, 5.0))
            html = await page.content()

            (OUT / "page.html").write_text(html, encoding="utf-8")
            await page.screenshot(path=str(OUT / "page.png"))

            print("status:", response.status if response else None)
            print("title:", await page.title())
            print("final url:", page.url)
            print("len html:", len(html))
            for marker in ("dataLayer", "captcha-delivery.com", "datadome", "robot"):
                print(f"{marker!r}:", marker.lower() in html.lower())
        finally:
            await browser.close()


asyncio.run(main())