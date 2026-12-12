import asyncio

from redis.exceptions import RedisError

from app.common.cache import save_prices_to_redis, close_redis
from app.common.config import MAX_CONCURRENT_REQUESTS, PROXIES, PROXY_COOLDOWN_SECONDS
from app.common.logger import logger
from app.common.proxy_pool import ProxyPool
from app.common.queries import update_prices, get_all_urls_for_update, get_all_prices
from app.common.script import process_url


async def main() -> None:
    items = await get_all_urls_for_update()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
    pool = ProxyPool(PROXIES, PROXY_COOLDOWN_SECONDS)

    results = await asyncio.gather(
        *(process_url(item_id, url, semaphore, pool) for item_id, url in items)
    )
    prices = dict(result for result in results if result is not None)

    await update_prices(prices)                          # 1. Postgres
    logger.info("Обновлено %d из %d", len(prices), len(items))

    try:                                                 # 2. Redis
        rows = await get_all_prices()
        await save_prices_to_redis(rows)
        logger.info("В Redis записано %d товаров", len(rows))
    except RedisError:
        logger.exception("Redis не обновлён")
    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())