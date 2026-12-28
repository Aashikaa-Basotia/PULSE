from __future__ import annotations

import asyncio

import asyncpg

from engine.store.tasks import reap_expired_leases


async def run_reaper_loop(
    pool: asyncpg.Pool,
    stop_event: asyncio.Event,
    *,
    interval_seconds: float = 5.0,
) -> None:
    """Periodically re-queue LEASED tasks whose leases have expired."""
    while not stop_event.is_set():
        await reap_expired_leases(pool)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass
