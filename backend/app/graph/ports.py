"""Ports injected into the graph. The graph package NEVER imports the ticket service or ERP writer."""
from __future__ import annotations

from typing import Any, Callable, Protocol


class TicketPort(Protocol):
    def create_ticket(self, proposal: dict[str, Any], decision: dict[str, Any] | None) -> dict[str, Any]:
        """Raises core.errors.TicketRefusedError when refused."""


Notify = Callable[[str, dict[str, Any]], None]


def no_notify(topic: str, payload: dict[str, Any]) -> None:
    return None
