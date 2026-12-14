import itertools
import os
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest
import pytest_asyncio
import redis.asyncio as redis
from sqlalchemy import text

from app.common.base import async_session, engine
from app.common.models import Base, Item

ROOT = Path(__file__).resolve().parents[2]
TEST_DB_NAME = "price_tracker_test"


def pytest_collection_modifyitems(items):
    """Все тесты из tests/integration автоматически получают маркер integration."""
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integration)


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def services_up():
    # Защита: приложение обязано смотреть именно в тестовую БД
    if engine.url.database != TEST_DB_NAME:
        pytest.exit(f"Приложение подключено к БД {engine.url.database!r}, а не к тестовой. Остановка.", returncode=2)

    redis_url = urlparse(os.environ["REDIS_URL"])
    missing = [
        name
        for name, host, port in (
            ("Postgres", engine.url.host, engine.url.port),
            ("Redis", redis_url.hostname, redis_url.port),
        )
        if not _port_open(host, port)
    ]
    if missing:
        pytest.exit(
            f"Не запущены тестовые сервисы: {', '.join(missing)}. "
            "Выполни: docker compose -f docker-compose.test.yaml up -d --wait",
            returncode=2,
        )


@pytest.fixture(scope="session")
def migrated_db(services_up):
    """Схема создаётся настоящими миграциями Alembic (заодно проверяется, что они работают)."""
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=os.environ.copy(),
        check=True,
    )


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _dispose_engine():
    yield
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def clean_db(migrated_db):
    """Перед каждым тестом: пустые таблицы и счётчик id с единицы."""
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture(scope="session")
async def redis_client(services_up):
    client = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    yield client
    await client.aclose()


@pytest_asyncio.fixture(autouse=True)
async def clean_redis(redis_client):
    await redis_client.flushdb()


@pytest.fixture
def make_item():
    """Фабрика товаров: кладёт запись прямо в БД, не через тестируемые функции."""
    counter = itertools.count(1)

    async def _make(*, name=None, url=None, is_active=True, last_price=None) -> Item:
        n = next(counter)
        item = Item(
            name=name or f"Item {n}",
            url=url or f"https://allegro.pl/oferta/item-{n}",
            is_active=is_active,
            last_price=last_price,
        )
        async with async_session() as session:
            session.add(item)
            await session.commit()
            await session.refresh(item)
        return item

    return _make