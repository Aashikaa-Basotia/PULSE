from __future__ import annotations

from datetime import timedelta
from typing import Any

from sdk import ActivityError, RetryPolicy, activity, workflow


@activity
async def settle_transaction(tx: dict[str, Any]) -> dict[str, Any]:
    """Settle a single transaction; raises RuntimeError if marked to fail."""
    if tx.get("should_fail"):
        raise RuntimeError(f"Settlement permanently failed for tx {tx['tx_id']}")
    return {
        "tx_id": tx["tx_id"],
        "amount": tx.get("amount", 0),
        "status": "SETTLED",
    }


@activity
async def finalize_settlement(
    batch_id: str,
    settled: list[str],
    failed: list[dict[str, str]],
) -> dict[str, Any]:
    return {
        "batch_id": batch_id,
        "total": len(settled) + len(failed),
        "settled_count": len(settled),
        "failed_count": len(failed),
        "settled": settled,
        "failed": failed,
    }


@workflow
async def payment_settlement_workflow(ctx: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Batch settlement workflow with a timer window, per-tx retries, and DLQ handling.

    Transactions that exhaust retries land in dead_letters and raise ActivityError,
    which is caught so the rest of the batch still settles and summarizes cleanly.
    """
    batch_id = payload["batch_id"]
    transactions = payload.get("transactions", [])
    delay_seconds = float(payload.get("delay_seconds", 0.2))
    max_attempts = int(payload.get("max_attempts", 2))

    await ctx.sleep(timedelta(seconds=delay_seconds))

    settled: list[str] = []
    failed: list[dict[str, str]] = []
    for tx in transactions:
        try:
            result = await ctx.execute_activity(
                settle_transaction,
                tx,
                retry=RetryPolicy(max_attempts=max_attempts),
            )
            settled.append(result["tx_id"])
        except ActivityError as exc:
            failed.append({"tx_id": tx["tx_id"], "error": str(exc)})

    return await ctx.execute_activity(finalize_settlement, batch_id, settled, failed)
