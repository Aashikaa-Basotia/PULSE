from __future__ import annotations

import asyncio
import contextlib
import signal
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import asyncpg

from engine.core.retry import RetryPolicy, compute_backoff_delay, should_retry
from engine.observability.logging import log_context
from engine.observability.metrics import TASK_CLAIMS_TOTAL, TASK_RETRIES_TOTAL
from engine.store.tasks import (
    claim_task,
    complete_task_atomic,
    complete_workflow_task_atomic,
    extend_lease,
    fail_task_atomic,
    get_activity_result,
)


@dataclass(slots=True)
class TaskResult:
    """Outcome returned by a pluggable worker task handler."""

    event_type: str | None = None
    event_payload: dict[str, Any] | None = None
    next_task: dict[str, Any] | None = None
    activity_result: Any | None = None


@dataclass(slots=True)
class WorkflowTaskResult:
    """Outcome returned by a WORKFLOW replay handler."""

    events: list[tuple[str, dict[str, Any]]] | None = None
    next_tasks: list[dict[str, Any]] | None = None
    timers: list[dict[str, Any]] | None = None
    workflow_status: str | None = None
    workflow_result: Any | None = None


TaskHandler = Callable[[dict[str, Any]], Awaitable[TaskResult | WorkflowTaskResult | None]]
CompletionCallback = Callable[[dict[str, Any], bool], Awaitable[None]]


class Worker:
    """Polling worker loop with lease heartbeats, fencing tokens, idempotency cache, and retries."""

    def __init__(
        self,
        pool: asyncpg.Pool,
        worker_id: str,
        handler: TaskHandler,
        *,
        lease_seconds: float = 30.0,
        heartbeat_interval: float | None = None,
        poll_interval: float = 0.05,
        retry_policy: RetryPolicy | None = None,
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
        self.retry_policy = retry_policy or RetryPolicy()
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
        idempotency_key = task.get("idempotency_key")
        kind = str(task.get("kind") or "UNKNOWN")
        TASK_CLAIMS_TOTAL.labels(kind=kind).inc()

        with log_context(
            workflow_id=task.get("workflow_id"),
            task_id=task_id,
            fencing_token=fencing_token,
            worker_id=self.worker_id,
        ):
            return await self._execute_claimed_task(task, task_id, fencing_token, idempotency_key)

    async def _execute_claimed_task(
        self,
        task: dict[str, Any],
        task_id: Any,
        fencing_token: int,
        idempotency_key: str | None,
    ) -> bool:

        # Short-circuit activity execution if the outcome is already persisted in Postgres (G4).
        if task.get("kind") == "ACTIVITY" and idempotency_key is not None:
            cached = await get_activity_result(self.pool, idempotency_key)
            if cached is not None:
                won = await complete_task_atomic(
                    self.pool,
                    task_id=task_id,
                    fencing_token=fencing_token,
                    event_type="ActivityCompleted",
                    event_payload={
                        "command_id": task.get("command_id"),
                        "result": cached,
                        "cached": True,
                    },
                    next_task={"workflow_id": task["workflow_id"], "kind": "WORKFLOW"},
                    idempotency_key=idempotency_key,
                    activity_result=cached,
                )
                if self.on_complete is not None:
                    await self.on_complete(task, won)
                return True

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

            try:
                result = handler_task.result() or TaskResult()
            except Exception as exc:
                attempt = int(task.get("attempt") or 1)
                task_max_attempts = task.get("max_attempts")
                if should_retry(
                    attempt,
                    exc,
                    self.retry_policy,
                    task_max_attempts=task_max_attempts,
                ):
                    delay = compute_backoff_delay(attempt, self.retry_policy)
                    TASK_RETRIES_TOTAL.labels(kind=str(task.get("kind") or "UNKNOWN")).inc()
                    await fail_task_atomic(
                        self.pool,
                        task_id=task_id,
                        fencing_token=fencing_token,
                        error_msg=f"{type(exc).__name__}: {exc}",
                        retry_delay_seconds=delay,
                        dead_letter=False,
                        command_id=task.get("command_id"),
                    )
                else:
                    follow_up = (
                        {"workflow_id": task["workflow_id"], "kind": "WORKFLOW"}
                        if task.get("kind") == "ACTIVITY"
                        else None
                    )
                    await fail_task_atomic(
                        self.pool,
                        task_id=task_id,
                        fencing_token=fencing_token,
                        error_msg=f"{type(exc).__name__}: {exc}",
                        dead_letter=True,
                        command_id=task.get("command_id"),
                        next_task=follow_up,
                    )
                if self.on_complete is not None:
                    await self.on_complete(task, False)
                return True

            if isinstance(result, WorkflowTaskResult):
                won = await complete_workflow_task_atomic(
                    self.pool,
                    task_id=task_id,
                    fencing_token=fencing_token,
                    events=result.events,
                    next_tasks=result.next_tasks,
                    timers=result.timers,
                    workflow_status=result.workflow_status,
                    workflow_result=result.workflow_result,
                )
            else:
                won = await complete_task_atomic(
                    self.pool,
                    task_id=task_id,
                    fencing_token=fencing_token,
                    event_type=result.event_type,
                    event_payload=result.event_payload,
                    next_task=result.next_task,
                    idempotency_key=idempotency_key,
                    activity_result=result.activity_result,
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
