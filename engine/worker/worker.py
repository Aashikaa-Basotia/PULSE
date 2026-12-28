from __future__ import annotations

import asyncio
import contextlib
import signal
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import asyncpg

from engine.store.tasks import claim_task, complete_task_atomic, extend_lease


@dataclass(slots=True)
class TaskResult:
    """Outcome returned by a pluggable worker task handler."""

    event_type: str | None = None
    event_payload: dict[str, Any] | None = None
    next_task: dict[str, Any] | None = None


TaskHandler = Callable[[dict[str, Any]], Awaitable[TaskResult | None]]
CompletionCallback = Callable[[dict[str, Any], bool], Awaitable[None]]


class Worker:
    """Polling worker loop with lease heartbeats and fencing-token completion."""

    def __init__(
        self,
        pool: asyncpg.Pool,
        worker_id: str,
        handler: TaskHandler,
        *,
        lease_seconds: float = 30.0,
        heartbeat_interval: float | None = None,
        poll_interval: float = 0.05,
        on_complete: CompletionCallback | None = None,
    ) -> None:
        self.pool = pool
        self.worker_id = worker_id
        self.handler = handler
        self.lease_seconds = lease_seconds
        self.heartbeat_interval = (
            heartbeat_interval if heartbeat_interval is not None else lease_seconds / 3.0
        )
        self.poll_interval = poll_interval
        self.on_complete = on_complete

    async def _heartbeat_loop(
        self,
        task_id: Any,
        fencing_token: int,
        lease_lost: asyncio.Event,
    ) -> None:
        while True:
            await asyncio.sleep(self.heartbeat_interval)
            alive = await extend_lease(
                self.pool,
                task_id=task_id,
                fencing_token=fencing_token,
                lease_seconds=self.lease_seconds,
            )
            if not alive:
                lease_lost.set()
                return

    async def run_once(self) -> bool:
        """Claim and execute at most one task. Returns True if a task was claimed."""
        task = await claim_task(
            self.pool,
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
        )
        if task is None:
            return False

        task_id = task["id"]
        fencing_token = task["fencing_token"]
        lease_lost = asyncio.Event()

        heartbeat = asyncio.create_task(
            self._heartbeat_loop(task_id, fencing_token, lease_lost)
        )
        handler_task = asyncio.create_task(self.handler(task))
        lost_waiter = asyncio.create_task(lease_lost.wait())

        try:
            done, pending = await asyncio.wait(
                {handler_task, lost_waiter},
                return_when=asyncio.FIRST_COMPLETED,
            )

            for pending_task in pending:
                pending_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await pending_task

            if lease_lost.is_set() or handler_task not in done:
                # Lease was lost while running: discard result and never commit stale state.
                if self.on_complete is not None:
                    await self.on_complete(task, False)
                return True

            result = handler_task.result() or TaskResult()
            won = await complete_task_atomic(
                self.pool,
                task_id=task_id,
                fencing_token=fencing_token,
                event_type=result.event_type,
                event_payload=result.event_payload,
                next_task=result.next_task,
            )
            if self.on_complete is not None:
                await self.on_complete(task, won)
            return True
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat
            if not lost_waiter.done():
                lost_waiter.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await lost_waiter

    async def run(self, stop_event: asyncio.Event) -> None:
        """Continuously poll and execute tasks until stop_event is set."""
        while not stop_event.is_set():
            claimed = await self.run_once()
            if not claimed:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=self.poll_interval)
                except asyncio.TimeoutError:
                    pass


def install_signal_handlers(stop_event: asyncio.Event) -> None:
    """Best-effort SIGINT/SIGTERM handlers for graceful shutdown."""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)
