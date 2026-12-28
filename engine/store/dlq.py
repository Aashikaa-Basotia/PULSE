from __future__ import annotations

import uuid
from typing import Any

import asyncpg


class DeadLetterNotFoundError(LookupError):
    """Raised when a dead-lettered task ID does not exist."""


async def list_dead_letters(
    pool: asyncpg.Pool,
    limit: int = 50,
) -> list[dict[str, Any]]:
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT task_id, workflow_id, activity_name, args, attempts, last_error, died_at
            FROM dead_letters
            ORDER BY died_at DESC
            LIMIT $1
            """,
            limit,
        )
        return [dict(row) for row in rows]


async def redrive_dead_letter(
    pool: asyncpg.Pool,
    task_id: uuid.UUID,
) -> dict[str, Any]:
    """Atomically remove a task from dead_letters and reset it to PENDING with attempt=0."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            deleted = await conn.fetchrow(
                "DELETE FROM dead_letters WHERE task_id = $1 RETURNING task_id",
                task_id,
            )
            if deleted is None:
                raise DeadLetterNotFoundError(f"Dead-letter task {task_id} not found")

            updated = await conn.fetchrow(
                """
                UPDATE tasks
                SET status = 'PENDING',
                    attempt = 0,
                    run_at = now(),
                    last_error = NULL,
                    lease_owner = NULL,
                    lease_expires_at = NULL
                WHERE id = $1
                RETURNING *
                """,
                task_id,
            )
            if updated is None:
                raise DeadLetterNotFoundError(f"Task {task_id} not found")

            return dict(updated)
