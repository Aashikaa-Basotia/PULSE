from __future__ import annotations

import uuid
from typing import Any

import asyncpg

from engine.store.workflows import append_event


def _parse_updated_count(command_tag: str) -> int:
    # asyncpg returns e.g. "UPDATE 1" or "UPDATE 0".
    return int(command_tag.split()[-1])


async def claim_task(
    pool: asyncpg.Pool,
    worker_id: str,
    lease_seconds: float = 30.0,
) -> dict[str, Any] | None:
    """Atomically claim one PENDING task using FOR UPDATE SKIP LOCKED."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE tasks SET
              status = 'LEASED',
              lease_owner = $1,
              lease_expires_at = now() + make_interval(secs => $2),
              fencing_token = nextval('fencing_seq'),
              attempt = attempt + 1
            WHERE id = (
              SELECT id FROM tasks
              WHERE status = 'PENDING' AND run_at <= now()
              ORDER BY run_at
              FOR UPDATE SKIP LOCKED
              LIMIT 1
            )
            RETURNING *
            """,
            worker_id,
            float(lease_seconds),
        )
        return dict(row) if row is not None else None


async def extend_lease(
    pool: asyncpg.Pool,
    task_id: uuid.UUID,
    fencing_token: int,
    lease_seconds: float = 30.0,
) -> bool:
    """Extend a task lease only if the caller still holds the current fencing token."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE tasks
            SET lease_expires_at = now() + make_interval(secs => $3)
            WHERE id = $1 AND fencing_token = $2 AND status = 'LEASED'
            """,
            task_id,
            fencing_token,
            float(lease_seconds),
        )
        return _parse_updated_count(result) == 1


async def complete_task_atomic(
    pool: asyncpg.Pool,
    task_id: uuid.UUID,
    fencing_token: int,
    event_type: str | None = None,
    event_payload: dict[str, Any] | None = None,
    next_task: dict[str, Any] | None = None,
) -> bool:
    """Complete a task atomically inside one Postgres transaction with fencing verification.

    Returns True if this worker won the completion, False if its fencing token was stale.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE tasks
                SET status = 'DONE'
                WHERE id = $1 AND fencing_token = $2 AND status = 'LEASED'
                RETURNING workflow_id
                """,
                task_id,
                fencing_token,
            )
            if row is None:
                return False

            workflow_id = row["workflow_id"]

            if event_type is not None:
                await append_event(
                    conn,
                    workflow_id,
                    event_type,
                    event_payload if event_payload is not None else {},
                )

            if next_task is not None:
                next_id = next_task.get("id") or uuid.uuid4()
                next_wf_id = next_task.get("workflow_id") or workflow_id
                await conn.execute(
                    """
                    INSERT INTO tasks (
                      id,
                      workflow_id,
                      kind,
                      command_id,
                      activity_name,
                      args,
                      idempotency_key,
                      status,
                      max_attempts
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7, 'PENDING', $8)
                    """,
                    next_id,
                    next_wf_id,
                    next_task["kind"],
                    next_task.get("command_id"),
                    next_task.get("activity_name"),
                    next_task.get("args"),
                    next_task.get("idempotency_key"),
                    int(next_task.get("max_attempts", 5)),
                )

            return True


async def reap_expired_leases(pool: asyncpg.Pool) -> int:
    """Re-queue LEASED tasks whose lease_expires_at has passed."""
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE tasks
            SET status = 'PENDING',
                lease_owner = NULL,
                lease_expires_at = NULL
            WHERE status = 'LEASED' AND lease_expires_at <= now()
            """
        )
        return _parse_updated_count(result)
