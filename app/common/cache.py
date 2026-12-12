import json

import redis.asyncio as redis

from app.common.config import REDIS_URL

ITEMS_KEY = "prices:items"   # hash: id -> JSON с данными товара
INDEX_KEY = "prices:index"   # sorted set: id (score = id), нужен для пагинации
TTL_SECONDS = 60 * 60        # 4 цикла по 15 минут

_client = redis.from_url(REDIS_URL, decode_responses=True)


async def save_prices_to_redis(rows) -> None:
    items = {
        str(row.id): json.dumps({
            "name": row.name,
            "url": row.url,
            "price": str(row.last_price),
            "updated_at": row.updated_at.isoformat(),
        })
        for row in rows
    }
    index = {str(row.id): row.id for row in rows}

    tmp_items, tmp_index = f"{ITEMS_KEY}:tmp", f"{INDEX_KEY}:tmp"

    async with _client.pipeline(transaction=True) as pipe:
        pipe.delete(tmp_items, tmp_index)
        if items:
            pipe.hset(tmp_items, mapping=items)
            pipe.zadd(tmp_index, index)
            pipe.expire(tmp_items, TTL_SECONDS)
            pipe.expire(tmp_index, TTL_SECONDS)
            pipe.rename(tmp_items, ITEMS_KEY)
            pipe.rename(tmp_index, INDEX_KEY)
        else:
            pipe.delete(ITEMS_KEY, INDEX_KEY)
        await pipe.execute()


async def close_redis() -> None:
    await _client.aclose()