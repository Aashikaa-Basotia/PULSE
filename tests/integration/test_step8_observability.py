from __future__ import annotations

import uuid

import asyncpg
from httpx import AsyncClient

from engine.store.tasks import claim_task
from engine.store.workflows import create_workflow


async def test_metrics_endpoint_exposes_pulse_metrics(
    api_client: AsyncClient,
    clean_db: asyncpg.Pool,
) -> None:
    """GET /metrics refreshes DB-backed gauges and returns Prometheus exposition format."""
    await create_workflow(clean_db, "metrics_wf", {"a": 1})

    resp = await api_client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    for metric_name in (
        "pulse_queue_depth",
        "pulse_task_claims_total",
        "pulse_lease_expirations_total",
        "pulse_task_retries_total",
        "pulse_dlq_size",
        "pulse_replay_duration_seconds",
    ):
        assert metric_name in body, f"Missing metric {metric_name} in /metrics output"


async def test_list_workflows_filtering_and_ordering(
    api_client: AsyncClient,
    clean_db: asyncpg.Pool,
) -> None:
    """GET /workflows returns newest first and supports status filtering."""
    wf1, _ = await create_workflow(clean_db, "list_wf", {"n": 1})
    wf2, _ = await create_workflow(clean_db, "list_wf", {"n": 2})

    await api_client.post(f"/workflows/{wf1['id']}/cancel")

    all_resp = await api_client.get("/workflows?limit=10")
    assert all_resp.status_code == 200
    all_ids = [w["id"] for w in all_resp.json()]
    assert all_ids[:2] == [str(wf2["id"]), str(wf1["id"])]

    running_resp = await api_client.get("/workflows?status=RUNNING")
    assert running_resp.status_code == 200
    running_ids = [w["id"] for w in running_resp.json()]
    assert str(wf2["id"]) in running_ids
    assert str(wf1["id"]) not in running_ids

    cancelled_resp = await api_client.get("/workflows?status=CANCELLED")
    assert cancelled_resp.status_code == 200
    cancelled_ids = [w["id"] for w in cancelled_resp.json()]
    assert str(wf1["id"]) in cancelled_ids


async def test_list_workers_returns_live_leased_tasks(
    api_client: AsyncClient,
    clean_db: asyncpg.Pool,
) -> None:
    """GET /workers reads distinct lease_owner rows directly from Postgres tasks."""
    await create_workflow(clean_db, "worker_vis_wf", {})
    worker_name = f"worker-vis-{uuid.uuid4().hex[:6]}"
    claimed = await claim_task(clean_db, worker_id=worker_name, lease_seconds=30.0)
    assert claimed is not None

    resp = await api_client.get("/workers")
    assert resp.status_code == 200
    workers = resp.json()
    match = next((w for w in workers if w["worker_id"] == worker_name), None)
    assert match is not None
    assert match["task_id"] == str(claimed["id"])
    assert match["fencing_token"] == claimed["fencing_token"]
    assert match["status"] == "LEASED"
    assert match["lease_expires_at"] is not None
