"""Pydantic v2 contracts for every agent output. All models forbid extra fields."""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .canonical import canonical_hash

Severity = Literal["ADVISORY", "CAUTION", "WARNING"]
SEVERITY_RANK = {"ADVISORY": 1, "CAUTION": 2, "WARNING": 3}
Decision = Literal["APPROVE", "REJECT", "REQUEST_CHANGES"]
Role = Literal["CERTIFYING_ENGINEER", "REVIEWER", "VIEWER"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnomalyEvent(Strict):
    event_id: str
    aircraft_id: str
    component_id: str
    channel: str
    phase: str
    flight_index: int = Field(ge=0)
    window_index: int = Field(ge=0)
    severity: Severity
    score: float  # CUSUM statistic that triggered the event
    z: float
    ewma: float
    observed_mean: float
    baseline_mean: float
    detected_at: str

    @property
    def window_key(self) -> str:
        return f"{self.component_id}:{self.window_index}"

    @field_validator("score", "z", "ewma", "observed_mean", "baseline_mean")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("must be finite")
        return v


class RULEstimate(Strict):
    component_id: str
    p50_cycles: float = Field(ge=0)
    p05_cycles: float = Field(ge=0)
    damage_index: float = Field(ge=0)
    model_version: str
    ood_flag: bool
    conservative_recommendation: Optional[str] = None
    ood_reasons: list[str] = Field(default_factory=list)
    cycles_now: float = 0.0
    crack_mm_now: Optional[float] = None

    @model_validator(mode="after")
    def _check(self) -> "RULEstimate":
        for n in ("p50_cycles", "p05_cycles", "damage_index"):
            if not math.isfinite(getattr(self, n)):
                raise ValueError(f"{n} must be finite")
        if self.p05_cycles > self.p50_cycles + 1e-9:
            raise ValueError("p05 (conservative bound) must be <= p50")
        if self.ood_flag and not self.conservative_recommendation:
            raise ValueError("OOD estimates require a conservative_recommendation")
        return self


class FatigueCurve(Strict):
    component_id: str
    cycles: list[float]
    damage_p50: list[float]
    damage_lo: list[float]  # 5th percentile of damage
    damage_hi: list[float]  # 95th percentile of damage
    threshold: float = 1.0
    current_cycle: float
    reconstructed_until: float  # cycles <= this value are a reconstruction, not measurements
    fallback: bool = False

    @model_validator(mode="after")
    def _lens(self) -> "FatigueCurve":
        n = len(self.cycles)
        if not (n == len(self.damage_p50) == len(self.damage_lo) == len(self.damage_hi)):
            raise ValueError("curve arrays must have equal length")
        return self


class Citation(Strict):
    doc_id: str
    revision: str
    chunk_id: str = Field(min_length=1)
    title: str = ""
    text: str


class ApplicabilityCheck(Strict):
    msn_ok: bool
    part_number_ok: bool
    mod_status_ok: bool
    passed: bool
    details: str = ""


class MandatoryTask(Strict):
    task_id: str
    doc_id: str
    kind: Literal["AD", "MPD", "AMM"]
    title: str
    description: str
    interval_cycles: Optional[int] = None
    citations: list[Citation] = Field(min_length=1)
    applicability: ApplicabilityCheck

    @field_validator("citations")
    @classmethod
    def _cite_ids(cls, v: list[Citation]) -> list[Citation]:
        if not any(c.chunk_id and c.revision for c in v):
            raise ValueError("a task needs at least one citation with chunk id and revision")
        return v

    @model_validator(mode="after")
    def _applicable(self) -> "MandatoryTask":
        if not self.applicability.passed:
            raise ValueError("task failed its applicability check (MSN / part number / mod status)")
        return self


class PartLine(Strict):
    part_number: str
    description: str = ""
    qty: int = Field(ge=1)
    location: str = ""
    hold_id: Optional[str] = None
    contingent: bool = False


class ToolLine(Strict):
    tool_id: str
    name: str = ""
    start: str
    end: str
    hold_id: Optional[str] = None


class TechAssignment(Strict):
    tech_id: str
    name: str = ""
    certifications: list[str] = Field(default_factory=list)
    start: str
    end: str
    hours: float = Field(gt=0)
    hold_id: Optional[str] = None


class HangarSlot(Strict):
    bay: str
    start: str
    end: str
    hold_id: Optional[str] = None


class WorkPackageProposal(Strict):
    proposal_id: str
    window_key: str
    component_id: str
    aircraft_id: str
    severity: Severity
    status: Literal["DRAFT"] = "DRAFT"
    revision: int = Field(default=1, ge=1)
    created_at: str
    anomaly: AnomalyEvent
    rul: RULEstimate
    tasks: list[MandatoryTask]
    parts: list[PartLine] = Field(default_factory=list)
    tools: list[ToolLine] = Field(default_factory=list)
    technicians: list[TechAssignment] = Field(default_factory=list)
    slot: Optional[HangarSlot] = None
    safety_clearances: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)
    rationale: str = ""
    evidence_digest: str = ""

    def compute_hash(self) -> str:
        """SHA-256 of the canonical JSON of the exact proposal."""
        return canonical_hash(self.model_dump(mode="json"))


class SignedDecision(Strict):
    proposal_id: str
    engineer_id: str
    decision: Decision
    payload_hash: str
    signature: str  # base64 IEEE-P1363 r||s
    notes: str = ""
    signed_at: str = ""


class WorkTicket(Strict):
    ticket_id: str
    proposal_id: str
    payload_hash: str
    engineer_id: str
    created_at: str
    status: str = "OPEN"


class Engineer(Strict):
    engineer_id: str
    name: str
    role: Role
    license_expires: date
    public_key: str = ""  # SPKI DER, base64
    key_expires: Optional[date] = None
    key_revoked: bool = False


class RAGPlan(Strict):
    queries: list[str] = Field(min_length=1, max_length=6)

    @field_validator("queries")
    @classmethod
    def _qlen(cls, v: list[str]) -> list[str]:
        if any(len(q.strip()) < 3 for q in v):
            raise ValueError("each query needs >= 3 characters")
        return v


class LogisticsNarrative(Strict):
    rationale: str = Field(min_length=20)


def utcnow_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
