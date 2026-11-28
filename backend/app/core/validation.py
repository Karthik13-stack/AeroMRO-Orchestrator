"""Validate-retry-escalate: invalid agent output never travels downstream."""
from __future__ import annotations

from typing import Any, Callable, Optional, TypeVar

from pydantic import BaseModel, ValidationError

from .errors import EscalationRequired
from .runctx import record_step

M = TypeVar("M", bound=BaseModel)


def validate_with_retry(
    model: type[M],
    producer: Callable[[int, Optional[str]], Any],
    *,
    task: str,
    agent: str = "agent",
    max_attempts: int = 3,
    record: Callable[[str, str, dict[str, Any]], None] | None = None,
) -> M:
    """Call ``producer(attempt, last_error)`` until its output validates as ``model``.

    Producer exceptions that are not ValidationError/ValueError propagate. After
    ``max_attempts`` failures raise EscalationRequired.
    """
    rec = record or record_step
    last_error: Optional[str] = None
    for attempt in range(1, max_attempts + 1):
        try:
            raw = producer(attempt, last_error)
            obj = raw if isinstance(raw, model) else model.model_validate(raw)
        except (ValidationError, ValueError, TypeError) as exc:
            last_error = _short(exc)
            rec(agent, "validation_retry", {"task": task, "attempt": attempt, "error": last_error})
            continue
        rec(agent, "validation_ok", {"task": task, "attempt": attempt})
        return obj
    rec(agent, "escalated", {"task": task, "attempts": max_attempts, "error": last_error})
    raise EscalationRequired(task, max_attempts, last_error or "unknown")


def _short(exc: Exception) -> str:
    msg = str(exc).replace("\n", " ")
    return msg[:300]
