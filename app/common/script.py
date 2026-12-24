import asyncio

from patchright.async_api import Error as PlaywrightError

from app.common.browse import CaptchaError, get_allegro_datalayer_html, get_price
from app.common.config import (
    MAX_PROXY_ATTEMPTS,
    PROXY_COOLDOWN_SECONDS,
    RETRIES_PER_PROXY,
    RETRY_DELAY_SECONDS,
)
from app.common.logger import logger
from app.common.proxy_pool import ProxyPool
from app.common.schemas import ItemPrice


# У меня вопрос!!! А это нормально что одна функция такая длинная?
async def process_url(
    item_id: int,
    url: str,
    semaphore: asyncio.Semaphore,
    pool: ProxyPool,
) -> ItemPrice | None:
    proxy_slots = MAX_PROXY_ATTEMPTS if pool.enabled else 1

    for slot in range(1, proxy_slots + 1):
        async with semaphore:
            proxy = pool.acquire()

            for attempt in range(1, RETRIES_PER_PROXY + 1):
                try:
                    html = await get_allegro_datalayer_html(url, proxy=proxy)
                except (CaptchaError, PlaywrightError) as exc:
                    logger.warning(
                        f"Прокси {slot}/{proxy_slots}, попытка {attempt}/{RETRIES_PER_PROXY} "
                        f"не удалась ({type(exc).__name__}): {url}"
                    )
                    if isinstance(exc, CaptchaError) and pool.enabled:
                        break
                    if attempt < RETRIES_PER_PROXY:
                        await asyncio.sleep(RETRY_DELAY_SECONDS * attempt)
                    continue
                except Exception:  # noqa: BLE001
                    logger.exception(f"Ошибка при обработке {url}")
                    return None

                try:
                    price = get_price(html=html)
                except Exception:  # noqa: BLE001
                    logger.exception(f"Не удалось достать цену: {url}")
                    return None
                return ItemPrice(item_id=item_id, price=price)

        if slot < proxy_slots:
            await asyncio.sleep(PROXY_COOLDOWN_SECONDS)

    logger.error(f"Все попытки исчерпаны: {url}")
    return None
