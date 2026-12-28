from __future__ import annotations

import uuid
from typing import Any

import asyncpg

TERMINAL_STATUSES = frozenset({"COMPLETED", "FAILED", "CANCELLED"})


class WorkflowNotFoundError(LookupError):
    """Raised when a workflow ID does not exist."""


class WorkflowTerminalError(RuntimeError):
    """Raised when an operation is disallowed because a workflow already finished."""

    def __init__(self, workflow_id: uuid.UUID, status: str) -> None:
        super().__init__(f"Workflow {workflow_id} is in terminal status {status}")
        self.workflow_id = workflow_id
        self.status = status


async def _lock_workflow_row(
    conn: asyncpg.Connection,
    workflow_id: uuid.UUID,
) -> asyncpg.Record | None:
    """Lock the parent workflows row to serialize event appends and status transitions."""
    return await conn.fetchrow(
        """
        SELECT id, type, client_key, input, status, result, created_at, updated_at
        FROM workflows
        WHERE id = $1
        FOR UPDATE
        """,
        workflow_id,
    )


async def append_event(
    conn: asyncpg.Connection,
    workflow_id: uuid.UUID,
    event_type: str,
    payload: dict[str, Any],
) -> asyncpg.Record:
    """Append an event with a gapless seq while holding FOR UPDATE on the parent workflow row.

    Must be called inside an active transaction.
    """
    locked = await conn.fetchrow(
        "SELECT id FROM workflows WHERE id = $1 FOR UPDATE",
        workflow_id,
    )
    if locked is None:
        raise WorkflowNotFoundError(f"Workflow {workflow_id} not found")

    next_seq = await conn.fetchval(
        """
        SELECT COALESCE(MAX(seq), 0) + 1
        FROM workflow_events
        WHERE workflow_id = $1
        """,
        workflow_id,
    )

    return await conn.fetchrow(
        """
        INSERT INTO workflow_events (workflow_id, seq, type, payload)
        VALUES ($1, $2, $3, $4)
        RETURNING workflow_id, seq, type, payload, created_at
        """,
        workflow_id,
        next_seq,
        event_type,
        payload,
    )


async def _enqueue_workflow_task(
    conn: asyncpg.Connection,
    workflow_id: uuid.UUID,
) -> uuid.UUID:
    task_id = uuid.uuid4()
    await conn.execute(
        """
        INSERT INTO tasks (id, workflow_id, kind, status)
        VALUES ($1, $2, 'WORKFLOW', 'PENDING')
        """,
        task_id,
        workflow_id,
    )
    return task_id


async def create_workflow_tx(
    conn: asyncpg.Connection,
    workflow_type: str,
    workflow_input: dict[str, Any],
    client_key: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Create a workflow inside an existing transaction.

    Returns (workflow_dict, created).
    If client_key already exists, returns the existing workflow with created=False
    and does NOT append a duplicate WorkflowStarted event or enqueue a duplicate task.
    """
    new_id = uuid.uuid4()

    if client_key is not None:
        inserted_id = await conn.fetchval(
            """
            INSERT INTO workflows (id, type, client_key, input, status)
            VALUES ($1, $2, $3, $4, 'RUNNING')
            ON CONFLICT (client_key) DO NOTHING
            RETURNING id
            """,
            new_id,
            workflow_type,
            client_key,
            workflow_input,
        )
    else:
        inserted_id = await conn.fetchval(
            """
            INSERT INTO workflows (id, type, client_key, input, status)
            VALUES ($1, $2, NULL, $3, 'RUNNING')
            RETURNING id
            """,
            new_id,
            workflow_type,
            workflow_input,
        )

    if inserted_id is not None:
        await append_event(
            conn,
            inserted_id,
            "WorkflowStarted",
            {"type": workflow_type, "input": workflow_input},
        )
        await _enqueue_workflow_task(conn, inserted_id)
        row = await conn.fetchrow(
            """
            SELECT id, type, client_key, input, status, result, created_at, updated_at
            FROM workflows
            WHERE id = $1
            """,
            inserted_id,
        )
        return dict(row), True

    # ON CONFLICT triggered: fetch and return the existing workflow row.
    existing = await conn.fetchrow(
        """
        SELECT id, type, client_key, input, status, result, created_at, updated_at
        FROM workflows
        WHERE client_key = $1
        """,
        client_key,
    )
    return dict(existing), False


async def create_workflow(
    pool: asyncpg.Pool,
    workflow_type: str,
    workflow_input: dict[str, Any],
    client_key: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Create a workflow atomically in a single transaction.

    Returns (workflow_dict, created).
    If client_key already exists, returns the existing workflow with created=False
    and does NOT append a duplicate WorkflowStarted event or enqueue a duplicate task.
    """
    async with pool.acquire() as conn:
        async with conn.transaction():
            return await create_workflow_tx(
                conn,
                workflow_type=workflow_type,
                workflow_input=workflow_input,
                client_key=client_key,
            )


async def list_workflows(
    pool: asyncpg.Pool,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List workflows ordered newest first, optionally filtered by status."""
    async with pool.acquire() as conn:
        if status is not None:
            rows = await conn.fetch(
                """
                SELECT id, type, client_key, input, status, result, created_at, updated_at
                FROM workflows
                WHERE status = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                status.upper(),
                int(limit),
            )
        else:
            rows = await conn.fetch(
                """
                SELECT id, type, client_key, input, status, result, created_at, updated_at
                FROM workflows
                ORDER BY created_at DESC
                LIMIT $1
                """,
                int(limit),
            )
        return [dict(row) for row in rows]


async def get_workflow(
    pool: asyncpg.Pool,
    workflow_id: uuid.UUID,
) -> dict[str, Any] | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, type, client_key, input, status, result, created_at, updated_at
            FROM workflows
            WHERE id = $1
            """,
            workflow_id,
        )
        return dict(row) if row is not None else None


async def get_workflow_events(
    pool: asyncpg.Pool,
    workflow_id: uuid.UUID,
) -> list[dict[str, Any]]:
    async with pool.acquire() as conn:
        exists = await conn.fetchval(
            "SELECT 1 FROM workflows WHERE id = $1",
            workflow_id,
        )
        if exists is None:
            raise WorkflowNotFoundError(f"Workflow {workflow_id} not found")

        rows = await conn.fetch(
            """
            SELECT workflow_id, seq, type, payload, created_at
            FROM workflow_events
            WHERE workflow_id = $1
            ORDER BY seq ASC
            """,
            workflow_id,
        )
        return [dict(row) for row in rows]


async def signal_workflow(
    pool: asyncpg.Pool,
    workflow_id: uuid.UUID,
    name: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Lock workflow row, append SignalReceived, and enqueue a WORKFLOW task in one transaction."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await _lock_workflow_row(conn, workflow_id)
            if row is None:
                raise WorkflowNotFoundError(f"Workflow {workflow_id} not found")
            if row["status"] in TERMINAL_STATUSES:
                raise WorkflowTerminalError(workflow_id, row["status"])

            event = await append_event(
                conn,
                workflow_id,
                "SignalReceived",
                {"name": name, "payload": payload},
            )
            await _enqueue_workflow_task(conn, workflow_id)
            await conn.execute(
                "UPDATE workflows SET updated_at = now() WHERE id = $1",
                workflow_id,
            )
            return dict(event)


async def cancel_workflow(
    pool: asyncpg.Pool,
    workflow_id: uuid.UUID,
) -> dict[str, Any]:
    """Lock workflow row, mark status CANCELLED if RUNNING, and append WorkflowCancelled."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await _lock_workflow_row(conn, workflow_id)
            if row is None:
                raise WorkflowNotFoundError(f"Workflow {workflow_id} not found")

            if row["status"] == "RUNNING":
                await append_event(
                    conn,
                    workflow_id,
                    "WorkflowCancelled",
                    {},
                )
                updated = await conn.fetchrow(
                    """
                    UPDATE workflows
                    SET status = 'CANCELLED', updated_at = now()
                    WHERE id = $1
                    RETURNING id, type, client_key, input, status, result, created_at, updated_at
                    """,
                    workflow_id,
                )
                return dict(updated)

            return dict(row)
