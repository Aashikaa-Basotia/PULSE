from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, overload

WorkflowFn = Callable[..., Awaitable[Any]]
ActivityFn = Callable[..., Awaitable[Any]]

WORKFLOW_REGISTRY: dict[str, WorkflowFn] = {}
ACTIVITY_REGISTRY: dict[str, ActivityFn] = {}

current_idempotency_key: ContextVar[str | None] = ContextVar(
    "pulse_current_idempotency_key",
    default=None,
)


class ActivityError(Exception):
    """Raised inside workflow code when an activity has permanently failed."""


class WorkflowSuspended(Exception):
    """Internal control-flow signal raised when replay needs to wait on external work."""


class NonDeterminismError(Exception):
    """Raised during replay when workflow code diverges from recorded event history."""


@overload
def workflow(fn: WorkflowFn, /) -> WorkflowFn: ...


@overload
def workflow(*, name: str | None = None) -> Callable[[WorkflowFn], WorkflowFn]: ...


def workflow(
    fn: WorkflowFn | None = None,
    *,
    name: str | None = None,
) -> WorkflowFn | Callable[[WorkflowFn], WorkflowFn]:
    def decorator(func: WorkflowFn) -> WorkflowFn:
        wf_name = name or func.__name__
        setattr(func, "__pulse_name__", wf_name)
        WORKFLOW_REGISTRY[wf_name] = func
        return func

    if fn is not None:
        return decorator(fn)
    return decorator


@overload
def activity(fn: ActivityFn, /) -> ActivityFn: ...


@overload
def activity(*, name: str | None = None) -> Callable[[ActivityFn], ActivityFn]: ...


def activity(
    fn: ActivityFn | None = None,
    *,
    name: str | None = None,
) -> ActivityFn | Callable[[ActivityFn], ActivityFn]:
    def decorator(func: ActivityFn) -> ActivityFn:
        act_name = name or func.__name__
        setattr(func, "__pulse_name__", act_name)
        ACTIVITY_REGISTRY[act_name] = func
        return func

    if fn is not None:
        return decorator(fn)
    return decorator
