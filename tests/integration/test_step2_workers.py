from __future__ import annotations

import asyncio
import os
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest_asyncio

from engine.scheduler.reaper import run_reaper_loop
from engine.store.db import create_db_pool
from engine.store.migrate import run_migrations
from engine.store.tasks import (
    claim_task,
    complete_task_atomic,
    extend_lease,
    reap_expired_leases,
)
from engine.store.workflows import create_workflow
from engine.worker.worker import TaskResult, Worker

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://pulse:pulse@localhost:5433/pulse",
)


@pytest_asyncio.fixture
async def worker_pool() -> AsyncIterator[asyncpg.Pool]:
    pool = await create_db_pool(DATABASE_URL, min_size=5, max_size=30)
    await run_migrations(pool)
    async with pool.acquire() as conn:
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
    yield pool
    await pool.close()


async def _seed_workflow(pool: asyncpg.Pool, wf_type: str = "test_workflow") -> uuid.UUID:
    wf, created = await create_workflow(pool, wf_type, {"seed": True})
    assert created is True
    return wf["id"]


async def _seed_tasks(
    pool: asyncpg.Pool,
    workflow_id: uuid.UUID,
    count: int,
    kind: str = "ACTIVITY",
) -> list[uuid.UUID]:
    ids = [uuid.uuid4() for _ in range(count)]
    async with pool.acquire() as conn:
        await conn.executemany(
            """
            INSERT INTO tasks (id, workflow_id, kind, command_id, activity_name, args, status)
            VALUES ($1, $2, $3, $4, 'noop', '{}'::jsonb, 'PENDING')
            """,
            [(tid, workflow_id, kind, idx) for idx, tid in enumerate(ids, start=1)],
        )
    return ids


async def test_g1_concurrent_claim_and_complete_1000_tasks(worker_pool: asyncpg.Pool) -> None:
    """G1: 20 concurrent workers claim & complete 1,000 tasks; each task wins exactly once."""
    wf_id = await _seed_workflow(worker_pool)
    # Remove the initial WORKFLOW task created by create_workflow so only the 1,000 seeded tasks exist.
    async with worker_pool.acquire() as conn:
        await conn.execute("DELETE FROM tasks WHERE workflow_id = $1", wf_id)

    task_count = 1000
    worker_count = 20
    seeded_ids = await _seed_tasks(worker_pool, wf_id, task_count)
    seeded_set = set(seeded_ids)

    completed_lock = asyncio.Lock()
    winning_completions: list[uuid.UUID] = []
    done_event = asyncio.Event()
    stop_event = asyncio.Event()

    async def handler(task: dict[str, Any]) -> TaskResult:
        return TaskResult()

    async def on_complete(task: dict[str, Any], won: bool) -> None:
        if won:
            async with completed_lock:
                winning_completions.append(task["id"])
                if len(winning_completions) >= task_count:
                    done_event.set()

    workers = [
        Worker(
            pool=worker_pool,
            worker_id=f"worker-{i}",
            handler=handler,
            lease_seconds=30.0,
            poll_interval=0.005,
            on_complete=on_complete,
        )
        for i in range(worker_count)
    ]

    worker_tasks = [asyncio.create_task(w.run(stop_event)) for w in workers]
    try:
        await asyncio.wait_for(done_event.wait(), timeout=30.0)
    finally:
        stop_event.set()
        await asyncio.gather(*worker_tasks)

    counts = Counter(winning_completions)
    assert len(winning_completions) == task_count
    assert set(counts.keys()) == seeded_set
    assert all(c == 1 for c in counts.values())

    async with worker_pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, status, attempt, fencing_token FROM tasks WHERE workflow_id = $1",
            wf_id,
        )
        assert len(rows) == task_count
        assert all(r["status"] == "DONE" for r in rows)
        assert all(r["attempt"] == 1 for r in rows)
        assert len({r["fencing_token"] for r in rows}) == task_count


async def test_g2_stale_worker_fenced_out_after_lease_expiry(worker_pool: asyncpg.Pool) -> None:
    """G2: A paused worker whose lease expired cannot extend or complete after a new worker takes over."""
    wf_id = await _seed_workflow(worker_pool)

    # Worker A claims the initial WORKFLOW task with a short 1s lease.
    task_a = await claim_task(worker_pool, worker_id="worker-a", lease_seconds=1.0)
    assert task_a is not None
    task_id = task_a["id"]
    token_a = task_a["fencing_token"]
    assert token_a is not None
    assert task_a["status"] == "LEASED"
    assert task_a["attempt"] == 1

    # Simulate Worker A pausing past lease expiry.
    await asyncio.sleep(1.15)

    # Reaper re-queues the expired lease.
    reaped = await reap_expired_leases(worker_pool)
    assert reaped == 1

    # Worker B claims and completes the task with a newer fencing token.
    task_b = await claim_task(worker_pool, worker_id="worker-b", lease_seconds=30.0)
    assert task_b is not None
    assert task_b["id"] == task_id
    token_b = task_b["fencing_token"]
    assert token_b > token_a
    assert task_b["attempt"] == 2

    won_b = await complete_task_atomic(
        worker_pool,
        task_id=task_id,
        fencing_token=token_b,
        event_type="ActivityCompleted",
        event_payload={"by": "worker-b"},
    )
    assert won_b is True

    # Resume Worker A: both extend_lease and complete_task_atomic must be rejected.
    extended_a = await extend_lease(
        worker_pool,
        task_id=task_id,
        fencing_token=token_a,
        lease_seconds=30.0,
    )
    assert extended_a is False

    won_a = await complete_task_atomic(
        worker_pool,
        task_id=task_id,
        fencing_token=token_a,
        event_type="ActivityCompleted",
        event_payload={"by": "worker-a-stale"},
    )
    assert won_a is False

    async with worker_pool.acquire() as conn:
        task_row = await conn.fetchrow(
            "SELECT status, fencing_token, lease_owner FROM tasks WHERE id = $1",
            task_id,
        )
        assert task_row["status"] == "DONE"
        assert task_row["fencing_token"] == token_b
        assert task_row["lease_owner"] == "worker-b"

        events = await conn.fetch(
            "SELECT seq, type, payload FROM workflow_events WHERE workflow_id = $1 ORDER BY seq ASC",
            wf_id,
        )
        assert [e["seq"] for e in events] == [1, 2]
        assert events[0]["type"] == "WorkflowStarted"
        assert events[1]["type"] == "ActivityCompleted"
        assert events[1]["payload"] == {"by": "worker-b"}


async def test_complete_task_atomic_enqueues_next_task(worker_pool: asyncpg.Pool) -> None:
    """Completing a task with next_task inserts the follow-up task in the same transaction."""
    wf_id = await _seed_workflow(worker_pool)
    task = await claim_task(worker_pool, worker_id="worker-1", lease_seconds=30.0)
    assert task is not None

    won = await complete_task_atomic(
        worker_pool,
        task_id=task["id"],
        fencing_token=task["fencing_token"],
        event_type="ActivityScheduled",
        event_payload={"command_id": 1, "name": "reserve_inventory", "args": {"sku": "A1"}},
        next_task={
            "workflow_id": wf_id,
            "kind": "ACTIVITY",
            "command_id": 1,
            "activity_name": "reserve_inventory",
            "args": {"sku": "A1"},
            "idempotency_key": f"{wf_id}:1",
        },
    )
    assert won is True

    async with worker_pool.acquire() as conn:
        pending = await conn.fetch(
            "SELECT kind, command_id, activity_name, idempotency_key, status FROM tasks WHERE workflow_id = $1 AND status = 'PENDING'",
            wf_id,
        )
        assert len(pending) == 1
        assert pending[0]["kind"] == "ACTIVITY"
        assert pending[0]["command_id"] == 1
        assert pending[0]["activity_name"] == "reserve_inventory"
        assert pending[0]["idempotency_key"] == f"{wf_id}:1"


async def test_heartbeat_keeps_lease_alive_against_reaper(worker_pool: asyncpg.Pool) -> None:
    """Active worker heartbeats keep the lease alive past the initial expiry so reaper does not steal it."""
    await _seed_workflow(worker_pool)

    stop_event = asyncio.Event()
    reaper_task = asyncio.create_task(
        run_reaper_loop(worker_pool, stop_event, interval_seconds=0.1)
    )

    completions: list[tuple[uuid.UUID, bool]] = []

    async def slow_handler(task: dict[str, Any]) -> TaskResult:
        # Sleep longer than the 0.6s lease; heartbeats every 0.2s must keep it owned.
        await asyncio.sleep(1.1)
        return TaskResult(
            event_type="ActivityCompleted",
            event_payload={"slow": True},
        )

    async def on_complete(task: dict[str, Any], won: bool) -> None:
        completions.append((task["id"], won))
        stop_event.set()

    worker = Worker(
        pool=worker_pool,
        worker_id="worker-slow",
        handler=slow_handler,
        lease_seconds=0.6,
        heartbeat_interval=0.2,
        poll_interval=0.05,
        on_complete=on_complete,
    )

    worker_task = asyncio.create_task(worker.run(stop_event))
    try:
        await asyncio.wait_for(asyncio.gather(worker_task, reaper_task), timeout=10.0)
    finally:
        stop_event.set()

    assert len(completions) == 1
    task_id, won = completions[0]
    assert won is True

    async with worker_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT status, attempt FROM tasks WHERE id = $1", task_id)
        assert row["status"] == "DONE"
        assert row["attempt"] == 1
