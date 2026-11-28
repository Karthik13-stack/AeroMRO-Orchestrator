"""Graph state: JSON-serialisable dicts only (checkpointable)."""
from __future__ import annotations

from typing import Any, Optional, TypedDict


class GraphState(TypedDict, total=False):
    event: dict[str, Any]
    proposal_id: str
    run_id: str
    revision: int
    notes: list[str]
    rul: dict[str, Any]
    curve: Optional[dict[str, Any]]
    rag: dict[str, Any]
    logistics: dict[str, Any]
    proposal_hash: str
    status: str
    route: str
    refusal: Optional[str]
    decision: Optional[dict[str, Any]]
    resume_payload: Any
    ticket: Optional[dict[str, Any]]
