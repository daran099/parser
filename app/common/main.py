import asyncio

from app.common.base import async_session
from app.common.config import MAX_CONCURRENT_REQUESTS, PROXIES
from app.common.logger import logger, setup_logger
from app.common.proxy_pool import ProxyPool
from app.common.schemas import Prices
from app.common.script import process_url
from app.common.storage import get_all_urls_for_update, update_prices


async def main() -> None:
    setup_logger()

    async with async_session() as session:
        items = await get_all_urls_for_update(session)

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    pool = ProxyPool(PROXIES)

    results = await asyncio.gather(
        *(process_url(item.id, item.url, semaphore, pool) for item in items.root)
    )
    prices = Prices.model_validate(
        {result.item_id: result.price for result in results if result is not None}
    )

    async with async_session() as session, session.begin():
        await update_prices(session, prices)

    logger.info(f"Обновлено {len(prices.root)} из {len(items.root)}")


if __name__ == "__main__":
    asyncio.run(main())
