"""The ONLY module (with ticket_service.py) that touches the ERP write path.

Agents never import this module (enforced by AST tests). The credential is held by the TicketService.
"""
from __future__ import annotations

from typing import Any, Optional, Protocol

from ..erp.errors import ErpPermissionError
from ..erp.mock_erp import ErpBackend


class ErpWriteCredential:
    """Opaque credential. repr/str never reveal the secret."""

    def __init__(self, token: str):
        self._token = token

    @property
    def token(self) -> str:
        return self._token

    def __repr__(self) -> str:
        return "ErpWriteCredential(***)"

    __str__ = __repr__


class ErpWriter(Protocol):
    def confirm_and_create_ticket(self, credential: ErpWriteCredential, proposal_id: str, payload_hash: str,
                                  engineer_id: str, ticket_id: str, created_at: str) -> dict[str, Any]: ...
    def get_ticket(self, proposal_id: str) -> Optional[dict[str, Any]]: ...


class InMemoryErpWriter:
    """Test double with the same contract (requires the expected credential)."""

    def __init__(self, expected_token: str):
        self._expected = expected_token
        self.tickets: dict[str, dict[str, Any]] = {}

    def confirm_and_create_ticket(self, credential, proposal_id, payload_hash, engineer_id, ticket_id, created_at):
        if credential.token != self._expected:
            raise ErpPermissionError("ERP write credential missing or invalid")
        return self.tickets.setdefault(proposal_id, dict(ticket_id=ticket_id, proposal_id=proposal_id,
                                                         payload_hash=payload_hash, engineer_id=engineer_id,
                                                         created_at=created_at, status="OPEN"))

    def get_ticket(self, proposal_id):
        return self.tickets.get(proposal_id)


class SqliteErpWriter:
    """Writes through the mock ERP's credentialed path (confirm holds + create ticket in one transaction)."""

    def __init__(self, backend: ErpBackend):
        self._backend = backend

    def confirm_and_create_ticket(self, credential, proposal_id, payload_hash, engineer_id, ticket_id, created_at):
        return self._backend.confirm_holds_and_create_ticket(credential.token, proposal_id, payload_hash, engineer_id,
                                                             ticket_id, created_at)

    def get_ticket(self, proposal_id):
        return self._backend.get_ticket(proposal_id)
