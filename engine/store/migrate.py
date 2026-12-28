from __future__ import annotations

import asyncio
import os
from pathlib import Path

import asyncpg

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
MIGRATION_LOCK_KEY = 73591042


async def run_migrations(
    conn_or_dsn: asyncpg.Connection | asyncpg.Pool | str,
    migrations_dir: Path = MIGRATIONS_DIR,
) -> list[str]:
    """Apply numbered SQL migration files idempotently using raw SQL."""
    if isinstance(conn_or_dsn, str):
        conn = await asyncpg.connect(conn_or_dsn)
        try:
            return await _apply_on_connection(conn, migrations_dir)
        finally:
            await conn.close()
    elif isinstance(conn_or_dsn, asyncpg.Pool):
        async with conn_or_dsn.acquire() as conn:
            return await _apply_on_connection(conn, migrations_dir)
    else:
        return await _apply_on_connection(conn_or_dsn, migrations_dir)


async def _apply_on_connection(conn: asyncpg.Connection, migrations_dir: Path) -> list[str]:
    applied_now: list[str] = []
    await conn.execute("SELECT pg_advisory_lock($1)", MIGRATION_LOCK_KEY)
    try:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version    text PRIMARY KEY,
              applied_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )

        rows = await conn.fetch("SELECT version FROM schema_migrations")
        already_applied = {row["version"] for row in rows}

        migration_files = sorted(migrations_dir.glob("*.sql"))
        for path in migration_files:
            version = path.name
            if version in already_applied:
                continue
            sql = path.read_text(encoding="utf-8")
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES ($1)",
                    version,
                )
            applied_now.append(version)
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", MIGRATION_LOCK_KEY)

    return applied_now


def main() -> None:
    dsn = os.environ.get("DATABASE_URL", "postgresql://pulse:pulse@localhost:5432/pulse")
    applied = asyncio.run(run_migrations(dsn))
    if applied:
        print(f"Applied migrations: {', '.join(applied)}")
    else:
        print("No new migrations to apply.")


if __name__ == "__main__":
    main()
