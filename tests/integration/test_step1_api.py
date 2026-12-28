from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest
from httpx import AsyncClient

from engine.store.migrate import run_migrations


async def test_health_endpoint(api_client: AsyncClient) -> None:
    response = await api_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["postgres"] == "ok"


async def test_migrations_are_idempotent(clean_db: asyncpg.Pool) -> None:
    applied_again = await run_migrations(clean_db)
    assert applied_again == []

    async with clean_db.acquire() as conn:
        tables = await conn.fetch(
            """
            SELECT tablename FROM pg_tables
            WHERE schemaname = 'public'
            """
        )
        names = {r["tablename"] for r in tables}
        assert {
            "schema_migrations",
            "workflows",
            "workflow_events",
            "tasks",
            "activity_results",
            "timers",
            "dead_letters",
            "schedules",
        }.issubset(names)

        seq = await conn.fetchval(
            "SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' AND sequencename = 'fencing_seq'"
        )
        assert seq == "fencing_seq"


@pytest.mark.parametrize("concurrency", [2, 10])
async def test_g7_concurrent_start_with_same_client_key(
    api_client: AsyncClient,
    clean_db: asyncpg.Pool,
    concurrency: int,
) -> None:
    client_key = f"order-key-{concurrency}-{uuid.uuid4()}"
    payload = {
        "type": "order_workflow",
        "input": {"order_id": "ord-123", "amount": 4999},
        "client_key": client_key,
    }

    responses = await asyncio.gather(
        *[api_client.post("/workflows", json=payload) for _ in range(concurrency)]
    )

    status_codes = [r.status_code for r in responses]
    assert status_codes.count(201) == 1
    assert status_codes.count(200) == concurrency - 1

    bodies = [r.json() for r in responses]
    workflow_ids = {b["id"] for b in bodies}
    assert len(workflow_ids) == 1
    wf_id = uuid.UUID(next(iter(workflow_ids)))

    created_flags = [b["created"] for b in bodies]
    assert created_flags.count(True) == 1
    assert created_flags.count(False) == concurrency - 1

    async with clean_db.acquire() as conn:
        wf_count = await conn.fetchval(
            "SELECT count(*) FROM workflows WHERE client_key = $1",
            client_key,
        )
        assert wf_count == 1

        events = await conn.fetch(
            "SELECT seq, type FROM workflow_events WHERE workflow_id = $1 ORDER BY seq ASC",
            wf_id,
        )
        assert len(events) == 1
        assert events[0]["seq"] == 1
        assert events[0]["type"] == "WorkflowStarted"

        tasks = await conn.fetch(
            "SELECT kind, status FROM tasks WHERE workflow_id = $1",
            wf_id,
        )
        assert len(tasks) == 1
        assert tasks[0]["kind"] == "WORKFLOW"
        assert tasks[0]["status"] == "PENDING"


async def test_start_workflow_without_client_key_allows_multiple(
    api_client: AsyncClient,
    clean_db: asyncpg.Pool,
) -> None:
    payload = {"type": "order_workflow", "input": {"order_id": "ord-multi"}}
    r1 = await api_client.post("/workflows", json=payload)
    r2 = await api_client.post("/workflows", json=payload)

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["id"] != r2.json()["id"]
    assert r1.json()["created"] is True
    assert r2.json()["created"] is True

    async with clean_db.acquire() as conn:
        count = await conn.fetchval("SELECT count(*) FROM workflows")
        assert count == 2


async def test_concurrent_signals_and_cancel_have_gapless_seq(
    api_client: AsyncClient,
    clean_db: asyncpg.Pool,
) -> None:
    start_resp = await api_client.post(
        "/workflows",
        json={"type": "order_workflow", "input": {"order_id": "ord-sig"}},
    )
    assert start_resp.status_code == 201
    wf_id = start_resp.json()["id"]

    signal_count = 8
    signal_responses = await asyncio.gather(
        *[
            api_client.post(
                f"/workflows/{wf_id}/signal",
                json={"name": "item_added", "payload": {"idx": i}},
            )
            for i in range(signal_count)
        ]
    )
    assert all(r.status_code == 200 for r in signal_responses)

    cancel_resp = await api_client.post(f"/workflows/{wf_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    # Signal on a terminal workflow returns 409 Conflict.
    after_cancel_sig = await api_client.post(
        f"/workflows/{wf_id}/signal",
        json={"name": "late_signal", "payload": {}},
    )
    assert after_cancel_sig.status_code == 409

    wf_resp = await api_client.get(f"/workflows/{wf_id}")
    assert wf_resp.status_code == 200
    assert wf_resp.json()["status"] == "CANCELLED"

    events_resp = await api_client.get(f"/workflows/{wf_id}/events")
    assert events_resp.status_code == 200
    events = events_resp.json()

    expected_total = 1 + signal_count + 1  # Started + signals + Cancelled
    assert len(events) == expected_total
    assert [e["seq"] for e in events] == list(range(1, expected_total + 1))
    assert events[0]["type"] == "WorkflowStarted"
    assert all(e["type"] == "SignalReceived" for e in events[1:-1])
    assert events[-1]["type"] == "WorkflowCancelled"

    async with clean_db.acquire() as conn:
        wf_task_count = await conn.fetchval(
            "SELECT count(*) FROM tasks WHERE workflow_id = $1 AND kind = 'WORKFLOW'",
            uuid.UUID(wf_id),
        )
        assert wf_task_count == 1 + signal_count


async def test_unknown_workflow_returns_404(api_client: AsyncClient) -> None:
    missing_id = str(uuid.uuid4())
    assert (await api_client.get(f"/workflows/{missing_id}")).status_code == 404
    assert (await api_client.get(f"/workflows/{missing_id}/events")).status_code == 404
    assert (
        await api_client.post(
            f"/workflows/{missing_id}/signal",
            json={"name": "ping", "payload": {}},
        )
    ).status_code == 404
    assert (await api_client.post(f"/workflows/{missing_id}/cancel")).status_code == 404
