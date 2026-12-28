from __future__ import annotations

import asyncio
from typing import Any

from sdk import activity, workflow


@activity
async def gather_report_data(report_id: str) -> dict[str, Any]:
    return {"report_id": report_id, "rows": 1000}


@activity
async def render_large_report(
    report_id: str,
    data: dict[str, Any],
    duration_seconds: float = 2.5,
) -> dict[str, Any]:
    """Slow activity that outlives a short lease and relies on background heartbeats."""
    await asyncio.sleep(duration_seconds)
    return {
        "report_id": report_id,
        "rows_rendered": data.get("rows", 0),
        "artifact": f"reports/{report_id}.pdf",
    }


@activity
async def publish_report(report_id: str, artifact: dict[str, Any]) -> dict[str, Any]:
    return {
        "report_id": report_id,
        "artifact": artifact["artifact"],
        "status": "PUBLISHED",
    }


@workflow
async def report_generation_workflow(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Long-running multi-step report job demonstrating lease heartbeats on slow activities."""
    report_id = payload["report_id"]
    render_seconds = float(payload.get("render_seconds", 2.5))

    data = await ctx.execute_activity(gather_report_data, report_id)
    artifact = await ctx.execute_activity(
        render_large_report,
        report_id,
        data,
        render_seconds,
    )
    return await ctx.execute_activity(publish_report, report_id, artifact)
