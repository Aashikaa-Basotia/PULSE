from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

workflow_id_var: ContextVar[str | None] = ContextVar("pulse_workflow_id", default=None)
task_id_var: ContextVar[str | None] = ContextVar("pulse_task_id", default=None)
fencing_token_var: ContextVar[int | None] = ContextVar("pulse_fencing_token", default=None)
worker_id_var: ContextVar[str | None] = ContextVar("pulse_worker_id", default=None)


@contextmanager
def log_context(
    *,
    workflow_id: Any = None,
    task_id: Any = None,
    fencing_token: int | None = None,
    worker_id: str | None = None,
) -> Iterator[None]:
    """Bind structured PULSE context fields for the duration of a block."""
    tokens: list[tuple[ContextVar[Any], Any]] = []
    if workflow_id is not None:
        tokens.append((workflow_id_var, workflow_id_var.set(str(workflow_id))))
    if task_id is not None:
        tokens.append((task_id_var, task_id_var.set(str(task_id))))
    if fencing_token is not None:
        tokens.append((fencing_token_var, fencing_token_var.set(int(fencing_token))))
    if worker_id is not None:
        tokens.append((worker_id_var, worker_id_var.set(str(worker_id))))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter emitting core metadata and PULSE context fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        wf_id = getattr(record, "workflow_id", None) or workflow_id_var.get()
        t_id = getattr(record, "task_id", None) or task_id_var.get()
        token = getattr(record, "fencing_token", None)
        if token is None:
            token = fencing_token_var.get()
        w_id = getattr(record, "worker_id", None) or worker_id_var.get()

        if wf_id is not None:
            payload["workflow_id"] = str(wf_id)
        if t_id is not None:
            payload["task_id"] = str(t_id)
        if token is not None:
            payload["fencing_token"] = int(token)
        if w_id is not None:
            payload["worker_id"] = str(w_id)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload)


def configure_logging(level: str | None = None) -> None:
    """Configure the root logger to emit structured JSON logs to stdout."""
    resolved = (level or os.environ.get("LOG_LEVEL", "INFO")).upper()
    root = logging.getLogger()
    root.setLevel(resolved)

    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root.handlers = [handler]
