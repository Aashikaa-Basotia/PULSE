from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncIterator

import asyncpg
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from engine.observability.logging import configure_logging
from engine.observability.metrics import refresh_db_metrics
from engine.store.db import create_db_pool, ensure_json_value, get_database_url
from engine.store.dlq import (
    DeadLetterNotFoundError,
    list_dead_letters,
    redrive_dead_letter,
)
from engine.store.migrate import run_migrations
from engine.store.schedules import (
    InvalidCronError,
    create_schedule,
    list_schedules,
)
from engine.store.tasks import list_active_workers
from engine.store.workflows import (
    WorkflowNotFoundError,
    WorkflowTerminalError,
    cancel_workflow,
    create_workflow,
    get_workflow,
    get_workflow_events,
    list_workflows,
    signal_workflow,
)


class StartWorkflowRequest(BaseModel):
    type: str = Field(..., min_length=1)
    input: dict[str, Any] = Field(default_factory=dict)
    client_key: str | None = None


class SignalWorkflowRequest(BaseModel):
    name: str = Field(..., min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class CreateScheduleRequest(BaseModel):
    workflow_type: str = Field(..., min_length=1)
    input: dict[str, Any] = Field(default_factory=dict)
    cron: str = Field(..., min_length=1)
    next_run_at: datetime | None = None
    enabled: bool = True


def _serialize_workflow(row: dict[str, Any], *, created: bool | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(row["id"]),
        "type": row["type"],
        "client_key": row["client_key"],
        "input": ensure_json_value(row["input"]),
        "status": row["status"],
        "result": ensure_json_value(row["result"]) if row["result"] is not None else None,
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }
    if created is not None:
        data["created"] = created
    return data


def _serialize_event(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "workflow_id": str(row["workflow_id"]),
        "seq": row["seq"],
        "type": row["type"],
        "payload": ensure_json_value(row["payload"]),
        "created_at": row["created_at"].isoformat(),
    }


def _serialize_schedule(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "workflow_type": row["workflow_type"],
        "input": ensure_json_value(row["input"]) if row["input"] is not None else {},
        "cron": row["cron"],
        "next_run_at": row["next_run_at"].isoformat(),
        "enabled": bool(row["enabled"]),
    }


def create_app(
    database_url: str | None = None,
    run_startup_migrations: bool = True,
) -> FastAPI:
    dsn = database_url or get_database_url()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        pool = await create_db_pool(dsn)
        if run_startup_migrations:
            await run_migrations(pool)
        app.state.db_pool = pool
        try:
            yield
        finally:
            await pool.close()

    app = FastAPI(title="PULSE Durable Workflow Engine", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _pool(request: Request) -> asyncpg.Pool:
        return request.app.state.db_pool

    @app.get("/health")
    async def health(request: Request) -> dict[str, str]:
        try:
            async with _pool(request).acquire() as conn:
                await conn.fetchval("SELECT 1")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Postgres unavailable: {exc}",
            ) from exc
        return {"status": "ok", "postgres": "ok"}

    @app.get("/metrics")
    async def metrics(request: Request) -> Response:
        await refresh_db_metrics(_pool(request))
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/workflows")
    async def get_workflows(
        request: Request,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        rows = await list_workflows(_pool(request), status=status, limit=limit)
        return [_serialize_workflow(row) for row in rows]

    @app.get("/workers")
    async def get_workers(request: Request, limit: int = 100) -> list[dict[str, Any]]:
        rows = await list_active_workers(_pool(request), limit=limit)
        return [
            {
                "worker_id": row["worker_id"],
                "task_id": str(row["task_id"]),
                "workflow_id": str(row["workflow_id"]),
                "kind": row["kind"],
                "activity_name": row["activity_name"],
                "fencing_token": row["fencing_token"],
                "lease_expires_at": (
                    row["lease_expires_at"].isoformat()
                    if row["lease_expires_at"] is not None
                    else None
                ),
                "status": row["status"],
            }
            for row in rows
        ]

    @app.post("/workflows")
    async def start_workflow(
        body: StartWorkflowRequest,
        request: Request,
        response: Response,
    ) -> dict[str, Any]:
        row, created = await create_workflow(
            _pool(request),
            workflow_type=body.type,
            workflow_input=body.input,
            client_key=body.client_key,
        )
        response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return _serialize_workflow(row, created=created)

    @app.get("/workflows/{workflow_id}")
    async def read_workflow(workflow_id: uuid.UUID, request: Request) -> dict[str, Any]:
        row = await get_workflow(_pool(request), workflow_id)
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
        return _serialize_workflow(row)

    @app.get("/workflows/{workflow_id}/events")
    async def read_workflow_events(
        workflow_id: uuid.UUID,
        request: Request,
    ) -> list[dict[str, Any]]:
        try:
            events = await get_workflow_events(_pool(request), workflow_id)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return [_serialize_event(ev) for ev in events]

    @app.post("/workflows/{workflow_id}/signal")
    async def post_signal(
        workflow_id: uuid.UUID,
        body: SignalWorkflowRequest,
        request: Request,
    ) -> dict[str, Any]:
        try:
            event = await signal_workflow(
                _pool(request),
                workflow_id=workflow_id,
                name=body.name,
                payload=body.payload,
            )
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except WorkflowTerminalError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return _serialize_event(event)

    @app.post("/workflows/{workflow_id}/cancel")
    async def post_cancel(workflow_id: uuid.UUID, request: Request) -> dict[str, Any]:
        try:
            row = await cancel_workflow(_pool(request), workflow_id)
        except WorkflowNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return _serialize_workflow(row)

    @app.get("/dlq")
    async def get_dlq(request: Request, limit: int = 50) -> list[dict[str, Any]]:
        rows = await list_dead_letters(_pool(request), limit=limit)
        return [
            {
                "task_id": str(row["task_id"]),
                "workflow_id": str(row["workflow_id"]) if row["workflow_id"] is not None else None,
                "activity_name": row["activity_name"],
                "args": ensure_json_value(row["args"]) if row["args"] is not None else None,
                "attempts": row["attempts"],
                "last_error": row["last_error"],
                "died_at": row["died_at"].isoformat(),
            }
            for row in rows
        ]

    @app.post("/dlq/{task_id}/redrive")
    async def post_redrive_dlq(task_id: uuid.UUID, request: Request) -> dict[str, Any]:
        try:
            row = await redrive_dead_letter(_pool(request), task_id)
        except DeadLetterNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return {
            "id": str(row["id"]),
            "workflow_id": str(row["workflow_id"]),
            "kind": row["kind"],
            "status": row["status"],
            "attempt": row["attempt"],
            "last_error": row["last_error"],
        }

    @app.post("/schedules", status_code=status.HTTP_201_CREATED)
    async def post_schedule(
        body: CreateScheduleRequest,
        request: Request,
    ) -> dict[str, Any]:
        try:
            row = await create_schedule(
                _pool(request),
                workflow_type=body.workflow_type,
                input=body.input,
                cron=body.cron,
                next_run_at=body.next_run_at,
                enabled=body.enabled,
            )
        except InvalidCronError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        return _serialize_schedule(row)

    @app.get("/schedules")
    async def get_schedules(request: Request, limit: int = 50) -> list[dict[str, Any]]:
        rows = await list_schedules(_pool(request), limit=limit)
        return [_serialize_schedule(row) for row in rows]

    return app


app = create_app()
