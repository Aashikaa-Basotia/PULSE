from __future__ import annotations

import asyncio
import logging
import os
import socket
import uuid

import examples.order_saga  # noqa: F401 — registers order_workflow and its activities
from engine.core.retry import RetryPolicy
from engine.store.db import create_db_pool, get_database_url
from engine.store.migrate import run_migrations
from engine.worker.dispatcher import TaskDispatcher
from engine.worker.worker import Worker, install_signal_handlers

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("pulse.worker")


async def main() -> None:
    dsn = get_database_url()
    worker_id = os.environ.get("WORKER_ID") or f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
    lease_seconds = float(os.environ.get("WORKER_LEASE_SECONDS", "30.0"))
    poll_interval = float(os.environ.get("WORKER_POLL_INTERVAL", "0.05"))
    retry_base = float(os.environ.get("RETRY_BASE_SECONDS", "1.0"))
    retry_cap = float(os.environ.get("RETRY_CAP_SECONDS", "60.0"))

    logger.info(
        "Starting worker=%s lease_seconds=%.1f poll_interval=%.2f payment_url=%s inventory_url=%s",
        worker_id,
        lease_seconds,
        poll_interval,
        os.environ.get("PAYMENT_URL", "http://localhost:8003"),
        os.environ.get("INVENTORY_URL", "http://localhost:8002"),
    )

    pool = await create_db_pool(dsn, min_size=1, max_size=5)
    try:
        await run_migrations(pool)
        dispatcher = TaskDispatcher(pool)
        retry_policy = RetryPolicy(max_attempts=5, base=retry_base, cap=retry_cap)
        worker = Worker(
            pool=pool,
            worker_id=worker_id,
            handler=dispatcher.handle_task,
            lease_seconds=lease_seconds,
            poll_interval=poll_interval,
            retry_policy=retry_policy,
        )
        stop_event = asyncio.Event()
        install_signal_handlers(stop_event)
        await worker.run(stop_event)
    finally:
        await pool.close()
        logger.info("Worker %s stopped", worker_id)


if __name__ == "__main__":
    asyncio.run(main())
