"""Shared exception types (no heavy imports so every layer may use them)."""
from __future__ import annotations


class AeroError(Exception):
    """Base class for domain errors."""


class EscalationRequired(AeroError):
    """An agent could not produce valid output; a human must take over."""

    def __init__(self, task: str, attempts: int, last_error: str):
        super().__init__(f"{task}: output failed validation after {attempts} attempt(s): {last_error}")
        self.task = task
        self.attempts = attempts
        self.last_error = last_error


class CodedError(AeroError):
    """Error carrying a stable machine-readable code."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class SignatureRejected(CodedError):
    """A signed decision failed verification."""


class GateRefusal(CodedError):
    """The human gate refused a resume payload."""


class TicketRefusedError(CodedError):
    """Ticket creation refused (raised by the ticket service; caught by the graph)."""
