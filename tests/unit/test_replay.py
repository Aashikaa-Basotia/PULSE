from __future__ import annotations

import uuid
from typing import Any

import pytest

from engine.core.replay import replay_workflow
from sdk import ActivityError, NonDeterminismError, RetryPolicy, activity, workflow


@activity(name="step_one_unit")
async def step_one(value: int) -> dict[str, Any]:
    raise AssertionError("Activity must not execute during replay")


@activity(name="step_two_unit")
async def step_two(tag: str, doubled: int) -> dict[str, Any]:
    raise AssertionError("Activity must not execute during replay")


@workflow(name="deterministic_sample_wf")
async def deterministic_sample_wf(ctx: Any, data: dict[str, Any]) -> dict[str, Any]:
    now = ctx.now()
    rand_val = ctx.random()
    req_id = ctx.uuid()
    first = await ctx.execute_activity(step_one, data["x"], retry=RetryPolicy(max_attempts=3))
    second = await ctx.execute_activity(step_two, req_id, first["doubled"])
    return {
        "now": now.isoformat(),
        "rand": rand_val,
        "req_id": req_id,
        "result": second["summary"],
    }


async def test_g6_replay_reproduces_identical_commands_and_result() -> None:
    """G6: Replaying a recorded history reproduces the exact same commands and final result."""
    wf_id = uuid.uuid4()
    events = [
        {"seq": 1, "type": "WorkflowStarted", "payload": {"type": "deterministic_sample_wf", "input": {"x": 21}}},
        {"seq": 2, "type": "MarkerRecorded", "payload": {"command_id": 1, "kind": "now", "value": "2026-12-28T12:00:00+00:00"}},
        {"seq": 3, "type": "MarkerRecorded", "payload": {"command_id": 2, "kind": "random", "value": 0.42}},
        {"seq": 4, "type": "MarkerRecorded", "payload": {"command_id": 3, "kind": "uuid", "value": "11111111-1111-1111-1111-111111111111"}},
        {"seq": 5, "type": "ActivityScheduled", "payload": {"command_id": 4, "name": "step_one_unit", "args": [21]}},
        {"seq": 6, "type": "ActivityCompleted", "payload": {"command_id": 4, "result": {"doubled": 42}}},
        {"seq": 7, "type": "ActivityScheduled", "payload": {"command_id": 5, "name": "step_two_unit", "args": ["11111111-1111-1111-1111-111111111111", 42]}},
        {"seq": 8, "type": "ActivityCompleted", "payload": {"command_id": 5, "result": {"summary": "ok:42"}}},
    ]

    outcome1 = await replay_workflow(wf_id, deterministic_sample_wf, {"x": 21}, events)
    outcome2 = await replay_workflow(wf_id, deterministic_sample_wf, {"x": 21}, events)

    assert outcome1.status == "COMPLETED"
    assert outcome1.commands == [
        c for c in outcome1.commands if c.event_type == "WorkflowCompleted"
    ]
    assert outcome1.result == {
        "now": "2026-12-28T12:00:00+00:00",
        "rand": 0.42,
        "req_id": "11111111-1111-1111-1111-111111111111",
        "result": "ok:42",
    }
    assert outcome2.result == outcome1.result
    assert outcome2.recorded_commands == outcome1.recorded_commands


async def test_replay_raises_non_determinism_on_activity_mismatch() -> None:
    wf_id = uuid.uuid4()
    events = [
        {"seq": 1, "type": "WorkflowStarted", "payload": {"type": "wf", "input": {}}},
        {"seq": 2, "type": "ActivityScheduled", "payload": {"command_id": 1, "name": "reserve_inventory", "args": []}},
        {"seq": 3, "type": "ActivityCompleted", "payload": {"command_id": 1, "result": {"ok": True}}},
    ]

    @workflow(name="modified_wf_test")
    async def modified_wf(ctx: Any, data: dict[str, Any]) -> None:
        # Changed activity at command_id=1 relative to history.
        await ctx.execute_activity(step_one, 1)

    with pytest.raises(NonDeterminismError):
        await replay_workflow(wf_id, modified_wf, {}, events)


async def test_replay_raises_non_determinism_on_marker_mismatch() -> None:
    wf_id = uuid.uuid4()
    events = [
        {"seq": 1, "type": "WorkflowStarted", "payload": {"type": "wf", "input": {}}},
        {"seq": 2, "type": "MarkerRecorded", "payload": {"command_id": 1, "kind": "now", "value": "2026-12-28T12:00:00+00:00"}},
    ]

    @workflow(name="marker_mismatch_wf")
    async def marker_mismatch_wf(ctx: Any, data: dict[str, Any]) -> str:
        # Expects uuid where history recorded now.
        return ctx.uuid()

    with pytest.raises(NonDeterminismError):
        await replay_workflow(wf_id, marker_mismatch_wf, {}, events)


async def test_replay_suspends_on_scheduled_activity_without_outcome() -> None:
    wf_id = uuid.uuid4()
    events = [
        {"seq": 1, "type": "WorkflowStarted", "payload": {"type": "wf", "input": {"x": 5}}},
        {"seq": 2, "type": "ActivityScheduled", "payload": {"command_id": 1, "name": "step_one_unit", "args": [5]}},
    ]

    @workflow(name="suspend_wf")
    async def suspend_wf(ctx: Any, data: dict[str, Any]) -> Any:
        return await ctx.execute_activity(step_one, data["x"])

    outcome = await replay_workflow(wf_id, suspend_wf, {"x": 5}, events)
    assert outcome.status == "SUSPENDED"
    assert outcome.commands == []


async def test_replay_raises_activity_error_on_activity_failed() -> None:
    wf_id = uuid.uuid4()
    events = [
        {"seq": 1, "type": "WorkflowStarted", "payload": {"type": "wf", "input": {"x": 5}}},
        {"seq": 2, "type": "ActivityScheduled", "payload": {"command_id": 1, "name": "step_one_unit", "args": [5]}},
        {"seq": 3, "type": "ActivityFailed", "payload": {"command_id": 1, "error": "boom"}},
    ]

    @workflow(name="catch_failure_wf")
    async def catch_failure_wf(ctx: Any, data: dict[str, Any]) -> str:
        try:
            await ctx.execute_activity(step_one, data["x"])
            return "unexpected"
        except ActivityError as exc:
            return f"caught:{exc}"

    outcome = await replay_workflow(wf_id, catch_failure_wf, {"x": 5}, events)
    assert outcome.status == "COMPLETED"
    assert outcome.result == "caught:boom"
