from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg
import pytest
from httpx import AsyncClient

from engine.worker.dispatcher import TaskDispatcher
from engine.worker.worker import Worker
from sdk.decorators import activity, workflow


async def _run_workers_until(
    pool: asyncpg.Pool,
    predicate,
    *,
    num_workers: int = 1,
    timeout: float = 5.0,
) -> None:
    dispatcher = TaskDispatcher(pool)
    stop_event = asyncio.Event()
    workers = [
        Worker(pool, f"worker-{i}", dispatcher.handle_task, poll_interval=0.02)
        for i in range(num_workers)
    ]
    tasks = [asyncio.create_task(w.run(stop_event)) for w in workers]
    try:
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if await predicate():
                return
            await asyncio.sleep(0.03)
        raise AssertionError("Timed out waiting for condition")
    finally:
        stop_event.set()
        await asyncio.gather(*tasks)


async def test_timer_fires_and_workflow_completes(
    clean_db: asyncpg.Pool,
    api_client: AsyncClient,
) -> None:
    """A workflow calling ctx.sleep wakes up via the scheduler and reaches COMPLETED."""
    from engine.scheduler.scheduler import run_scheduler_loop

    @workflow(name="step5_timer_workflow")
    async def step5_timer_workflow(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
        await ctx.sleep(timedelta(seconds=0.3))
        return {"woke": True, "label": payload["label"]}

    resp = await api_client.post(
        "/workflows",
        json={"type": "step5_timer_workflow", "input": {"label": "alarm"}},
    )
    assert resp.status_code == 201
    wf_id = uuid.UUID(resp.json()["id"])

    dispatcher = TaskDispatcher(clean_db)
    worker = Worker(clean_db, "worker-timer", dispatcher.handle_task, poll_interval=0.02)
    stop_event = asyncio.Event()

    worker_task = asyncio.create_task(worker.run(stop_event))
    scheduler_task = asyncio.create_task(
        run_scheduler_loop(clean_db, stop_event, interval_seconds=0.05)
    )
    try:
        deadline = asyncio.get_running_loop().time() + 5.0
        while asyncio.get_running_loop().time() < deadline:
            wf_resp = await api_client.get(f"/workflows/{wf_id}")
            assert wf_resp.status_code == 200
            if wf_resp.json()["status"] == "COMPLETED":
                break
            await asyncio.sleep(0.03)
        else:
            pytest.fail("Timer workflow did not reach COMPLETED in time")
    finally:
        stop_event.set()
        await asyncio.gather(worker_task, scheduler_task)

    wf_resp = await api_client.get(f"/workflows/{wf_id}")
    data = wf_resp.json()
    assert data["status"] == "COMPLETED"
    assert data["result"] == {"woke": True, "label": "alarm"}

    events_resp = await api_client.get(f"/workflows/{wf_id}/events")
    event_types = [e["type"] for e in events_resp.json()]
    assert "TimerStarted" in event_types
    assert "TimerFired" in event_types
    assert event_types[-1] == "WorkflowCompleted"


async def test_duplicate_scheduler_cron_starts_single_workflow(
    clean_db: asyncpg.Pool,
    api_client: AsyncClient,
) -> None:
    """Two concurrent schedulers firing a due cron schedule start exactly 1 workflow."""
    from engine.scheduler.scheduler import fire_due_schedules

    due_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    create_resp = await api_client.post(
        "/schedules",
        json={
            "workflow_type": "step5_cron_wf",
            "input": {"job": "nightly"},
            "cron": "*/5 * * * *",
            "next_run_at": due_at.isoformat(),
        },
    )
    assert create_resp.status_code == 201
    sched = create_resp.json()
    schedule_id = sched["id"]

    list_resp = await api_client.get("/schedules")
    assert list_resp.status_code == 200
    assert any(s["id"] == schedule_id for s in list_resp.json())

    # Fire two scheduler instances concurrently against the same due schedule.
    await asyncio.gather(
        fire_due_schedules(clean_db, batch_size=20),
        fire_due_schedules(clean_db, batch_size=20),
    )

    async with clean_db.acquire() as conn:
        wf_count = await conn.fetchval(
            "SELECT COUNT(*) FROM workflows WHERE type = 'step5_cron_wf'"
        )
        updated_next = await conn.fetchval(
            "SELECT next_run_at FROM schedules WHERE id = $1",
            uuid.UUID(schedule_id),
        )

    assert wf_count == 1
    assert updated_next > datetime.now(timezone.utc)


async def test_signal_suspends_and_resumes_workflow(
    clean_db: asyncpg.Pool,
    api_client: AsyncClient,
) -> None:
    """Workflow calling ctx.wait_for_signal suspends until signalled, then completes."""

    @workflow(name="step5_signal_wf")
    async def step5_signal_wf(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
        approval = await ctx.wait_for_signal("approved")
        return {"order_id": payload["order_id"], "approval": approval}

    resp = await api_client.post(
        "/workflows",
        json={"type": "step5_signal_wf", "input": {"order_id": "ord-123"}},
    )
    assert resp.status_code == 201
    wf_id = uuid.UUID(resp.json()["id"])

    dispatcher = TaskDispatcher(clean_db)
    worker = Worker(clean_db, "worker-signal", dispatcher.handle_task, poll_interval=0.02)

    # First run: workflow should suspend waiting for "approved".
    claimed = await worker.run_once()
    assert claimed is True

    wf_resp = await api_client.get(f"/workflows/{wf_id}")
    assert wf_resp.json()["status"] == "RUNNING"

    # Send the signal via API.
    sig_resp = await api_client.post(
        f"/workflows/{wf_id}/signal",
        json={"name": "approved", "payload": {"by": "alice", "ok": True}},
    )
    assert sig_resp.status_code == 200

    # Resume with worker: workflow should consume the signal payload and complete.
    async def is_completed() -> bool:
        r = await api_client.get(f"/workflows/{wf_id}")
        return r.json()["status"] == "COMPLETED"

    await _run_workers_until(clean_db, is_completed, num_workers=1)

    wf_final = (await api_client.get(f"/workflows/{wf_id}")).json()
    assert wf_final["status"] == "COMPLETED"
    assert wf_final["result"] == {
        "order_id": "ord-123",
        "approval": {"by": "alice", "ok": True},
    }


async def test_cancellation_stops_workflow_replay(
    clean_db: asyncpg.Pool,
    api_client: AsyncClient,
) -> None:
    """Cancelling a multi-step workflow mid-flight prevents further activities and keeps CANCELLED."""
    executed: list[str] = []

    @activity(name="step5_cancel_step1")
    async def step5_cancel_step1(item: str) -> str:
        executed.append(f"step1:{item}")
        return "done1"

    @activity(name="step5_cancel_step2")
    async def step5_cancel_step2(item: str) -> str:
        executed.append(f"step2:{item}")
        return "done2"

    @workflow(name="step5_cancel_wf")
    async def step5_cancel_wf(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
        r1 = await ctx.execute_activity(step5_cancel_step1, payload["item"])
        r2 = await ctx.execute_activity(step5_cancel_step2, payload["item"])
        return {"r1": r1, "r2": r2}

    resp = await api_client.post(
        "/workflows",
        json={"type": "step5_cancel_wf", "input": {"item": "pkg-9"}},
    )
    assert resp.status_code == 201
    wf_id = uuid.UUID(resp.json()["id"])

    dispatcher = TaskDispatcher(clean_db)
    worker = Worker(clean_db, "worker-cancel", dispatcher.handle_task, poll_interval=0.02)

    # 1) Initial workflow task schedules step1.
    assert await worker.run_once() is True
    # 2) Activity task executes step1 and enqueues next WORKFLOW task.
    assert await worker.run_once() is True
    assert executed == ["step1:pkg-9"]

    # Cancel before the next workflow task runs.
    cancel_resp = await api_client.post(f"/workflows/{wf_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    # Run worker to drain any remaining workflow tasks.
    while await worker.run_once():
        pass

    assert executed == ["step1:pkg-9"]
    wf_final = (await api_client.get(f"/workflows/{wf_id}")).json()
    assert wf_final["status"] == "CANCELLED"

    async with clean_db.acquire() as conn:
        step2_count = await conn.fetchval(
            """
            SELECT COUNT(*) FROM tasks
            WHERE workflow_id = $1 AND activity_name = 'step5_cancel_step2'
            """,
            wf_id,
        )
    assert step2_count == 0
