from sqlalchemy import func, select

from app.common.base import async_session, engine
from app.common.models import Item


async def test_app_uses_test_database():
    assert engine.url.database == "price_tracker_test"


async def test_tables_exist_and_are_empty():
    async with async_session() as session:
        assert await session.scalar(select(func.count()).select_from(Item)) == 0


async def test_ids_restart_a(make_item):
    assert (await make_item()).id == 1


async def test_ids_restart_b(make_item):
    assert (await make_item()).id == 1


async def test_redis_isolation_a(redis_client):
    await redis_client.set("k", "v")
    assert await redis_client.get("k") == "v"


async def test_redis_isolation_b(redis_client):
    assert await redis_client.dbsize() == 0