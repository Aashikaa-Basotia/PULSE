from __future__ import annotations

import asyncio
import random
import uuid
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field


class FaultConfig(BaseModel):
    fail_next_n: int = Field(default=0, ge=0)
    fail_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    latency_ms: int = Field(default=0, ge=0)


class ChargeRequest(BaseModel):
    amount: int = Field(..., ge=0)
    order_id: str | None = None
    currency: str = "USD"


def create_payment_app() -> FastAPI:
    app = FastAPI(title="PULSE Fake Payment Service")
    state: dict[str, Any] = {
        "fail_next_n": 0,
        "fail_rate": 0.0,
        "latency_ms": 0,
        "total_requests": 0,
        "unique_applied": 0,
        "results": {},
        "per_key": {},
    }

    def _record_key(key: str) -> dict[str, int]:
        entry = state["per_key"].setdefault(key, {"total_requests": 0, "unique_applied": 0})
        entry["total_requests"] += 1
        state["total_requests"] += 1
        return entry

    @app.post("/config")
    async def set_config(cfg: FaultConfig) -> dict[str, Any]:
        state["fail_next_n"] = cfg.fail_next_n
        state["fail_rate"] = cfg.fail_rate
        state["latency_ms"] = cfg.latency_ms
        return cfg.model_dump()

    @app.get("/stats")
    async def get_stats() -> dict[str, Any]:
        return {
            "total_requests": state["total_requests"],
            "unique_applied": state["unique_applied"],
            "per_key": state["per_key"],
        }

    @app.post("/reset")
    async def reset() -> dict[str, str]:
        state["fail_next_n"] = 0
        state["fail_rate"] = 0.0
        state["latency_ms"] = 0
        state["total_requests"] = 0
        state["unique_applied"] = 0
        state["results"] = {}
        state["per_key"] = {}
        return {"status": "reset"}

    @app.post("/charge")
    async def charge(
        body: ChargeRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        if not idempotency_key:
            raise HTTPException(status_code=400, detail="Missing Idempotency-Key header")

        entry = _record_key(idempotency_key)

        if state["latency_ms"] > 0:
            await asyncio.sleep(state["latency_ms"] / 1000.0)

        if idempotency_key in state["results"]:
            return state["results"][idempotency_key]

        if state["fail_next_n"] > 0:
            state["fail_next_n"] -= 1
            raise HTTPException(status_code=500, detail="Injected payment failure")

        if state["fail_rate"] > 0.0 and random.random() < state["fail_rate"]:
            raise HTTPException(status_code=500, detail="Random injected payment failure")

        result = {
            "charge_id": str(uuid.uuid4()),
            "idempotency_key": idempotency_key,
            "amount": body.amount,
            "currency": body.currency,
            "order_id": body.order_id,
            "status": "CHARGED",
        }
        state["results"][idempotency_key] = result
        state["unique_applied"] += 1
        entry["unique_applied"] += 1
        return result

    return app


app = create_payment_app()
