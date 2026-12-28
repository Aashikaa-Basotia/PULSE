from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest

import examples.data_pipeline as data_pipeline_mod
import examples.payment_settlement  # noqa: F401
import examples.report_generation  # noqa: F401
from engine.core.retry import RetryPolicy
from engine.scheduler.reaper import run_reaper_loop
from engine.scheduler.scheduler import run_scheduler_loop
from engine.store.workflows import create_workflow, get_workflow, get_workflow_events
from engine.worker.dispatcher import TaskDispatcher
from engine.worker.worker import Worker


async def _wait_for_status(
    pool: asyncpg.Pool,
    workflow_id: uuid.UUID,
    target_status: str,
    *,
    timeout: float = 10.0,
) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        wf = await get_workflow(pool, workflow_id)
        if wf is not None and wf["status"] == target_status:
            return wf
        await asyncio.sleep(0.05)
    wf = await get_workflow(pool, workflow_id)
    pytest.fail(f"Workflow {workflow_id} stayed in {wf['status'] if wf else None}, expected {target_status}")


async def test_payment_settlement_workflow_with_dlq_and_timer(
    clean_db: asyncpg.Pool,
) -> None:
    """Mixed succeeding & always-failing transactions: failures hit DLQ, timer fires, batch completes."""
    wf, _ = await create_workflow(
        clean_db,
        "payment_settlement_workflow",
        {
            "batch_id": "batch-2026-01",
            "delay_seconds": 0.2,
            "max_attempts": 2,
            "transactions": [
                {"tx_id": "tx-ok-1", "amount": 100},
                {"tx_id": "tx-bad-1", "amount": 250, "should_fail": True},
                {"tx_id": "tx-ok-2", "amount": 500},
            ],
        },
    )
    wf_id = wf["id"]

    dispatcher = TaskDispatcher(clean_db)
    worker = Worker(
        clean_db,
        "worker-settlement",
        dispatcher.handle_task,
        poll_interval=0.02,
        retry_policy=RetryPolicy(max_attempts=5, base=0.01, cap=0.05),
    )
    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(worker.run(stop_event))
    scheduler_task = asyncio.create_task(
        run_scheduler_loop(clean_db, stop_event, interval_seconds=0.05)
    )
    try:
        final = await _wait_for_status(clean_db, wf_id, "COMPLETED", timeout=10.0)
    finally:
        stop_event.set()
        await asyncio.gather(worker_task, scheduler_task)

    assert final["result"] == {
        "batch_id": "batch-2026-01",
        "total": 3,
        "settled_count": 2,
        "failed_count": 1,
        "settled": ["tx-ok-1", "tx-ok-2"],
        "failed": [
            {
                "tx_id": "tx-bad-1",
                "error": "RuntimeError: Settlement permanently failed for tx tx-bad-1",
            }
        ],
    }

    async with clean_db.acquire() as conn:
        dlq_rows = await conn.fetch(
            "SELECT activity_name, attempts, last_error FROM dead_letters WHERE workflow_id = $1",
            wf_id,
        )
    assert len(dlq_rows) == 1
    assert dlq_rows[0]["activity_name"] == "settle_transaction"
    assert dlq_rows[0]["attempts"] == 2

    events = await get_workflow_events(clean_db, wf_id)
    ev_types = [e["type"] for e in events]
    assert "TimerStarted" in ev_types
    assert "TimerFired" in ev_types
    assert "ActivityFailed" in ev_types
    assert ev_types[-1] == "WorkflowCompleted"


async def test_report_generation_heartbeat_prevents_reaper_steal(
    clean_db: asyncpg.Pool,
) -> None:
    """Slow activity (2.5s) outlives short lease (1.0s) via heartbeats and finishes on attempt 1."""
    wf, _ = await create_workflow(
        clean_db,
        "report_generation_workflow",
        {
            "report_id": "rpt-q4",
            "render_seconds": 2.5,
        },
    )
    wf_id = wf["id"]

    dispatcher = TaskDispatcher(clean_db)
    worker = Worker(
        clean_db,
        "worker-report",
        dispatcher.handle_task,
        lease_seconds=1.0,
        heartbeat_interval=0.25,
        poll_interval=0.02,
    )
    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(worker.run(stop_event))
    reaper_task = asyncio.create_task(
        run_reaper_loop(clean_db, stop_event, interval_seconds=0.15)
    )
    try:
        final = await _wait_for_status(clean_db, wf_id, "COMPLETED", timeout=10.0)
    finally:
        stop_event.set()
        await asyncio.gather(worker_task, reaper_task)

    assert final["result"] == {
        "report_id": "rpt-q4",
        "artifact": "reports/rpt-q4.pdf",
        "status": "PUBLISHED",
    }

    async with clean_db.acquire() as conn:
        render_task = await conn.fetchrow(
            """
            SELECT attempt, status
            FROM tasks
            WHERE workflow_id = $1 AND activity_name = 'render_large_report'
            """,
            wf_id,
        )
    assert render_task is not None
    assert render_task["status"] == "DONE"
    assert render_task["attempt"] == 1


async def test_data_pipeline_recovers_from_transient_failure(
    clean_db: asyncpg.Pool,
) -> None:
    """Extract -> transform -> load recovers from a transient failure via per-step retry policy."""
    pipeline_id = "pipe-42"
    data_pipeline_mod.configure_transient_failures({f"{pipeline_id}:transform": 2})

    try:
        wf, _ = await create_workflow(
            clean_db,
            "data_pipeline_workflow",
            {
                "pipeline_id": pipeline_id,
                "source": "s3://raw/orders",
                "destination": "dw.orders",
            },
        )
        wf_id = wf["id"]

        dispatcher = TaskDispatcher(clean_db)
        worker = Worker(
            clean_db,
            "worker-pipeline",
            dispatcher.handle_task,
            poll_interval=0.02,
            retry_policy=RetryPolicy(max_attempts=5, base=0.01, cap=0.05),
        )
        stop_event = asyncio.Event()
        worker_task = asyncio.create_task(worker.run(stop_event))
        try:
            final = await _wait_for_status(clean_db, wf_id, "COMPLETED", timeout=10.0)
        finally:
            stop_event.set()
            await asyncio.gather(worker_task)

        assert final["result"] == {
            "pipeline_id": pipeline_id,
            "destination": "dw.orders",
            "loaded_count": 4,
            "records": [10, 20, 30, 40],
            "status": "LOADED",
        }

        async with clean_db.acquire() as conn:
            transform_task = await conn.fetchrow(
                """
                SELECT attempt, max_attempts, status
                FROM tasks
                WHERE workflow_id = $1 AND activity_name = 'transform_data'
                """,
                wf_id,
            )
            extract_task = await conn.fetchrow(
                """
                SELECT max_attempts FROM tasks
                WHERE workflow_id = $1 AND activity_name = 'extract_data'
                """,
                wf_id,
            )
            load_task = await conn.fetchrow(
                """
                SELECT max_attempts FROM tasks
                WHERE workflow_id = $1 AND activity_name = 'load_data'
                """,
                wf_id,
            )

        assert extract_task["max_attempts"] == 3
        assert transform_task["max_attempts"] == 4
        assert load_task["max_attempts"] == 5
        assert transform_task["status"] == "DONE"
        assert transform_task["attempt"] == 3
    finally:
        data_pipeline_mod.configure_transient_failures({})
