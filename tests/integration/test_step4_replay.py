from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from engine.core.replay import replay_workflow
from engine.core.retry import RetryPolicy
from engine.store.db import create_db_pool
from engine.store.migrate import run_migrations
from engine.store.workflows import append_event, create_workflow, get_workflow, get_workflow_events
from engine.worker.dispatcher import TaskDispatcher
from engine.worker.worker import Worker
from examples.order_saga import configure_clients, order_workflow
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


async def _drain_worker(worker: Worker, max_steps: int = 50) -> None:
    for _ in range(max_steps):
        claimed = await worker.run_once()
        if not claimed:
            await asyncio.sleep(0.02)
            if not await worker.run_once():
                break


async def test_order_saga_happy_path_and_g6_clean_replay(pool: asyncpg.Pool) -> None:
    """Happy path: reserve -> charge -> TimerStarted/TimerFired -> ship -> COMPLETED + clean G6 replay."""
    inv_app = create_inventory_app()
    pay_app = create_payment_app()

    async with (
        AsyncClient(transport=ASGITransport(app=inv_app), base_url="http://inventory") as inv_client,
        AsyncClient(transport=ASGITransport(app=pay_app), base_url="http://payment") as pay_client,
    ):
        configure_clients(inventory_client=inv_client, payment_client=pay_client)
        try:
            order = {
                "order_id": "ord-happy-1",
                "items": [{"sku": "SKU-1", "qty": 2}],
                "amount": 5500,
                "delay_seconds": 10,
            }
            wf, _ = await create_workflow(pool, "order_workflow", order)
            wf_id = wf["id"]

            dispatcher = TaskDispatcher(pool)
            worker = Worker(
                pool=pool,
                worker_id="worker-saga",
                handler=dispatcher.handle_task,
                retry_policy=RetryPolicy(max_attempts=5, base=0.01, cap=0.05),
                poll_interval=0.01,
            )

            await _drain_worker(worker)

            # Workflow should now be suspended waiting on the timer.
            wf_mid = await get_workflow(pool, wf_id)
            assert wf_mid["status"] == "RUNNING"

            events_mid = await get_workflow_events(pool, wf_id)
            timer_started = [e for e in events_mid if e["type"] == "TimerStarted"]
            assert len(timer_started) == 1
            timer_cmd_id = timer_started[0]["payload"]["command_id"]

            async with pool.acquire() as conn:
                timer_row = await conn.fetchrow(
                    "SELECT command_id, fired FROM timers WHERE workflow_id = $1",
                    wf_id,
                )
                assert timer_row is not None
                assert timer_row["command_id"] == timer_cmd_id
                assert timer_row["fired"] is False

                # Manually simulate TimerFired for Step 4 (scheduler fires timers in Step 5).
                async with conn.transaction():
                    await conn.execute(
                        "UPDATE timers SET fired = true WHERE workflow_id = $1 AND command_id = $2",
                        wf_id,
                        timer_cmd_id,
                    )
                    await append_event(conn, wf_id, "TimerFired", {"command_id": timer_cmd_id})
                    await conn.execute(
                        "INSERT INTO tasks (id, workflow_id, kind, status) VALUES ($1, $2, 'WORKFLOW', 'PENDING')",
                        uuid.uuid4(),
                        wf_id,
                    )

            await _drain_worker(worker)

            wf_done = await get_workflow(pool, wf_id)
            assert wf_done["status"] == "COMPLETED"
            assert wf_done["result"]["status"] == "SHIPPED"

            events = await get_workflow_events(pool, wf_id)
            assert [e["seq"] for e in events] == list(range(1, len(events) + 1))

            # Verify G6: replay from scratch with zero side effects produces identical result.
            pay_stats_before = (await pay_client.get("/stats")).json()
            inv_stats_before = (await inv_client.get("/stats")).json()
            replay_outcome = await replay_workflow(wf_id, order_workflow, order, events)
            assert replay_outcome.status == "COMPLETED"
            assert replay_outcome.result == wf_done["result"]
            assert (await pay_client.get("/stats")).json() == pay_stats_before
            assert (await inv_client.get("/stats")).json() == inv_stats_before
            assert pay_stats_before["unique_applied"] == 1
            assert inv_stats_before["unique_applied"] == 1
        finally:
            configure_clients()


async def test_order_saga_compensation_on_payment_failure(pool: asyncpg.Pool) -> None:
    """Compensation path: reserve -> charge exhausts retries (DLQ) -> release_inventory -> FAILED."""
    inv_app = create_inventory_app()
    pay_app = create_payment_app()

    async with (
        AsyncClient(transport=ASGITransport(app=inv_app), base_url="http://inventory") as inv_client,
        AsyncClient(transport=ASGITransport(app=pay_app), base_url="http://payment") as pay_client,
    ):
        await pay_client.post("/config", json={"fail_rate": 1.0})
        configure_clients(inventory_client=inv_client, payment_client=pay_client)
        try:
            order = {
                "order_id": "ord-fail-1",
                "items": [{"sku": "SKU-9", "qty": 1}],
                "amount": 9900,
                "delay_seconds": 1,
            }
            wf, _ = await create_workflow(pool, "order_workflow", order)
            wf_id = wf["id"]

            dispatcher = TaskDispatcher(pool)
            worker = Worker(
                pool=pool,
                worker_id="worker-saga-comp",
                handler=dispatcher.handle_task,
                retry_policy=RetryPolicy(max_attempts=5, base=0.01, cap=0.03),
                poll_interval=0.01,
            )

            # Run enough iterations accounting for tiny retry backoff delays.
            for _ in range(120):
                wf_now = await get_workflow(pool, wf_id)
                if wf_now["status"] != "RUNNING":
                    break
                claimed = await worker.run_once()
                if not claimed:
                    await asyncio.sleep(0.015)

            wf_final = await get_workflow(pool, wf_id)
            assert wf_final["status"] == "FAILED"

            events = await get_workflow_events(pool, wf_id)
            assert [e["seq"] for e in events] == list(range(1, len(events) + 1))

            scheduled_names = [
                e["payload"]["name"] for e in events if e["type"] == "ActivityScheduled"
            ]
            assert scheduled_names == [
                "reserve_inventory",
                "charge_payment",
                "release_inventory",
            ]

            async with pool.acquire() as conn:
                dlq_rows = await conn.fetch(
                    "SELECT activity_name, attempts FROM dead_letters WHERE workflow_id = $1",
                    wf_id,
                )
                assert len(dlq_rows) == 1
                assert dlq_rows[0]["activity_name"] == "charge_payment"
                assert dlq_rows[0]["attempts"] == 5

            inv_stats = (await inv_client.get("/stats")).json()
            assert inv_stats["unique_applied"] == 2  # 1 reserve + 1 release (zero leaked reservations)
        finally:
            configure_clients()
