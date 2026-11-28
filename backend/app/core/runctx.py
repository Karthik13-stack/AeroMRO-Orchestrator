"""Run context: lets agents record audit steps tagged with the current run id.

LangGraph executes sync nodes in worker threads, so a ContextVar (copied into the
worker by the orchestrator) is used rather than a module global.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Optional

from .audit import AuditLog

Recorder = Callable[[str, str, dict[str, Any]], None]  # (agent, kind, data)


@dataclass
class RunContext:
    run_id: str
    audit: AuditLog


_current: ContextVar[Optional[RunContext]] = ContextVar("aeromro_run", default=None)


@contextmanager
def run_context(run_id: str, audit: AuditLog) -> Iterator[RunContext]:
    ctx = RunContext(run_id, audit)
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


def current_run() -> Optional[RunContext]:
    return _current.get()


def record_step(agent: str, kind: str, data: dict[str, Any] | None = None) -> None:
    """Append an audit step if a run context is active; otherwise a no-op."""
    ctx = _current.get()
    if ctx is not None:
        ctx.audit.append(ctx.run_id, agent, kind, data or {})
