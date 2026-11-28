"""TicketService: a non-agent component, the only holder of the ERP write credential.

It creates a work ticket only after verifying a valid cryptographic signature over the SHA-256 of the
canonical JSON of the exact proposal, re-verified here independently of the human gate.
"""
from __future__ import annotations

import uuid
from typing import Any, Callable, Optional

from pydantic import ValidationError

from ..core.audit import AuditLog
from ..core.errors import SignatureRejected, TicketRefusedError
from ..core.schemas import Engineer, SignedDecision, WorkPackageProposal, WorkTicket, utcnow_iso
from ..erp.errors import HoldsLost
from .erp_write import ErpWriteCredential, ErpWriter


class TicketRefused(TicketRefusedError):
    pass


class TicketService:
    def __init__(self, writer: ErpWriter, credential: ErpWriteCredential,
                 load_engineer: Callable[[str], Optional[Engineer]], audit: AuditLog):
        self._writer, self._credential, self._load_engineer, self._audit = writer, credential, load_engineer, audit

    def _refuse(self, pid: str, code: str, detail: str) -> TicketRefused:
        self._audit.append(pid, "ticket_service", "ticket_refused", {"code": code, "detail": detail})
        return TicketRefused(code, detail)

    def create_ticket(self, proposal: WorkPackageProposal | dict[str, Any],
                      decision: SignedDecision | dict[str, Any] | None) -> dict[str, Any]:
        from ..core.signing import verify_signed_decision  # local import keeps module graph explicit

        try:
            prop = proposal if isinstance(proposal, WorkPackageProposal) else WorkPackageProposal.model_validate(proposal)
        except ValidationError as exc:
            raise TicketRefused("INVALID_PROPOSAL", str(exc)[:200]) from exc
        pid = prop.proposal_id
        if decision is None:
            raise self._refuse(pid, "NO_SIGNATURE", "a signed decision is required to create a ticket")
        try:
            dec = decision if isinstance(decision, SignedDecision) else SignedDecision.model_validate(decision)
        except ValidationError as exc:
            raise self._refuse(pid, "NO_SIGNATURE", "malformed signed decision") from exc
        if not dec.signature:
            raise self._refuse(pid, "NO_SIGNATURE", "decision carries no signature")
        if dec.decision != "APPROVE":
            raise self._refuse(pid, "NOT_APPROVED", f"decision is {dec.decision}, only APPROVE creates a ticket")
        try:
            verify_signed_decision(self._load_engineer(dec.engineer_id), dec, prop)
        except SignatureRejected as exc:
            raise self._refuse(pid, exc.code, exc.detail) from exc
        existing = self._writer.get_ticket(pid)
        if existing:
            return existing
        ticket_id = f"WT-{uuid.uuid4().hex[:10].upper()}"
        try:
            row = self._writer.confirm_and_create_ticket(self._credential, pid, prop.compute_hash(), dec.engineer_id,
                                                         ticket_id, utcnow_iso())
        except HoldsLost as exc:
            raise self._refuse(pid, "HOLDS_LOST", exc.detail) from exc
        t = WorkTicket(ticket_id=row["ticket_id"], proposal_id=pid, payload_hash=row["payload_hash"],
                       engineer_id=row["engineer_id"], created_at=row["created_at"], status=row.get("status", "OPEN"))
        self._audit.append(pid, "ticket_service", "ticket_created", {"ticket_id": t.ticket_id, "payload_hash": t.payload_hash,
                                                                      "engineer_id": t.engineer_id})
        return t.model_dump(mode="json")
