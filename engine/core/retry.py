from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Per-activity retry configuration with full-jitter exponential backoff."""

    max_attempts: int = 5
    base: float = 1.0
    cap: float = 60.0
    non_retryable_errors: tuple[type[BaseException] | str, ...] = field(default_factory=tuple)

    def is_non_retryable(self, exc: BaseException) -> bool:
        exc_type_name = type(exc).__name__
        for entry in self.non_retryable_errors:
            if isinstance(entry, str):
                if exc_type_name == entry:
                    return True
            elif isinstance(exc, entry):
                return True
        return False


def compute_backoff_delay(
    attempt: int,
    policy: RetryPolicy,
    *,
    rng: random.Random | None = None,
) -> float:
    """Full-jitter exponential backoff: random(0, min(cap, base * 2 ** (attempt - 1)))."""
    effective_attempt = max(1, attempt)
    upper = min(policy.cap, policy.base * (2 ** (effective_attempt - 1)))
    if upper <= 0.0:
        return 0.0
    generator = rng if rng is not None else random
    return generator.uniform(0.0, upper)


def should_retry(
    attempt: int,
    exc: BaseException,
    policy: RetryPolicy,
    *,
    task_max_attempts: int | None = None,
) -> bool:
    """Return True if another retry attempt is allowed for this exception."""
    if policy.is_non_retryable(exc):
        return False
    limit = policy.max_attempts if task_max_attempts is None else min(policy.max_attempts, task_max_attempts)
    return attempt < limit
