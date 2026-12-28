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


async def get_activity_result(
    pool: asyncpg.Pool,
    idempotency_key: str,
) -> Any | None:
    """Look up a cached activity result by idempotency_key (workflow_id:command_id)."""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT result FROM activity_results WHERE idempotency_key = $1",
            idempotency_key,
        )
        return row["result"] if row is not None else None


async def complete_task_atomic(
    pool: asyncpg.Pool,
    task_id: uuid.UUID,
    fencing_token: int,
    event_type: str | None = None,
    event_payload: dict[str, Any] | None = None,
    next_task: dict[str, Any] | None = None,
    *,
    idempotency_key: str | None = None,
    activity_result: Any | None = None,
) -> bool:
    """Complete a task atomically inside one Postgres transaction with fencing verification.

    Optionally writes activity_results (ON CONFLICT DO NOTHING), appends an event,
    and enqueues a follow-up task in the same transaction.
    Returns True if this worker won the completion, False if its fencing token was stale.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE tasks
                SET status = 'DONE'
                WHERE id = $1 AND fencing_token = $2 AND status = 'LEASED'
                RETURNING workflow_id, idempotency_key
                """,
                task_id,
                fencing_token,
            )
            if row is None:
                return False

            workflow_id = row["workflow_id"]
            resolved_key = idempotency_key or row["idempotency_key"]

            if resolved_key is not None and activity_result is not None:
                await conn.execute(
                    """
                    INSERT INTO activity_results (idempotency_key, result)
                    VALUES ($1, $2)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    """,
                    resolved_key,
                    activity_result,
                )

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


async def fail_task_atomic(
    pool: asyncpg.Pool,
    task_id: uuid.UUID,
    fencing_token: int,
    error_msg: str,
    *,
    retry_delay_seconds: float | None = None,
    dead_letter: bool = False,
    command_id: int | None = None,
    next_task: dict[str, Any] | None = None,
) -> bool:
    """Record a task failure atomically with fencing verification.

    If dead_letter=False: re-queues task as PENDING with run_at = now() + retry_delay_seconds.
    If dead_letter=True: marks task DEAD, inserts into dead_letters, appends ActivityFailed,
    and optionally enqueues next_task — all in one transaction.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            if not dead_letter:
                delay = float(retry_delay_seconds or 0.0)
                result = await conn.execute(
                    """
                    UPDATE tasks
                    SET status = 'PENDING',
                        run_at = now() + make_interval(secs => $3),
                        last_error = $4,
                        lease_owner = NULL,
                        lease_expires_at = NULL
                    WHERE id = $1 AND fencing_token = $2 AND status = 'LEASED'
                    """,
                    task_id,
                    fencing_token,
                    delay,
                    error_msg,
                )
                return _parse_updated_count(result) == 1

            row = await conn.fetchrow(
                """
                UPDATE tasks
                SET status = 'DEAD',
                    last_error = $3,
                    lease_owner = NULL,
                    lease_expires_at = NULL
                WHERE id = $1 AND fencing_token = $2 AND status = 'LEASED'
                RETURNING workflow_id, command_id, activity_name, args, attempt
                """,
                task_id,
                fencing_token,
                error_msg,
            )
            if row is None:
                return False

            workflow_id = row["workflow_id"]
            resolved_command_id = command_id if command_id is not None else row["command_id"]

            await conn.execute(
                """
                INSERT INTO dead_letters (task_id, workflow_id, activity_name, args, attempts, last_error)
                VALUES ($1, $2, $3, $4, $5, $6)
                ON CONFLICT (task_id) DO UPDATE SET
                  attempts = EXCLUDED.attempts,
                  last_error = EXCLUDED.last_error,
                  died_at = now()
                """,
                task_id,
                workflow_id,
                row["activity_name"],
                row["args"],
                row["attempt"],
                error_msg,
            )

            await append_event(
                conn,
                workflow_id,
                "ActivityFailed",
                {
                    "command_id": resolved_command_id,
                    "activity_name": row["activity_name"],
                    "error": error_msg,
                    "attempts": row["attempt"],
                },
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


async def complete_workflow_task_atomic(
    pool: asyncpg.Pool,
    task_id: uuid.UUID,
    fencing_token: int,
    *,
    events: list[tuple[str, dict[str, Any]]] | None = None,
    next_tasks: list[dict[str, Any]] | None = None,
    timers: list[dict[str, Any]] | None = None,
    workflow_status: str | None = None,
    workflow_result: Any | None = None,
) -> bool:
    """Complete a WORKFLOW task atomically with fencing verification.

    In one transaction:
    - mark the WORKFLOW task DONE (checking fencing_token and status='LEASED')
    - append any new workflow_events (locking parent workflows row FOR UPDATE)
    - insert any scheduled activity/workflow tasks
    - insert any timers
    - optionally update workflows.status and workflows.result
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

            if events:
                for ev_type, ev_payload in events:
                    await append_event(conn, workflow_id, ev_type, ev_payload)

            if next_tasks:
                for next_task in next_tasks:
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

            if timers:
                for timer in timers:
                    await conn.execute(
                        """
                        INSERT INTO timers (id, workflow_id, command_id, fire_at, fired)
                        VALUES ($1, $2, $3, $4, false)
                        """,
                        timer.get("id") or uuid.uuid4(),
                        timer.get("workflow_id") or workflow_id,
                        int(timer["command_id"]),
                        timer["fire_at"],
                    )

            if workflow_status is not None:
                await conn.execute(
                    """
                    UPDATE workflows
                    SET status = $2,
                        result = $3,
                        updated_at = now()
                    WHERE id = $1
                    """,
                    workflow_id,
                    workflow_status,
                    workflow_result,
                )

            return True


async def list_active_workers(
    pool: asyncpg.Pool,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return distinct lease_owner workers with their most active/recent leased task."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT DISTINCT ON (lease_owner)
              lease_owner AS worker_id,
              id AS task_id,
              workflow_id,
              kind,
              activity_name,
              fencing_token,
              lease_expires_at,
              status
            FROM tasks
            WHERE lease_owner IS NOT NULL
            ORDER BY lease_owner,
                     CASE WHEN status = 'LEASED' THEN 0 ELSE 1 END,
                     lease_expires_at DESC NULLS LAST
            LIMIT $1
            """,
            int(limit),
        )
        return [dict(row) for row in rows]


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
