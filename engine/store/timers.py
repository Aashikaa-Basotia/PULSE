from __future__ import annotations

import uuid

import asyncpg

from engine.store.workflows import append_event


async def fire_due_timers(
    pool: asyncpg.Pool,
    batch_size: int = 50,
) -> int:
    """Fire up to batch_size due timers safely across concurrent schedulers.

    Uses FOR UPDATE SKIP LOCKED inside a transaction so multiple scheduler instances
    never fire the same timer twice. For each due timer:
    - mark fired = true
    - lock parent workflows row (FOR UPDATE)
    - append TimerFired(command_id)
    - insert a WORKFLOW task so replay resumes automatically
    """
    fired_count = 0
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """
                SELECT id, workflow_id, command_id, fire_at
                FROM timers
                WHERE fired = false AND fire_at <= now()
                ORDER BY fire_at
                FOR UPDATE SKIP LOCKED
                LIMIT $1
                """,
                int(batch_size),
            )
            for row in rows:
                timer_id = row["id"]
                workflow_id = row["workflow_id"]
                command_id = int(row["command_id"])

                await conn.execute(
                    "UPDATE timers SET fired = true WHERE id = $1",
                    timer_id,
                )

                locked = await conn.fetchrow(
                    "SELECT id FROM workflows WHERE id = $1 FOR UPDATE",
                    workflow_id,
                )
                if locked is None:
                    continue

                await append_event(
                    conn,
                    workflow_id,
                    "TimerFired",
                    {"command_id": command_id},
                )
                await conn.execute(
                    """
                    INSERT INTO tasks (id, workflow_id, kind, status)
                    VALUES ($1, $2, 'WORKFLOW', 'PENDING')
                    """,
                    uuid.uuid4(),
                    workflow_id,
                )
                fired_count += 1

    return fired_count
