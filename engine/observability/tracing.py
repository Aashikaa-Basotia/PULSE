from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Span, Tracer

_TRACER_PROVIDER_CONFIGURED = False


def get_tracer(name: str = "pulse") -> Tracer:
    """Return an OpenTelemetry tracer backed by a non-blocking in-process TracerProvider."""
    global _TRACER_PROVIDER_CONFIGURED
    if not _TRACER_PROVIDER_CONFIGURED:
        provider = TracerProvider(resource=Resource.create({"service.name": "pulse"}))
        trace.set_tracer_provider(provider)
        _TRACER_PROVIDER_CONFIGURED = True
    return trace.get_tracer(name)


@contextmanager
def workflow_span(
    workflow_id: Any,
    task_id: Any = None,
    *,
    workflow_type: str | None = None,
) -> Iterator[Span]:
    tracer = get_tracer("pulse.workflow")
    with tracer.start_as_current_span("pulse.workflow.replay") as span:
        span.set_attribute("workflow_id", str(workflow_id))
        if task_id is not None:
            span.set_attribute("task_id", str(task_id))
        if workflow_type is not None:
            span.set_attribute("workflow_type", workflow_type)
        yield span


@contextmanager
def activity_span(
    workflow_id: Any,
    task_id: Any,
    activity_name: str,
) -> Iterator[Span]:
    tracer = get_tracer("pulse.activity")
    with tracer.start_as_current_span(f"pulse.activity.{activity_name}") as span:
        span.set_attribute("workflow_id", str(workflow_id))
        span.set_attribute("task_id", str(task_id))
        span.set_attribute("activity_name", activity_name)
        yield span
