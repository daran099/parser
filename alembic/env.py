import asyncio
import os
from logging.config import fileConfig
from pathlib import Path
from urllib.parse import quote_plus

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.common.models import Base

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _build_db_url() -> str | None:
    # 1. Если в окружении уже есть готовый DATABASE_URL — берём его
    if db_url := os.getenv("DATABASE_URL", "").strip():
        return db_url

    # 2. Иначе собираем из POSTGRES_* (как в Docker)
    password = os.getenv("POSTGRES_PASSWORD", "")
    if not password:
        return None

    user = quote_plus(os.getenv("POSTGRES_USER", "tracker"))
    safe_password = quote_plus(password)
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "price_tracker_db")

    return f"postgresql+asyncpg://{user}:{safe_password}@{host}:{port}/{db}"


if resolved_url := _build_db_url():
    config.set_main_option("sqlalchemy.url", resolved_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()