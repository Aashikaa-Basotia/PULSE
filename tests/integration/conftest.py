from __future__ import annotations

import os
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from engine.store.db import create_db_pool
from engine.store.migrate import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://pulse:pulse@localhost:5432/pulse",
)


@pytest_asyncio.fixture
async def db_pool() -> AsyncIterator[asyncpg.Pool]:
    pool = await create_db_pool(database_url=DATABASE_URL, min_size=1, max_size=20)
    await run_migrations(pool)
    yield pool
    await pool.close()


@pytest_asyncio.fixture
async def clean_db(db_pool: asyncpg.Pool) -> AsyncIterator[asyncpg.Pool]:
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            TRUNCATE TABLE
                workflow_events,
                tasks,
                activity_results,
                timers,
                dead_letters,
                schedules,
                workflows
            CASCADE
            """
        )
    yield db_pool


@pytest_asyncio.fixture
async def api_client(clean_db: asyncpg.Pool) -> AsyncIterator[AsyncClient]:
    from engine.api.app import create_app

    app = create_app(database_url=DATABASE_URL, run_startup_migrations=True)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
