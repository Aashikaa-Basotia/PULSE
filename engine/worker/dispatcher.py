from __future__ import annotations

import time
from typing import Any

import asyncpg

from engine.core.replay import replay_workflow
from engine.observability.metrics import REPLAY_DURATION_SECONDS
from engine.observability.tracing import activity_span, workflow_span
from engine.store.workflows import get_workflow, get_workflow_events
from engine.worker.worker import TaskResult, WorkflowTaskResult
from sdk.decorators import ACTIVITY_REGISTRY, WORKFLOW_REGISTRY, current_idempotency_key


class TaskDispatcher:
    """Dispatches both WORKFLOW replay tasks and ACTIVITY tasks for a single Worker."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self.pool = pool

    async def handle_task(self, task: dict[str, Any]) -> TaskResult | WorkflowTaskResult:
        kind = task["kind"]
        if kind == "WORKFLOW":
            return await self._handle_workflow_task(task)
        if kind == "ACTIVITY":
            return await self._handle_activity_task(task)
        raise ValueError(f"Unknown task kind: {kind}")

    async def _handle_workflow_task(self, task: dict[str, Any]) -> WorkflowTaskResult:
        workflow_id = task["workflow_id"]
        wf = await get_workflow(self.pool, workflow_id)
        if wf is None:
            return WorkflowTaskResult()

        # Do not replay workflows already in a terminal state (e.g., CANCELLED).
        if wf["status"] != "RUNNING":
            return WorkflowTaskResult()

        wf_fn = WORKFLOW_REGISTRY.get(wf["type"])
        if wf_fn is None:
            raise LookupError(f"Workflow '{wf['type']}' is not registered")

        events = await get_workflow_events(self.pool, workflow_id)
        t0 = time.perf_counter()
        with workflow_span(workflow_id, task.get("id"), workflow_type=wf["type"]):
            outcome = await replay_workflow(
                workflow_id=workflow_id,
                workflow_fn=wf_fn,
                workflow_input=wf["input"],
                events=events,
                workflow_status=wf["status"],
            )
        REPLAY_DURATION_SECONDS.observe(time.perf_counter() - t0)

        if outcome.status == "CANCELLED":
            return WorkflowTaskResult()

        new_events = [(cmd.event_type, cmd.event_payload) for cmd in outcome.commands]
        next_tasks = [cmd.task for cmd in outcome.commands if cmd.task is not None]
        timers = [cmd.timer for cmd in outcome.commands if cmd.timer is not None]

        workflow_status: str | None = None
        workflow_result: Any | None = None
        if outcome.status == "COMPLETED":
            workflow_status = "COMPLETED"
            workflow_result = outcome.result
        elif outcome.status == "FAILED":
            workflow_status = "FAILED"
            workflow_result = {"error": outcome.error}

        return WorkflowTaskResult(
            events=new_events,
            next_tasks=next_tasks,
            timers=timers,
            workflow_status=workflow_status,
            workflow_result=workflow_result,
        )

    async def _handle_activity_task(self, task: dict[str, Any]) -> TaskResult:
        activity_name = task["activity_name"]
        activity_fn = ACTIVITY_REGISTRY.get(activity_name)
        if activity_fn is None:
            raise LookupError(f"Activity '{activity_name}' is not registered")

        raw_args = task.get("args")
        if raw_args is None:
            call_args: tuple[Any, ...] = ()
            call_kwargs: dict[str, Any] = {}
        elif isinstance(raw_args, list):
            call_args = tuple(raw_args)
            call_kwargs = {}
        elif isinstance(raw_args, dict):
            call_args = ()
            call_kwargs = raw_args
        else:
            call_args = (raw_args,)
            call_kwargs = {}

        token = current_idempotency_key.set(task.get("idempotency_key"))
        try:
            with activity_span(task["workflow_id"], task.get("id"), activity_name):
                result = await activity_fn(*call_args, **call_kwargs)
        finally:
            current_idempotency_key.reset(token)

        return TaskResult(
            event_type="ActivityCompleted",
            event_payload={
                "command_id": task.get("command_id"),
                "activity_name": activity_name,
                "result": result,
            },
            activity_result=result,
            next_task={
                "workflow_id": task["workflow_id"],
                "kind": "WORKFLOW",
            },
        )
