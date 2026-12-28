from __future__ import annotations

import random

from engine.core.retry import RetryPolicy, compute_backoff_delay, should_retry


class CustomValidationError(Exception):
    pass


def test_full_jitter_backoff_bounds_attempts_1_to_6() -> None:
    policy = RetryPolicy(max_attempts=6, base=1.0, cap=10.0)
    rng = random.Random(42)

    for attempt in range(1, 7):
        ceiling = min(policy.cap, policy.base * (2 ** (attempt - 1)))
        samples = [compute_backoff_delay(attempt, policy, rng=rng) for _ in range(200)]
        assert all(0.0 <= d <= ceiling for d in samples)
        assert max(samples) > 0.0
        # Ensure jitter actually spreads values (not constant).
        assert len({round(d, 6) for d in samples}) > 10


def test_backoff_respects_cap() -> None:
    policy = RetryPolicy(max_attempts=10, base=2.0, cap=5.0)
    rng = random.Random(7)
    for attempt in (4, 5, 6, 10):
        for _ in range(50):
            delay = compute_backoff_delay(attempt, policy, rng=rng)
            assert 0.0 <= delay <= 5.0


def test_non_retryable_error_skips_retries_immediately() -> None:
    policy_by_class = RetryPolicy(
        max_attempts=5,
        non_retryable_errors=(CustomValidationError,),
    )
    assert should_retry(attempt=1, exc=CustomValidationError("bad input"), policy=policy_by_class) is False
    assert should_retry(attempt=1, exc=RuntimeError("transient"), policy=policy_by_class) is True
    assert should_retry(attempt=5, exc=RuntimeError("exhausted"), policy=policy_by_class) is False

    policy_by_name = RetryPolicy(
        max_attempts=5,
        non_retryable_errors=("ValueError",),
    )
    assert should_retry(attempt=1, exc=ValueError("invalid"), policy=policy_by_name) is False
    assert should_retry(attempt=1, exc=TimeoutError("timeout"), policy=policy_by_name) is True
