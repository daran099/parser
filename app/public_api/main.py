import json
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI, HTTPException, Query

from app.common.cache import ITEMS_KEY, INDEX_KEY
from app.common.config import REDIS_URL
from app.common.schemas import ItemId

r = redis.from_url(REDIS_URL, decode_responses=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await r.aclose()


app = FastAPI(title="Public API", lifespan=lifespan)


@app.get("/prices")
async def list_prices(
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
):
    async with r.pipeline(transaction=False) as pipe:
        pipe.zrange(INDEX_KEY, offset, offset + limit - 1)
        pipe.zcard(INDEX_KEY)
        ids, total = await pipe.execute()

    raw = await r.hmget(ITEMS_KEY, ids) if ids else []
    items = [{"id": int(i), **json.loads(v)} for i, v in zip(ids, raw) if v]
    return {"total": total, "offset": offset, "limit": limit, "items": items}


@app.get("/prices/{item_id}")
async def get_price(item_id: ItemId):
    raw = await r.hget(ITEMS_KEY, item_id)
    if raw is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return {"id": item_id, **json.loads(raw)}