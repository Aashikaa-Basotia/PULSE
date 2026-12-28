from __future__ import annotations

import json
import os
from typing import Any

import asyncpg

DEFAULT_DATABASE_URL = "postgresql://pulse:pulse@localhost:5432/pulse"


def get_database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


async def _init_connection(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec(
        "jsonb",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )
    await conn.set_type_codec(
        "json",
        encoder=json.dumps,
        decoder=json.loads,
        schema="pg_catalog",
    )


async def create_db_pool(
    database_url: str | None = None,
    min_size: int = 1,
    max_size: int = 10,
) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        dsn=database_url or get_database_url(),
        min_size=min_size,
        max_size=max_size,
        init=_init_connection,
    )


def ensure_json_value(value: Any) -> Any:
    """Decode stringified jsonb if a connection did not register a jsonb codec."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value
