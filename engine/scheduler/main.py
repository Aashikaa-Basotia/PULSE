from __future__ import annotations

import asyncio
import os

from engine.observability.logging import configure_logging
from engine.scheduler.scheduler import run_scheduler_loop
from engine.store.db import create_db_pool, get_database_url
from engine.store.migrate import run_migrations
from engine.worker.worker import install_signal_handlers


async def main() -> None:
    configure_logging()
    dsn = get_database_url()
    interval_seconds = float(os.environ.get("SCHEDULER_INTERVAL_SECONDS", "0.5"))

    pool = await create_db_pool(dsn)
    try:
        await run_migrations(pool)
        stop_event = asyncio.Event()
        install_signal_handlers(stop_event)
        await run_scheduler_loop(
            pool,
            stop_event,
            interval_seconds=interval_seconds,
        )
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
