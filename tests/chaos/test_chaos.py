from __future__ import annotations

import asyncio
import os
import random
import subprocess
import time
import uuid
from typing import Any

import httpx
import pytest

from engine.store.db import create_db_pool, ensure_json_value

API_URL = os.environ.get("API_URL", "http://localhost:8001")
PAYMENT_URL = os.environ.get("PAYMENT_URL", "http://localhost:8002")
INVENTORY_URL = os.environ.get("INVENTORY_URL", "http://localhost:8003")
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://pulse:pulse@localhost:5433/pulse",
)

NUM_WORKFLOWS = int(os.environ.get("CHAOS_NUM_WORKFLOWS", "100"))
CHAOS_DURATION_SECONDS = float(os.environ.get("CHAOS_DURATION_SECONDS", "90"))
CHAOS_KILL_INTERVAL_SECONDS = float(os.environ.get("CHAOS_KILL_INTERVAL_SECONDS", "4"))
CHAOS_SETTLE_TIMEOUT_SECONDS = float(os.environ.get("CHAOS_SETTLE_TIMEOUT_SECONDS", "180"))
FAIL_RATE = float(os.environ.get("CHAOS_PAYMENT_FAIL_RATE", "0.25"))
LATENCY_MS = int(os.environ.get("CHAOS_PAYMENT_LATENCY_MS", "150"))

TERMINAL_STATUSES = frozenset({"COMPLETED", "FAILED", "CANCELLED"})


def _list_worker_containers(*, running_only: bool = True) -> list[str]:
    cmd = ["docker", "compose", "ps", "-q"]
    if running_only:
        cmd.append("--status=running")
    cmd.append("worker")
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _ensure_all_workers_started(container_ids: list[str]) -> None:
    for cid in container_ids:
        subprocess.run(
            ["docker", "start", cid],
            capture_output=True,
            text=True,
            check=False,
        )


def _kill_and_restart_worker(container_id: str, downtime_seconds: float = 2.0) -> bool:
    kill_proc = subprocess.run(
        ["docker", "kill", "-s", "SIGKILL", container_id],
        capture_output=True,
        text=True,
        check=False,
    )
    if kill_proc.returncode != 0:
        return False
    time.sleep(downtime_seconds)
    subprocess.run(
        ["docker", "start", container_id],
        capture_output=True,
        text=True,
        check=False,
    )
    return True


async def _fetch_statuses(
    pool,
    workflow_ids: list[uuid.UUID],
) -> dict[uuid.UUID, str]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, status FROM workflows WHERE id = ANY($1::uuid[])",
            workflow_ids,
        )
    return {row["id"]: row["status"] for row in rows}


@pytest.mark.asyncio
async def test_chaos_100_orders_with_worker_sigkills() -> None:
    """G3 chaos test: 100 order sagas, 5 worker containers, random SIGKILLs + payment faults."""
    all_workers = _list_worker_containers(running_only=True)
    assert len(all_workers) >= 2, (
        f"Expected multiple running worker containers (scale=5), found {len(all_workers)}"
    )

    pool = await create_db_pool(DATABASE_URL, min_size=1, max_size=5)
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # 1) Reset fake services and inject payment faults.
            assert (await client.post(f"{PAYMENT_URL}/reset")).status_code == 200
            assert (await client.post(f"{INVENTORY_URL}/reset")).status_code == 200

            cfg_resp = await client.post(
                f"{PAYMENT_URL}/config",
                json={"fail_next_n": 0, "fail_rate": FAIL_RATE, "latency_ms": LATENCY_MS},
            )
            assert cfg_resp.status_code == 200

            # 2) Start 100 order_workflow runs.
            run_tag = uuid.uuid4().hex[:8]
            workflow_ids: list[uuid.UUID] = []
            for i in range(NUM_WORKFLOWS):
                resp = await client.post(
                    f"{API_URL}/workflows",
                    json={
                        "type": "order_workflow",
                        "client_key": f"chaos-{run_tag}-order-{i}",
                        "input": {
                            "order_id": f"chaos-{run_tag}-{i}",
                            "items": [{"sku": "widget", "qty": 1}],
                            "amount": 4999,
                            "delay_seconds": 0.5,
                        },
                    },
                )
                assert resp.status_code in (200, 201), resp.text
                workflow_ids.append(uuid.UUID(resp.json()["id"]))

            assert len(workflow_ids) == NUM_WORKFLOWS

            # 3) Chaos loop: randomly SIGKILL & restart worker containers.
            killed_count = 0
            chaos_start = time.monotonic()
            chaos_deadline = chaos_start + CHAOS_DURATION_SECONDS

            while time.monotonic() < chaos_deadline:
                statuses = await _fetch_statuses(pool, workflow_ids)
                if all(s in TERMINAL_STATUSES for s in statuses.values()):
                    break

                candidates = _list_worker_containers(running_only=True)
                if candidates:
                    victim = random.choice(candidates)
                    killed = await asyncio.to_thread(_kill_and_restart_worker, victim, 2.0)
                    if killed:
                        killed_count += 1

                remaining = chaos_deadline - time.monotonic()
                if remaining > 0:
                    await asyncio.sleep(min(CHAOS_KILL_INTERVAL_SECONDS, remaining))

            # 4) Recovery phase: restore payment service & ensure all workers are running.
            await client.post(
                f"{PAYMENT_URL}/config",
                json={"fail_next_n": 0, "fail_rate": 0.0, "latency_ms": 0},
            )
            _ensure_all_workers_started(all_workers)

            # 5) Wait until all 100 workflows reach a terminal state.
            settle_deadline = time.monotonic() + CHAOS_SETTLE_TIMEOUT_SECONDS
            statuses: dict[uuid.UUID, str] = {}
            while time.monotonic() < settle_deadline:
                statuses = await _fetch_statuses(pool, workflow_ids)
                if len(statuses) == NUM_WORKFLOWS and all(
                    s in TERMINAL_STATUSES for s in statuses.values()
                ):
                    break
                await asyncio.sleep(1.0)
            else:
                non_terminal = {
                    str(wid): st for wid, st in statuses.items() if st not in TERMINAL_STATUSES
                }
                pytest.fail(
                    f"{len(non_terminal)}/{NUM_WORKFLOWS} workflows did not reach terminal state "
                    f"within {CHAOS_SETTLE_TIMEOUT_SECONDS}s: {list(non_terminal.items())[:10]}"
                )

            # 6) Fetch fake service stats.
            payment_stats = (await client.get(f"{PAYMENT_URL}/stats")).json()
            inventory_stats = (await client.get(f"{INVENTORY_URL}/stats")).json()

        # 7) Assert payment idempotency: unique_applied <= 1 for EVERY key.
        payment_per_key: dict[str, dict[str, Any]] = payment_stats["per_key"]
        duplicate_charges = {
            k: v for k, v in payment_per_key.items() if v["unique_applied"] > 1
        }
        assert not duplicate_charges, f"Duplicate payment charges detected: {duplicate_charges}"

        # 8) Assert gapless & duplicate-free event history + zero leaked inventory reservations.
        inventory_per_key: dict[str, dict[str, Any]] = inventory_stats["per_key"]
        completed_count = sum(1 for s in statuses.values() if s == "COMPLETED")
        failed_count = sum(1 for s in statuses.values() if s == "FAILED")
        compensated_count = 0
        seq_violations: list[str] = []
        inventory_leaks: list[str] = []

        async with pool.acquire() as conn:
            for wf_id in workflow_ids:
                events = await conn.fetch(
                    """
                    SELECT seq, type, payload
                    FROM workflow_events
                    WHERE workflow_id = $1
                    ORDER BY seq ASC
                    """,
                    wf_id,
                )
                seqs = [int(ev["seq"]) for ev in events]
                expected_seqs = list(range(1, len(events) + 1))
                if seqs != expected_seqs:
                    seq_violations.append(f"{wf_id}: got {seqs}, expected {expected_seqs}")

                if statuses[wf_id] == "FAILED":
                    reserved = False
                    released_key: str | None = None
                    for ev in events:
                        if ev["type"] != "ActivityCompleted":
                            continue
                        payload = ensure_json_value(ev["payload"]) or {}
                        act_name = payload.get("activity_name")
                        cmd_id = payload.get("command_id")
                        if act_name == "reserve_inventory":
                            reserved = True
                        elif act_name == "release_inventory" and cmd_id is not None:
                            released_key = f"{wf_id}:{cmd_id}"

                    if reserved:
                        if released_key is None:
                            inventory_leaks.append(f"{wf_id}: missing release_inventory event")
                        else:
                            inv_entry = inventory_per_key.get(released_key)
                            if not inv_entry or inv_entry["unique_applied"] != 1:
                                inventory_leaks.append(
                                    f"{wf_id}: release key {released_key} entry={inv_entry}"
                                )
                            else:
                                compensated_count += 1

        assert not seq_violations, f"Event seq gaps/duplicates: {seq_violations[:5]}"
        assert not inventory_leaks, f"Inventory reservation leaks: {inventory_leaks[:5]}"

        print(
            "\n=== CHAOS TEST SUMMARY ===\n"
            f"  Workflows started:         {NUM_WORKFLOWS}\n"
            f"  Workers running:           {len(all_workers)}\n"
            f"  Worker SIGKILLs executed:  {killed_count}\n"
            f"  COMPLETED orders:          {completed_count}\n"
            f"  FAILED (compensated):      {failed_count} ({compensated_count} released)\n"
            f"  Payment total requests:    {payment_stats['total_requests']}\n"
            f"  Payment unique charges:    {payment_stats['unique_applied']}\n"
            f"  Inventory unique ops:      {inventory_stats['unique_applied']}\n"
            f"  Event seq violations:      0\n"
            f"  Inventory leaks:           0\n"
            "=========================="
        )
    finally:
        await pool.close()
