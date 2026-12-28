from __future__ import annotations

import asyncio
import math
import os
import platform
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

from engine.store.db import create_db_pool, get_database_url
from engine.store.migrate import run_migrations
from engine.store.tasks import claim_task, complete_task_atomic, reap_expired_leases
from engine.store.workflows import append_event, create_workflow


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


async def _truncate_all(pool: asyncpg.Pool) -> None:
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


async def _seed_pending_tasks(pool: asyncpg.Pool, count: int) -> uuid.UUID:
    wf_id = uuid.uuid4()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO workflows (id, type, input, status)
                VALUES ($1, 'bench_wf', '{}', 'RUNNING')
                """,
                wf_id,
            )
            await conn.executemany(
                """
                INSERT INTO tasks (id, workflow_id, kind, command_id, activity_name, args, status)
                VALUES ($1, $2, 'ACTIVITY', $3, 'noop', '[]', 'PENDING')
                """,
                [(uuid.uuid4(), wf_id, i + 1) for i in range(count)],
            )
    return wf_id


async def bench_claim_throughput(
    pool: asyncpg.Pool,
    *,
    worker_counts: tuple[int, ...] = (1, 4, 8),
    num_tasks: int = 400,
) -> list[dict[str, float]]:
    """Measure task claim throughput (tasks/sec) across 1, 4, and 8 concurrent workers."""
    results: list[dict[str, float]] = []
    for n_workers in worker_counts:
        await _truncate_all(pool)
        await _seed_pending_tasks(pool, num_tasks)
        claimed_total = 0
        lock = asyncio.Lock()

        async def worker_loop(idx: int) -> None:
            nonlocal claimed_total
            wid = f"bench-worker-{idx}"
            while True:
                task = await claim_task(pool, worker_id=wid, lease_seconds=30.0)
                if task is None:
                    return
                async with lock:
                    claimed_total += 1

        t0 = time.perf_counter()
        await asyncio.gather(*(worker_loop(i) for i in range(n_workers)))
        elapsed = time.perf_counter() - t0
        tps = claimed_total / elapsed if elapsed > 0 else 0.0
        results.append(
            {
                "workers": n_workers,
                "tasks": claimed_total,
                "elapsed_s": elapsed,
                "tasks_per_sec": tps,
            }
        )
    return results


async def bench_activity_to_workflow_latency(
    pool: asyncpg.Pool,
    *,
    iterations: int = 100,
) -> dict[str, float]:
    """Measure p50/p99 latency (ms) from activity completion to WORKFLOW task claim."""
    await _truncate_all(pool)
    wf, _ = await create_workflow(pool, "bench_latency_wf", {})
    wf_id = wf["id"]

    latencies_ms: list[float] = []
    # Drain initial WORKFLOW task created by create_workflow.
    initial = await claim_task(pool, worker_id="bench-init", lease_seconds=30.0)
    assert initial is not None
    await complete_task_atomic(pool, initial["id"], initial["fencing_token"])

    for i in range(1, iterations + 1):
        act_id = uuid.uuid4()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO tasks (id, workflow_id, kind, command_id, activity_name, args, status)
                VALUES ($1, $2, 'ACTIVITY', $3, 'noop', '[]', 'PENDING')
                """,
                act_id,
                wf_id,
                i,
            )
        act_task = await claim_task(pool, worker_id="bench-act", lease_seconds=30.0)
        assert act_task is not None

        t0 = time.perf_counter()
        won = await complete_task_atomic(
            pool,
            act_task["id"],
            act_task["fencing_token"],
            event_type="ActivityCompleted",
            event_payload={"command_id": i, "result": {"ok": True}},
            next_task={"workflow_id": wf_id, "kind": "WORKFLOW"},
        )
        assert won is True

        wf_task = await claim_task(pool, worker_id="bench-wf", lease_seconds=30.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert wf_task is not None
        latencies_ms.append(elapsed_ms)
        await complete_task_atomic(pool, wf_task["id"], wf_task["fencing_token"])

    return {
        "iterations": iterations,
        "p50_ms": _percentile(latencies_ms, 50),
        "p99_ms": _percentile(latencies_ms, 99),
        "mean_ms": sum(latencies_ms) / len(latencies_ms),
    }


async def bench_event_append_latency(
    pool: asyncpg.Pool,
    *,
    single_count: int = 200,
    concurrent_workflows: int = 8,
    per_workflow: int = 25,
) -> dict[str, dict[str, float]]:
    """Measure append_event p50/p99 latency for a single workflow vs concurrent workflows."""
    await _truncate_all(pool)
    wf, _ = await create_workflow(pool, "bench_append_single", {})
    single_wf_id = wf["id"]

    single_ms: list[float] = []
    for i in range(single_count):
        t0 = time.perf_counter()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await append_event(conn, single_wf_id, "BenchEvent", {"i": i})
        single_ms.append((time.perf_counter() - t0) * 1000.0)

    wf_ids: list[uuid.UUID] = []
    for _ in range(concurrent_workflows):
        w, _ = await create_workflow(pool, "bench_append_conc", {})
        wf_ids.append(w["id"])

    conc_ms: list[float] = []
    lock = asyncio.Lock()

    async def append_loop(wid: uuid.UUID) -> None:
        local_samples: list[float] = []
        for i in range(per_workflow):
            t0 = time.perf_counter()
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await append_event(conn, wid, "BenchEvent", {"i": i})
            local_samples.append((time.perf_counter() - t0) * 1000.0)
        async with lock:
            conc_ms.extend(local_samples)

    await asyncio.gather(*(append_loop(wid) for wid in wf_ids))

    return {
        "single_workflow": {
            "count": single_count,
            "p50_ms": _percentile(single_ms, 50),
            "p99_ms": _percentile(single_ms, 99),
            "mean_ms": sum(single_ms) / len(single_ms),
        },
        "concurrent_workflows": {
            "workflows": concurrent_workflows,
            "count": len(conc_ms),
            "p50_ms": _percentile(conc_ms, 50),
            "p99_ms": _percentile(conc_ms, 99),
            "mean_ms": sum(conc_ms) / len(conc_ms),
        },
    }


async def bench_crash_recovery(
    pool: asyncpg.Pool,
    *,
    lease_lengths: tuple[float, ...] = (1.0, 3.0, 5.0),
    reaper_interval: float = 0.2,
) -> list[dict[str, float]]:
    """Measure time from simulated worker crash/abandonment to task reclaim by lease length."""
    results: list[dict[str, float]] = []
    for lease_s in lease_lengths:
        await _truncate_all(pool)
        await _seed_pending_tasks(pool, 1)

        # Dead worker claims the task and stops heartbeating.
        claimed = await claim_task(pool, worker_id="dead-worker", lease_seconds=lease_s)
        assert claimed is not None
        crash_at = time.perf_counter()

        reclaimed = None
        while reclaimed is None:
            await reap_expired_leases(pool)
            reclaimed = await claim_task(pool, worker_id="healthy-worker", lease_seconds=30.0)
            if reclaimed is None:
                await asyncio.sleep(reaper_interval)

        recovery_s = time.perf_counter() - crash_at
        assert reclaimed["id"] == claimed["id"]
        results.append(
            {
                "lease_seconds": lease_s,
                "recovery_seconds": recovery_s,
            }
        )
    return results


async def _claim_naive_for_update(
    pool: asyncpg.Pool,
    worker_id: str,
) -> dict | None:
    """Naive FOR UPDATE (without SKIP LOCKED) used solely for before/after benchmarking."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE tasks SET
                  status = 'LEASED',
                  lease_owner = $1,
                  lease_expires_at = now() + interval '30 seconds',
                  fencing_token = nextval('fencing_seq'),
                  attempt = attempt + 1
                WHERE id = (
                  SELECT id FROM tasks
                  WHERE status = 'PENDING' AND run_at <= now()
                  ORDER BY run_at
                  FOR UPDATE
                  LIMIT 1
                )
                RETURNING *
                """,
                worker_id,
            )
            return dict(row) if row is not None else None


async def bench_skip_locked_vs_naive(
    pool: asyncpg.Pool,
    *,
    n_workers: int = 8,
    num_tasks: int = 300,
) -> dict[str, dict[str, float]]:
    """Compare FOR UPDATE SKIP LOCKED vs naive FOR UPDATE with 8 concurrent claimers."""
    # SKIP LOCKED
    await _truncate_all(pool)
    await _seed_pending_tasks(pool, num_tasks)
    skip_claimed = 0
    lock = asyncio.Lock()

    async def skip_worker(idx: int) -> None:
        nonlocal skip_claimed
        while True:
            t = await claim_task(pool, worker_id=f"skip-{idx}", lease_seconds=30.0)
            if t is None:
                return
            async with lock:
                skip_claimed += 1

    t0 = time.perf_counter()
    await asyncio.gather(*(skip_worker(i) for i in range(n_workers)))
    skip_elapsed = time.perf_counter() - t0

    # Naive FOR UPDATE (holds row lock while claiming; contenders serialize/re-check).
    await _truncate_all(pool)
    await _seed_pending_tasks(pool, num_tasks)
    naive_claimed = 0

    async def naive_worker(idx: int) -> None:
        nonlocal naive_claimed
        while True:
            t = await _claim_naive_for_update(pool, worker_id=f"naive-{idx}")
            if t is None:
                return
            async with lock:
                naive_claimed += 1

    t0 = time.perf_counter()
    await asyncio.gather(*(naive_worker(i) for i in range(n_workers)))
    naive_elapsed = time.perf_counter() - t0

    return {
        "skip_locked": {
            "tasks": skip_claimed,
            "elapsed_s": skip_elapsed,
            "tasks_per_sec": skip_claimed / skip_elapsed if skip_elapsed > 0 else 0.0,
        },
        "naive_for_update": {
            "tasks": naive_claimed,
            "elapsed_s": naive_elapsed,
            "tasks_per_sec": naive_claimed / naive_elapsed if naive_elapsed > 0 else 0.0,
        },
    }


def _render_markdown(
    *,
    pg_version: str,
    claim_results: list[dict[str, float]],
    latency_result: dict[str, float],
    append_results: dict[str, dict[str, float]],
    recovery_results: list[dict[str, float]],
    lock_results: dict[str, dict[str, float]],
) -> str:
    now_iso = datetime.now(timezone.utc).isoformat()
    claim_rows = "\n".join(
        f"| {r['workers']} | {r['tasks']} | {r['elapsed_s']:.3f}s | {r['tasks_per_sec']:.1f} |"
        for r in claim_results
    )
    recovery_rows = "\n".join(
        f"| {r['lease_seconds']:.1f}s | {r['recovery_seconds']:.2f}s |"
        for r in recovery_results
    )
    sk = lock_results["skip_locked"]
    nv = lock_results["naive_for_update"]
    speedup = sk["tasks_per_sec"] / nv["tasks_per_sec"] if nv["tasks_per_sec"] > 0 else 0.0

    return f"""# PULSE Benchmark Report

Generated: `{now_iso}`

## Environment

- **OS:** `{platform.platform()}`
- **CPU:** `{platform.processor() or 'unknown'}` ({os.cpu_count()} logical cores)
- **Python:** `{sys.version.split()[0]}`
- **PostgreSQL:** `{pg_version}`

## Reproducing

```powershell
$env:DATABASE_URL="postgresql://pulse:pulse@localhost:5433/pulse"
.venv\\Scripts\\python.exe -m tests.load.benchmarks
```

*(Ensure live `worker`/`scheduler` containers are stopped so they do not compete with the benchmark tables.)*

## 1. Task Claim Throughput (`FOR UPDATE SKIP LOCKED`)

| Workers | Tasks Claimed | Elapsed | Throughput (tasks/sec) |
| ---: | ---: | ---: | ---: |
{claim_rows}

## 2. Activity-to-Workflow Latency

Measured from `complete_task_atomic` (marking activity `DONE` and enqueuing next `WORKFLOW` task) to `claim_task` acquiring that `WORKFLOW` task (`n={latency_result['iterations']}`).

| Metric | Latency (ms) |
| --- | ---: |
| p50 | {latency_result['p50_ms']:.2f} |
| p99 | {latency_result['p99_ms']:.2f} |
| mean | {latency_result['mean_ms']:.2f} |

## 3. Event Append Latency (`append_event` with `FOR UPDATE` parent lock)

| Scenario | Appends | p50 (ms) | p99 (ms) | mean (ms) |
| --- | ---: | ---: | ---: | ---: |
| Single workflow (sequential) | {append_results['single_workflow']['count']} | {append_results['single_workflow']['p50_ms']:.2f} | {append_results['single_workflow']['p99_ms']:.2f} | {append_results['single_workflow']['mean_ms']:.2f} |
| {append_results['concurrent_workflows']['workflows']} concurrent workflows | {append_results['concurrent_workflows']['count']} | {append_results['concurrent_workflows']['p50_ms']:.2f} | {append_results['concurrent_workflows']['p99_ms']:.2f} | {append_results['concurrent_workflows']['mean_ms']:.2f} |

## 4. Crash Recovery Time vs. Lease Length

Simulated worker crash (stops heartbeating immediately after claim) with reaper polling every `0.2s`.

| Lease Length | Recovery Time |
| ---: | ---: |
{recovery_rows}

## 5. `FOR UPDATE SKIP LOCKED` vs. Naive `FOR UPDATE` (8 Concurrent Claimers)

| Strategy | Tasks Claimed | Elapsed | Throughput (tasks/sec) |
| --- | ---: | ---: | ---: |
| `FOR UPDATE SKIP LOCKED` | {sk['tasks']} | {sk['elapsed_s']:.3f}s | {sk['tasks_per_sec']:.1f} |
| Naive `FOR UPDATE` | {nv['tasks']} | {nv['elapsed_s']:.3f}s | {nv['tasks_per_sec']:.1f} |

`SKIP LOCKED` vs naive speedup: **{speedup:.2f}x**
"""


async def main() -> None:
    dsn = get_database_url()
    pool = await create_db_pool(dsn, min_size=1, max_size=20)
    try:
        await run_migrations(pool)
        async with pool.acquire() as conn:
            pg_version = await conn.fetchval("SHOW server_version")

        print("Running benchmark 1/5: task claim throughput...")
        claim_results = await bench_claim_throughput(pool)

        print("Running benchmark 2/5: activity-to-workflow latency...")
        latency_result = await bench_activity_to_workflow_latency(pool)

        print("Running benchmark 3/5: event append latency...")
        append_results = await bench_event_append_latency(pool)

        print("Running benchmark 4/5: crash recovery time...")
        recovery_results = await bench_crash_recovery(pool)

        print("Running benchmark 5/5: SKIP LOCKED vs naive FOR UPDATE...")
        lock_results = await bench_skip_locked_vs_naive(pool)

        markdown = _render_markdown(
            pg_version=str(pg_version),
            claim_results=claim_results,
            latency_result=latency_result,
            append_results=append_results,
            recovery_results=recovery_results,
            lock_results=lock_results,
        )

        out_path = Path("docs/benchmarks.md")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markdown, encoding="utf-8")
        print(f"\nSaved benchmark report to {out_path}\n")
        print(markdown)
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
