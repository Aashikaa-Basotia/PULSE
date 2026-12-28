from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import asyncpg
from croniter import croniter

from engine.store.db import ensure_json_value
from engine.store.workflows import create_workflow_tx


class InvalidCronError(ValueError):
    """Raised when a cron expression is invalid."""


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def next_cron_run(
    cron_expr: str,
    after: datetime | None = None,
) -> datetime:
    """Compute the next UTC run time for a cron expression."""
    if not croniter.is_valid(cron_expr):
        raise InvalidCronError(f"Invalid cron expression: {cron_expr!r}")
    base = _to_utc(after) if after is not None else datetime.now(timezone.utc)
    next_dt = croniter(cron_expr, base).get_next(datetime)
    return _to_utc(next_dt)


async def create_schedule(
    pool: asyncpg.Pool,
    workflow_type: str,
    input: dict[str, Any],
    cron: str,
    next_run_at: datetime | None = None,
    *,
    enabled: bool = True,
) -> dict[str, Any]:
    """Create a recurring cron schedule in Postgres."""
    if not croniter.is_valid(cron):
        raise InvalidCronError(f"Invalid cron expression: {cron!r}")

    resolved_next = _to_utc(next_run_at) if next_run_at is not None else next_cron_run(cron)
    schedule_id = uuid.uuid4()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO schedules (id, workflow_type, input, cron, next_run_at, enabled)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING id, workflow_type, input, cron, next_run_at, enabled
            """,
            schedule_id,
            workflow_type,
            input,
            cron,
            resolved_next,
            enabled,
        )
        return dict(row)


async def list_schedules(
    pool: asyncpg.Pool,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List cron schedules ordered by next_run_at."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, workflow_type, input, cron, next_run_at, enabled
            FROM schedules
            ORDER BY next_run_at ASC
            LIMIT $1
            """,
            int(limit),
        )
        return [dict(row) for row in rows]


async def fire_due_schedules(
    pool: asyncpg.Pool,
    batch_size: int = 20,
) -> int:
    """Start workflows for due cron schedules using deterministic client_key idempotency.

    Uses FOR UPDATE SKIP LOCKED inside a transaction and client_key =
    '{schedule_id}:{next_run_at.isoformat()}' so two concurrent schedulers can never
    start duplicate workflows for the same cron tick.
    """
    fired_count = 0
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """
                SELECT id, workflow_type, input, cron, next_run_at, enabled
                FROM schedules
                WHERE enabled = true AND next_run_at <= now()
                ORDER BY next_run_at
                FOR UPDATE SKIP LOCKED
                LIMIT $1
                """,
                int(batch_size),
            )
            now_utc = datetime.now(timezone.utc)
            for row in rows:
                schedule_id = row["id"]
                current_run = _to_utc(row["next_run_at"])
                client_key = f"{schedule_id}:{current_run.isoformat()}"
                wf_input = ensure_json_value(row["input"]) if row["input"] is not None else {}

                await create_workflow_tx(
                    conn,
                    workflow_type=row["workflow_type"],
                    workflow_input=wf_input,
                    client_key=client_key,
                )

                # Advance past both current_run and now so a stale schedule won't immediately re-fire.
                anchor = current_run if current_run > now_utc else now_utc
                new_next_run = next_cron_run(row["cron"], after=anchor)
                await conn.execute(
                    "UPDATE schedules SET next_run_at = $2 WHERE id = $1",
                    schedule_id,
                    new_next_run,
                )
                fired_count += 1

    return fired_count
