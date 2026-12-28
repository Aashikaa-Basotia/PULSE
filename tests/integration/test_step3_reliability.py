from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from engine.api.app import create_app
from engine.core.retry import RetryPolicy
from engine.store.db import create_db_pool
from engine.store.migrate import run_migrations
from engine.store.tasks import (
    claim_task,
    complete_task_atomic,
    fail_task_atomic,
    get_activity_result,
    reap_expired_leases,
)
from engine.store.workflows import create_workflow
from engine.worker.worker import TaskResult, Worker
from fakes.inventory import create_inventory_app
from fakes.payment import create_payment_app

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://pulse:pulse@localhost:5433/pulse",
)


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    db = await create_db_pool(DATABASE_URL, min_size=2, max_size=20)
    await run_migrations(db)
    async with db.acquire() as conn:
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
    yield db
    await db.close()


@pytest_asyncio.fixture
async def api_client(pool: asyncpg.Pool) -> AsyncIterator[AsyncClient]:
    app = create_app(database_url=DATABASE_URL, run_startup_migrations=True)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


async def _seed_activity_task(
    pool: asyncpg.Pool,
    *,
    activity_name: str = "charge_payment",
    args: dict[str, Any] | None = None,
    command_id: int = 1,
    max_attempts: int = 3,
) -> tuple[uuid.UUID, uuid.UUID, str]:
    wf, _ = await create_workflow(pool, "order_workflow", {"order_id": "ord-1"})
    wf_id = wf["id"]
    task_id = uuid.uuid4()
    idem_key = f"{wf_id}:{command_id}"
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM tasks WHERE workflow_id = $1", wf_id)
        await conn.execute(
            """
            INSERT INTO tasks (
                id, workflow_id, kind, command_id, activity_name,
                args, idempotency_key, status, max_attempts
            )
            VALUES ($1, $2, 'ACTIVITY', $3, $4, $5, $6, 'PENDING', $7)
            """,
            task_id,
            wf_id,
            command_id,
            activity_name,
            args if args is not None else {"amount": 4200, "order_id": "ord-1"},
            idem_key,
            max_attempts,
        )
    return wf_id, task_id, idem_key


async def test_g4_effectively_once_payment_with_crash_and_cache(pool: asyncpg.Pool) -> None:
    """G4: Fake payment sees unique_applied==1 across crash-before-save retry, and 0 calls once cached."""
    payment_app = create_payment_app()
    inventory_app = create_inventory_app()

    wf_id, task_id, idem_key = await _seed_activity_task(
        pool,
        activity_name="charge_payment",
        args={"amount": 4200, "order_id": "ord-g4"},
        command_id=1,
        max_attempts=5,
    )

    async with AsyncClient(
        transport=ASGITransport(app=payment_app),
        base_url="http://payment",
    ) as pay_client:
        # Step 1: Worker A claims task, calls fake payment (succeeds), then CRASHES before saving activity_results.
        task_a = await claim_task(pool, worker_id="worker-a", lease_seconds=0.2)
        assert task_a is not None
        assert task_a["idempotency_key"] == idem_key

        resp_a = await pay_client.post(
            "/charge",
            json=task_a["args"],
            headers={"Idempotency-Key": idem_key},
        )
        assert resp_a.status_code == 200
        # Simulate crash before complete_task_atomic / saving activity_results:
        assert await get_activity_result(pool, idem_key) is None

        await asyncio.sleep(0.25)
        assert await reap_expired_leases(pool) == 1

        # Step 2: Worker B retries the same task with the same idempotency_key.
        async def charge_handler(task: dict[str, Any]) -> TaskResult:
            resp = await pay_client.post(
                "/charge",
                json=task["args"],
                headers={"Idempotency-Key": task["idempotency_key"]},
            )
            resp.raise_for_status()
            return TaskResult(
                event_type="ActivityCompleted",
                event_payload={"command_id": task["command_id"], "result": resp.json()},
                activity_result=resp.json(),
                next_task={"workflow_id": task["workflow_id"], "kind": "WORKFLOW"},
            )

        worker_b = Worker(pool=pool, worker_id="worker-b", handler=charge_handler)
        assert await worker_b.run_once() is True

        stats_after_retry = (await pay_client.get("/stats")).json()
        assert stats_after_retry["total_requests"] == 2
        assert stats_after_retry["unique_applied"] == 1
        assert stats_after_retry["per_key"][idem_key]["unique_applied"] == 1
        assert stats_after_retry["per_key"][idem_key]["total_requests"] == 2

        cached = await get_activity_result(pool, idem_key)
        assert cached is not None
        assert cached["charge_id"] == resp_a.json()["charge_id"]

        # Step 3: A subsequent replay/retry hits activity_results and sends 0 additional HTTP requests.
        replay_task_id = uuid.uuid4()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO tasks (
                    id, workflow_id, kind, command_id, activity_name,
                    args, idempotency_key, status, max_attempts
                )
                VALUES ($1, $2, 'ACTIVITY', 1, 'charge_payment', $3, $4, 'PENDING', 5)
                """,
                replay_task_id,
                wf_id,
                {"amount": 4200, "order_id": "ord-g4"},
                idem_key,
            )

        worker_c = Worker(pool=pool, worker_id="worker-c", handler=charge_handler)
        assert await worker_c.run_once() is True

        stats_after_cache = (await pay_client.get("/stats")).json()
        assert stats_after_cache["total_requests"] == 2  # unchanged: 0 new HTTP calls
        assert stats_after_cache["unique_applied"] == 1

    # Smoke-check fake inventory idempotency too.
    async with AsyncClient(
        transport=ASGITransport(app=inventory_app),
        base_url="http://inventory",
    ) as inv_client:
        r1 = await inv_client.post(
            "/reserve",
            json={"items": [{"sku": "A1", "qty": 2}]},
            headers={"Idempotency-Key": "inv-1"},
        )
        r2 = await inv_client.post(
            "/reserve",
            json={"items": [{"sku": "A1", "qty": 2}]},
            headers={"Idempotency-Key": "inv-1"},
        )
        assert r1.status_code == 200 and r1.json() == r2.json()
        inv_stats = (await inv_client.get("/stats")).json()
        assert inv_stats["total_requests"] == 2
        assert inv_stats["unique_applied"] == 1


async def test_g5_retries_backoff_dlq_and_redrive(
    pool: asyncpg.Pool,
    api_client: AsyncClient,
) -> None:
    """G5: Always-failing activity retries with jitter bounds, hits DLQ, appends ActivityFailed, then redrives."""
    wf_id, task_id, idem_key = await _seed_activity_task(
        pool,
        activity_name="charge_payment",
        args={"amount": 999},
        command_id=1,
        max_attempts=3,
    )

    policy = RetryPolicy(max_attempts=3, base=0.05, cap=0.2)
    should_fail = True
    attempt_calls = 0

    async def flaky_handler(task: dict[str, Any]) -> TaskResult:
        nonlocal attempt_calls
        attempt_calls += 1
        if should_fail:
            raise RuntimeError(f"gateway failure #{attempt_calls}")
        result = {"charged": True, "amount": task["args"]["amount"]}
        return TaskResult(
            event_type="ActivityCompleted",
            event_payload={"command_id": task["command_id"], "result": result},
            activity_result=result,
        )

    worker = Worker(
        pool=pool,
        worker_id="worker-retry",
        handler=flaky_handler,
        retry_policy=policy,
        poll_interval=0.01,
    )

    # Run attempts until task hits DEAD (exhausting max_attempts=3).
    for _ in range(3):
        claimed = False
        for _ in range(40):
            if await worker.run_once():
                claimed = True
                break
            await asyncio.sleep(0.015)
        assert claimed is True

    async with pool.acquire() as conn:
        task_row = await conn.fetchrow(
            "SELECT status, attempt, last_error FROM tasks WHERE id = $1",
            task_id,
        )
        assert task_row["status"] == "DEAD"
        assert task_row["attempt"] == 3
        assert "gateway failure #3" in task_row["last_error"]

        dlq_row = await conn.fetchrow(
            "SELECT task_id, workflow_id, activity_name, attempts, last_error FROM dead_letters WHERE task_id = $1",
            task_id,
        )
        assert dlq_row is not None
        assert dlq_row["attempts"] == 3

        events = await conn.fetch(
            "SELECT seq, type, payload FROM workflow_events WHERE workflow_id = $1 ORDER BY seq ASC",
            wf_id,
        )
        assert [e["type"] for e in events] == ["WorkflowStarted", "ActivityFailed"]
        assert events[1]["payload"]["command_id"] == 1

    # Inspect via GET /dlq
    dlq_resp = await api_client.get("/dlq")
    assert dlq_resp.status_code == 200
    items = dlq_resp.json()
    assert len(items) == 1
    assert items[0]["task_id"] == str(task_id)

    # Unknown task returns 404
    assert (await api_client.post(f"/dlq/{uuid.uuid4()}/redrive")).status_code == 404

    # Redrive via POST /dlq/{task_id}/redrive, fix activity, and confirm completion.
    redrive_resp = await api_client.post(f"/dlq/{task_id}/redrive")
    assert redrive_resp.status_code == 200
    assert redrive_resp.json()["status"] == "PENDING"

    should_fail = False
    # Drain both the follow-up WORKFLOW task (enqueued on DEAD) and the redriven ACTIVITY task.
    ran = 0
    while await worker.run_once():
        ran += 1
        assert ran <= 5
    assert ran >= 1

    async with pool.acquire() as conn:
        task_row = await conn.fetchrow("SELECT status FROM tasks WHERE id = $1", task_id)
        assert task_row["status"] == "DONE"
        dlq_count = await conn.fetchval(
            "SELECT count(*) FROM dead_letters WHERE task_id = $1",
            task_id,
        )
        assert dlq_count == 0
        assert await get_activity_result(pool, idem_key) == {"charged": True, "amount": 999}


async def test_fencing_rejects_stale_fail_task_atomic(pool: asyncpg.Pool) -> None:
    """A stale worker calling fail_task_atomic cannot retry or dead-letter a newer worker's task."""
    await _seed_activity_task(pool, max_attempts=3)
    task_a = await claim_task(pool, worker_id="worker-a", lease_seconds=0.1)
    assert task_a is not None
    token_a = task_a["fencing_token"]

    await asyncio.sleep(0.15)
    assert await reap_expired_leases(pool) == 1

    task_b = await claim_task(pool, worker_id="worker-b", lease_seconds=30.0)
    assert task_b is not None
    assert task_b["fencing_token"] > token_a

    # Stale Worker A tries to fail/dead-letter the task.
    assert (
        await fail_task_atomic(
            pool,
            task_id=task_a["id"],
            fencing_token=token_a,
            error_msg="stale error",
            dead_letter=True,
            command_id=1,
        )
        is False
    )

    # Worker B still owns and completes it cleanly.
    assert (
        await complete_task_atomic(
            pool,
            task_id=task_b["id"],
            fencing_token=task_b["fencing_token"],
        )
        is True
    )
