from __future__ import annotations

import asyncio

import asyncpg

from engine.observability.metrics import LEASE_EXPIRATIONS_TOTAL
from engine.store.schedules import fire_due_schedules
from engine.store.tasks import reap_expired_leases
from engine.store.timers import fire_due_timers

__all__ = [
    "fire_due_schedules",
    "fire_due_timers",
    "reap_expired_leases",
    "run_scheduler_loop",
]


async def run_scheduler_loop(
    pool: asyncpg.Pool,
    stop_event: asyncio.Event,
    *,
    interval_seconds: float = 0.5,
    timer_batch_size: int = 50,
    schedule_batch_size: int = 20,
) -> None:
    """Periodically fire due timers, reap expired leases, and fire due cron schedules."""
    while not stop_event.is_set():
        await fire_due_timers(pool, batch_size=timer_batch_size)
        reaped = await reap_expired_leases(pool)
        if reaped > 0:
            LEASE_EXPIRATIONS_TOTAL.inc(reaped)
        await fire_due_schedules(pool, batch_size=schedule_batch_size)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass
