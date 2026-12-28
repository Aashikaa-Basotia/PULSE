from __future__ import annotations

import random
import uuid
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from engine.core.retry import RetryPolicy
from sdk.decorators import ActivityError, NonDeterminismError, WorkflowSuspended


@dataclass(slots=True)
class PendingCommand:
    """A newly emitted command (event + optional task/timer row) to persist atomically."""

    event_type: str
    event_payload: dict[str, Any]
    task: dict[str, Any] | None = None
    timer: dict[str, Any] | None = None


@dataclass(slots=True)
class ReplayOutcome:
    """Result of running a workflow function against its recorded event history."""

    status: str  # "SUSPENDED" | "COMPLETED" | "FAILED" | "CANCELLED"
    commands: list[PendingCommand] = field(default_factory=list)
    recorded_commands: list[dict[str, Any]] = field(default_factory=list)
    result: Any | None = None
    error: str | None = None


def _resolve_activity_name(activity_fn: Callable[..., Any] | str) -> str:
    if isinstance(activity_fn, str):
        return activity_fn
    return getattr(activity_fn, "__pulse_name__", activity_fn.__name__)


class WorkflowContext:
    """Deterministic replay context passed as the first argument to @workflow functions."""

    def __init__(
        self,
        workflow_id: uuid.UUID,
        events: list[dict[str, Any]],
    ) -> None:
        self.workflow_id = workflow_id
        self.command_counter = 0
        self.pending_commands: list[PendingCommand] = []
        self.recorded_commands: list[dict[str, Any]] = []

        self._scheduled: dict[int, tuple[str, dict[str, Any]]] = {}
        self._outcomes: dict[int, tuple[str, dict[str, Any]]] = {}
        self._signals: dict[str, deque[Any]] = defaultdict(deque)

        for event in events:
            ev_type = event["type"]
            payload = event["payload"] or {}
            if ev_type == "SignalReceived":
                sig_name = payload.get("name")
                if sig_name is not None:
                    self._signals[str(sig_name)].append(payload.get("payload"))
                continue
            cmd_id = payload.get("command_id")
            if cmd_id is None:
                continue
            if ev_type in ("ActivityScheduled", "TimerStarted", "MarkerRecorded"):
                self._scheduled[int(cmd_id)] = (ev_type, payload)
            elif ev_type in ("ActivityCompleted", "ActivityFailed", "TimerFired"):
                self._outcomes[int(cmd_id)] = (ev_type, payload)

    def _next_command_id(self) -> int:
        self.command_counter += 1
        return self.command_counter

    async def execute_activity(
        self,
        activity_fn: Callable[..., Awaitable[Any]] | str,
        *args: Any,
        retry: RetryPolicy | None = None,
    ) -> Any:
        cmd_id = self._next_command_id()
        activity_name = _resolve_activity_name(activity_fn)
        self.recorded_commands.append(
            {
                "command_id": cmd_id,
                "type": "ActivityScheduled",
                "name": activity_name,
                "args": list(args),
            }
        )

        if cmd_id in self._scheduled:
            ev_type, payload = self._scheduled[cmd_id]
            if ev_type != "ActivityScheduled":
                raise NonDeterminismError(
                    f"Determinism mismatch at command_id={cmd_id}: "
                    f"expected ActivityScheduled({activity_name}), history has {ev_type}"
                )
            recorded_name = payload.get("name")
            if recorded_name != activity_name:
                raise NonDeterminismError(
                    f"Determinism mismatch at command_id={cmd_id}: "
                    f"workflow called activity '{activity_name}', history has '{recorded_name}'"
                )

            outcome = self._outcomes.get(cmd_id)
            if outcome is None:
                raise WorkflowSuspended()

            out_type, out_payload = outcome
            if out_type == "ActivityCompleted":
                return out_payload.get("result")
            if out_type == "ActivityFailed":
                raise ActivityError(out_payload.get("error", "Activity failed"))
            raise WorkflowSuspended()

        max_attempts = retry.max_attempts if retry is not None else 5
        idempotency_key = f"{self.workflow_id}:{cmd_id}"
        self.pending_commands.append(
            PendingCommand(
                event_type="ActivityScheduled",
                event_payload={
                    "command_id": cmd_id,
                    "name": activity_name,
                    "args": list(args),
                },
                task={
                    "workflow_id": self.workflow_id,
                    "kind": "ACTIVITY",
                    "command_id": cmd_id,
                    "activity_name": activity_name,
                    "args": list(args),
                    "idempotency_key": idempotency_key,
                    "max_attempts": max_attempts,
                },
            )
        )
        raise WorkflowSuspended()

    async def sleep(self, duration: timedelta) -> None:
        cmd_id = self._next_command_id()
        self.recorded_commands.append(
            {
                "command_id": cmd_id,
                "type": "TimerStarted",
                "duration_seconds": duration.total_seconds(),
            }
        )

        if cmd_id in self._scheduled:
            ev_type, _ = self._scheduled[cmd_id]
            if ev_type != "TimerStarted":
                raise NonDeterminismError(
                    f"Determinism mismatch at command_id={cmd_id}: "
                    f"expected TimerStarted, history has {ev_type}"
                )
            outcome = self._outcomes.get(cmd_id)
            if outcome is not None and outcome[0] == "TimerFired":
                return
            raise WorkflowSuspended()

        fire_at = datetime.now(timezone.utc) + duration
        self.pending_commands.append(
            PendingCommand(
                event_type="TimerStarted",
                event_payload={
                    "command_id": cmd_id,
                    "fire_at": fire_at.isoformat(),
                },
                timer={
                    "id": uuid.uuid4(),
                    "workflow_id": self.workflow_id,
                    "command_id": cmd_id,
                    "fire_at": fire_at,
                },
            )
        )
        raise WorkflowSuspended()

    async def wait_for_signal(self, name: str) -> Any:
        """Consume the next recorded SignalReceived event for `name`, or suspend."""
        queue = self._signals.get(name)
        if queue:
            payload = queue.popleft()
            self.recorded_commands.append(
                {
                    "type": "SignalReceived",
                    "name": name,
                    "payload": payload,
                }
            )
            return payload
        raise WorkflowSuspended()

    def _record_marker(self, kind: str, value_factory: Callable[[], Any]) -> Any:
        cmd_id = self._next_command_id()
        if cmd_id in self._scheduled:
            ev_type, payload = self._scheduled[cmd_id]
            if ev_type != "MarkerRecorded":
                raise NonDeterminismError(
                    f"Determinism mismatch at command_id={cmd_id}: "
                    f"expected MarkerRecorded({kind}), history has {ev_type}"
                )
            recorded_kind = payload.get("kind")
            if recorded_kind != kind:
                raise NonDeterminismError(
                    f"Determinism mismatch at command_id={cmd_id}: "
                    f"expected marker '{kind}', history has '{recorded_kind}'"
                )
            value = payload.get("value")
        else:
            value = value_factory()
            payload = {"command_id": cmd_id, "kind": kind, "value": value}
            self._scheduled[cmd_id] = ("MarkerRecorded", payload)
            self.pending_commands.append(
                PendingCommand(
                    event_type="MarkerRecorded",
                    event_payload=payload,
                )
            )

        self.recorded_commands.append(
            {
                "command_id": cmd_id,
                "type": "MarkerRecorded",
                "kind": kind,
                "value": value,
            }
        )
        return value

    def now(self) -> datetime:
        iso_value = self._record_marker("now", lambda: datetime.now(timezone.utc).isoformat())
        return datetime.fromisoformat(iso_value)

    def random(self) -> float:
        return float(self._record_marker("random", random.random))

    def uuid(self) -> str:
        return str(self._record_marker("uuid", lambda: str(uuid.uuid4())))


async def replay_workflow(
    workflow_id: uuid.UUID,
    workflow_fn: Callable[[WorkflowContext, Any], Awaitable[Any]],
    workflow_input: Any,
    events: list[dict[str, Any]],
    *,
    workflow_status: str | None = None,
) -> ReplayOutcome:
    """Replay a workflow function against ordered workflow_events."""
    if workflow_status == "CANCELLED" or any(
        event.get("type") == "WorkflowCancelled" for event in events
    ):
        return ReplayOutcome(status="CANCELLED")

    ctx = WorkflowContext(workflow_id=workflow_id, events=events)
    try:
        result = await workflow_fn(ctx, workflow_input)
    except WorkflowSuspended:
        return ReplayOutcome(
            status="SUSPENDED",
            commands=ctx.pending_commands,
            recorded_commands=ctx.recorded_commands,
        )
    except NonDeterminismError:
        raise
    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        ctx.pending_commands.append(
            PendingCommand(
                event_type="WorkflowFailed",
                event_payload={"error": error_msg},
            )
        )
        return ReplayOutcome(
            status="FAILED",
            commands=ctx.pending_commands,
            recorded_commands=ctx.recorded_commands,
            error=error_msg,
        )

    ctx.pending_commands.append(
        PendingCommand(
            event_type="WorkflowCompleted",
            event_payload={"result": result},
        )
    )
    return ReplayOutcome(
        status="COMPLETED",
        commands=ctx.pending_commands,
        recorded_commands=ctx.recorded_commands,
        result=result,
    )
