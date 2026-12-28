from engine.core.retry import RetryPolicy
from sdk.decorators import (
    ACTIVITY_REGISTRY,
    WORKFLOW_REGISTRY,
    ActivityError,
    NonDeterminismError,
    WorkflowSuspended,
    activity,
    current_idempotency_key,
    workflow,
)


def __getattr__(name: str):
    if name == "WorkflowContext":
        from engine.core.replay import WorkflowContext

        return WorkflowContext
    raise AttributeError(f"module 'sdk' has no attribute {name!r}")


__all__ = [
    "ACTIVITY_REGISTRY",
    "WORKFLOW_REGISTRY",
    "ActivityError",
    "NonDeterminismError",
    "RetryPolicy",
    "WorkflowContext",
    "WorkflowSuspended",
    "activity",
    "current_idempotency_key",
    "workflow",
]
