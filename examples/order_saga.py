from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

import httpx

from sdk import ActivityError, RetryPolicy, activity, current_idempotency_key, workflow

_INVENTORY_URL = os.environ.get("INVENTORY_URL", "http://localhost:8002")
_PAYMENT_URL = os.environ.get("PAYMENT_URL", "http://localhost:8003")
_inventory_client: httpx.AsyncClient | None = None
_payment_client: httpx.AsyncClient | None = None


def configure_clients(
    *,
    inventory_client: httpx.AsyncClient | None = None,
    payment_client: httpx.AsyncClient | None = None,
) -> None:
    """Allow tests to inject in-process ASGI httpx clients for the fake services."""
    global _inventory_client, _payment_client
    _inventory_client = inventory_client
    _payment_client = payment_client


def _headers() -> dict[str, str]:
    key = current_idempotency_key.get()
    return {"Idempotency-Key": key} if key else {}


async def _post_inventory(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    if _inventory_client is not None:
        resp = await _inventory_client.post(path, json=payload, headers=_headers())
        resp.raise_for_status()
        return resp.json()
    async with httpx.AsyncClient(base_url=_INVENTORY_URL) as client:
        resp = await client.post(path, json=payload, headers=_headers())
        resp.raise_for_status()
        return resp.json()


async def _post_payment(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    if _payment_client is not None:
        resp = await _payment_client.post(path, json=payload, headers=_headers())
        resp.raise_for_status()
        return resp.json()
    async with httpx.AsyncClient(base_url=_PAYMENT_URL) as client:
        resp = await client.post(path, json=payload, headers=_headers())
        resp.raise_for_status()
        return resp.json()


@activity
async def reserve_inventory(order_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return await _post_inventory("/reserve", {"order_id": order_id, "items": items})


@activity
async def charge_payment(order_id: str, amount: int) -> dict[str, Any]:
    return await _post_payment("/charge", {"order_id": order_id, "amount": amount})


@activity
async def release_inventory(order_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return await _post_inventory("/release", {"order_id": order_id, "items": items})


@activity
async def ship_order(order_id: str) -> dict[str, Any]:
    return {"order_id": order_id, "status": "SHIPPED"}


@workflow
async def order_workflow(ctx: Any, order: dict[str, Any]) -> dict[str, Any]:
    order_id = order["order_id"]
    items = order.get("items", [])
    amount = int(order.get("amount", 0))
    delay_seconds = float(order.get("delay_seconds", 300))

    await ctx.execute_activity(reserve_inventory, order_id, items)
    try:
        await ctx.execute_activity(
            charge_payment,
            order_id,
            amount,
            retry=RetryPolicy(max_attempts=5),
        )
    except ActivityError:
        await ctx.execute_activity(release_inventory, order_id, items)
        raise

    await ctx.sleep(timedelta(seconds=delay_seconds))
    return await ctx.execute_activity(ship_order, order_id)
