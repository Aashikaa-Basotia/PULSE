from __future__ import annotations

import asyncpg
from prometheus_client import Counter, Gauge, Histogram

QUEUE_DEPTH = Gauge(
    "pulse_queue_depth",
    "Number of tasks in Postgres grouped by kind and status",
    ["kind", "status"],
)

TASK_CLAIMS_TOTAL = Counter(
    "pulse_task_claims_total",
    "Total number of tasks claimed by workers",
    ["kind"],
)

LEASE_EXPIRATIONS_TOTAL = Counter(
    "pulse_lease_expirations_total",
    "Total number of expired task leases re-queued by the reaper",
)

TASK_RETRIES_TOTAL = Counter(
    "pulse_task_retries_total",
    "Total number of task retries scheduled after transient failure",
    ["kind"],
)

DLQ_SIZE = Gauge(
    "pulse_dlq_size",
    "Current number of rows in the dead_letters table",
)

REPLAY_DURATION_SECONDS = Histogram(
    "pulse_replay_duration_seconds",
    "Duration of workflow replay executions in seconds",
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

_KNOWN_KINDS = ("WORKFLOW", "ACTIVITY")
_KNOWN_STATUSES = ("PENDING", "LEASED", "DONE", "DEAD")


async def refresh_db_metrics(pool: asyncpg.Pool) -> None:
    """Refresh DB-backed Prometheus gauges directly from Postgres."""
    counts: dict[tuple[str, str], int] = {
        (kind, st): 0 for kind in _KNOWN_KINDS for st in _KNOWN_STATUSES
    }
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT kind, status, COUNT(*) AS cnt
            FROM tasks
            GROUP BY kind, status
            """
        )
        for row in rows:
            counts[(str(row["kind"]), str(row["status"]))] = int(row["cnt"])

        dlq_count = await conn.fetchval("SELECT COUNT(*) FROM dead_letters")

    for (kind, st), cnt in counts.items():
        QUEUE_DEPTH.labels(kind=kind, status=st).set(cnt)

    DLQ_SIZE.set(int(dlq_count or 0))
