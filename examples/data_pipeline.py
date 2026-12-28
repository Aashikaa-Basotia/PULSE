from __future__ import annotations

from typing import Any

from sdk import RetryPolicy, activity, workflow

# Optional failure counters keyed by "{pipeline_id}:{step}" for deterministic retry demos/tests.
_TRANSIENT_FAILURES: dict[str, int] = {}


def configure_transient_failures(failures: dict[str, int]) -> None:
    _TRANSIENT_FAILURES.clear()
    _TRANSIENT_FAILURES.update(failures)


def _maybe_fail(pipeline_id: str, step: str) -> None:
    key = f"{pipeline_id}:{step}"
    remaining = _TRANSIENT_FAILURES.get(key, 0)
    if remaining > 0:
        _TRANSIENT_FAILURES[key] = remaining - 1
        raise RuntimeError(f"Transient {step} error for pipeline {pipeline_id}")


@activity
async def extract_data(pipeline_id: str, source: str) -> dict[str, Any]:
    _maybe_fail(pipeline_id, "extract")
    return {"source": source, "records": [1, 2, 3, 4]}


@activity
async def transform_data(pipeline_id: str, records: list[int]) -> dict[str, Any]:
    _maybe_fail(pipeline_id, "transform")
    return {"records": [x * 10 for x in records]}


@activity
async def load_data(
    pipeline_id: str,
    records: list[int],
    destination: str,
) -> dict[str, Any]:
    _maybe_fail(pipeline_id, "load")
    return {
        "pipeline_id": pipeline_id,
        "destination": destination,
        "loaded_count": len(records),
        "records": records,
        "status": "LOADED",
    }


@workflow
async def data_pipeline_workflow(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Extract -> Transform -> Load workflow with distinct RetryPolicy settings per step."""
    pipeline_id = payload["pipeline_id"]
    source = payload.get("source", "s3://raw/events")
    destination = payload.get("destination", "warehouse.events")

    extracted = await ctx.execute_activity(
        extract_data,
        pipeline_id,
        source,
        retry=RetryPolicy(max_attempts=3),
    )
    transformed = await ctx.execute_activity(
        transform_data,
        pipeline_id,
        extracted["records"],
        retry=RetryPolicy(max_attempts=4),
    )
    return await ctx.execute_activity(
        load_data,
        pipeline_id,
        transformed["records"],
        destination,
        retry=RetryPolicy(max_attempts=5),
    )
