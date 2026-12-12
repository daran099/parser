import asyncio
from decimal import Decimal

from patchright.async_api import Error as PlaywrightError

from app.common.browse import CaptchaError, get_allegro_datalayer_html, get_price
from app.common.config import MAX_PROXY_ATTEMPTS, RETRIES_PER_PROXY, RETRY_DELAY_SECONDS
from app.common.logger import logger
from app.common.proxy_pool import ProxyPool


async def process_url(
    item_id: int,
    url: str,
    semaphore: asyncio.Semaphore,
    pool: ProxyPool,
) -> tuple[int, Decimal] | None:
    proxy_slots = MAX_PROXY_ATTEMPTS if pool.enabled else 1

    for slot in range(1, proxy_slots + 1):
        async with semaphore:
            proxy = await pool.acquire()              # None, если прокси нет

            for attempt in range(1, RETRIES_PER_PROXY + 1):
                try:
                    html = await get_allegro_datalayer_html(url, proxy=proxy)
                except (CaptchaError, PlaywrightError) as exc:
                    logger.warning(
                        "Прокси %d/%d, попытка %d/%d не удалась (%s): %s",
                        slot, proxy_slots, attempt, RETRIES_PER_PROXY,
                        type(exc).__name__, url,
                    )
                    if isinstance(exc, CaptchaError) and pool.enabled:
                        break                         # капча = прокси забанен, повторять на нём нет смысла
                    if attempt < RETRIES_PER_PROXY:
                        await asyncio.sleep(RETRY_DELAY_SECONDS * attempt)
                    continue
                except Exception:
                    logger.exception("Ошибка при обработке %s", url)
                    return None

                try:
                    price = await asyncio.to_thread(get_price, html)
                except Exception:
                    logger.exception("Не удалось достать цену: %s", url)
                    return None
                return item_id, price

        pool.mark_failed(proxy)                       # повторы исчерпаны -> прокси отдыхает

    logger.error("Все попытки исчерпаны: %s", url)
    return None