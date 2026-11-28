"""SQLAlchemy 2 table definitions.

Two metadata collections:
  * ``Base``     - the application schema (18 tables)
  * ``ErpBase``  - the mock enterprise system (9 tables). In production this is
                   the customer's ERP, reachable only through the credentialed writer.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ErpBase(DeclarativeBase):
    pass


# ---------------------------------------------------------------- application
class Telemetry(Base):
    __tablename__ = "telemetry"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    aircraft_id: Mapped[str] = mapped_column(String(32), index=True)
    component_id: Mapped[str] = mapped_column(String(80))
    channel: Mapped[str] = mapped_column(String(32))
    phase: Mapped[str] = mapped_column(String(16))
    flight_index: Mapped[int] = mapped_column(Integer)
    window_index: Mapped[int] = mapped_column(Integer)
    mean: Mapped[float] = mapped_column(Float)
    std: Mapped[float] = mapped_column(Float)
    n_good: Mapped[int] = mapped_column(Integer)
    ts: Mapped[str] = mapped_column(String(32))


class AnomalyEventRow(Base):
    __tablename__ = "anomaly_events"
    event_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    aircraft_id: Mapped[str] = mapped_column(String(32), index=True)
    component_id: Mapped[str] = mapped_column(String(80), index=True)
    window_key: Mapped[str] = mapped_column(String(100), index=True)
    severity: Mapped[str] = mapped_column(String(16))
    payload: Mapped[Any] = mapped_column(JSON)
    detected_at: Mapped[str] = mapped_column(String(32))


class Aircraft(Base):
    __tablename__ = "aircraft"
    aircraft_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    msn: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(40))
    mods: Mapped[Any] = mapped_column(JSON, default=list)
    flight_hours: Mapped[float] = mapped_column(Float, default=0)
    cycles: Mapped[int] = mapped_column(Integer, default=0)


class Component(Base):
    __tablename__ = "components"
    component_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    aircraft_id: Mapped[str] = mapped_column(ForeignKey("aircraft.aircraft_id"), index=True)
    component_type: Mapped[str] = mapped_column(String(40))
    part_number: Mapped[str] = mapped_column(String(40))
    ata: Mapped[str] = mapped_column(String(16))
    cycles_base: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(String(120), default="")


class TwinRun(Base):
    __tablename__ = "twin_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    component_id: Mapped[str] = mapped_column(String(80))
    model_version: Mapped[str] = mapped_column(String(80))
    rul: Mapped[Any] = mapped_column(JSON)
    curve: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String(32))


class RegDocument(Base):
    __tablename__ = "reg_documents"
    doc_key: Mapped[str] = mapped_column(String(60), primary_key=True)  # "<doc_id>@<rev>"
    doc_id: Mapped[str] = mapped_column(String(40), index=True)
    revision: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(8))
    superseded_by: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    effectivity: Mapped[Any] = mapped_column(JSON)


class DocChunk(Base):
    __tablename__ = "doc_chunks"
    chunk_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    doc_key: Mapped[str] = mapped_column(ForeignKey("reg_documents.doc_key"), index=True)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)


class MandatoryTaskRow(Base):
    __tablename__ = "mandatory_tasks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    task_id: Mapped[str] = mapped_column(String(80))
    doc_id: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(160))
    payload: Mapped[Any] = mapped_column(JSON)


class TaskCitationRow(Base):
    __tablename__ = "task_citations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mandatory_task_id: Mapped[int] = mapped_column(ForeignKey("mandatory_tasks.id"), index=True)
    chunk_id: Mapped[str] = mapped_column(String(80))
    doc_id: Mapped[str] = mapped_column(String(40))
    revision: Mapped[str] = mapped_column(String(8))


class WorkProposalRow(Base):
    __tablename__ = "work_proposals"
    proposal_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    window_key: Mapped[str] = mapped_column(String(100), index=True)
    component_id: Mapped[str] = mapped_column(String(80), index=True)
    aircraft_id: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(20), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    payload: Mapped[Any] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[Any] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[str] = mapped_column(String(32))


class HitlReview(Base):
    __tablename__ = "hitl_reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    engineer_id: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(20))
    payload_hash: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(32))


class SignatureRow(Base):
    __tablename__ = "signatures"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    engineer_id: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(20))
    payload_hash: Mapped[str] = mapped_column(String(64))
    signature: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(String(32))


class AgentRun(Base):
    __tablename__ = "agent_runs"
    run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[str] = mapped_column(String(32))
    finished_at: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)


class AgentStep(Base):
    """Append-only, hash-chained audit log."""
    __tablename__ = "agent_steps"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    run_id: Mapped[str] = mapped_column(String(120), index=True)
    ts: Mapped[str] = mapped_column(String(40))
    agent: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(40))
    data: Mapped[Any] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64))
    step_hash: Mapped[str] = mapped_column(String(64))


class KpiSnapshot(Base):
    __tablename__ = "kpi_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String(32))
    values: Mapped[Any] = mapped_column(JSON)


class FleetCostParam(Base):
    __tablename__ = "fleet_cost_params"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(24), default="")
    description: Mapped[str] = mapped_column(String(200), default="")


class EngineerRow(Base):
    __tablename__ = "engineers"
    engineer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(24))
    license_expires: Mapped[str] = mapped_column(String(10))
    public_key: Mapped[str] = mapped_column(Text, default="")
    key_expires: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    key_revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class EvidenceView(Base):
    __tablename__ = "evidence_views"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    engineer_id: Mapped[str] = mapped_column(String(32))
    panel: Mapped[str] = mapped_column(String(24))
    payload_hash: Mapped[str] = mapped_column(String(64))
    viewed_at: Mapped[str] = mapped_column(String(32))
    __table_args__ = (UniqueConstraint("proposal_id", "engineer_id", "panel", "payload_hash"),)


# ------------------------------------------------------------------ mock ERP
class ErpInventory(ErpBase):
    __tablename__ = "erp_inventory"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    part_number: Mapped[str] = mapped_column(String(40), index=True)
    description: Mapped[str] = mapped_column(String(120), default="")
    location: Mapped[str] = mapped_column(String(40))
    on_hand: Mapped[int] = mapped_column(Integer)


class PartReservation(ErpBase):
    __tablename__ = "part_reservations"
    hold_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    part_number: Mapped[str] = mapped_column(String(40))
    location: Mapped[str] = mapped_column(String(40))
    qty: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))  # HELD CONFIRMED RELEASED EXPIRED
    expires_at: Mapped[float] = mapped_column(Float)
    created_at: Mapped[float] = mapped_column(Float)


class ErpTooling(ErpBase):
    __tablename__ = "erp_tooling"
    tool_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))


class ToolingReservation(ErpBase):
    __tablename__ = "tooling_reservations"
    hold_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    tool_id: Mapped[str] = mapped_column(ForeignKey("erp_tooling.tool_id"))
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[float] = mapped_column(Float)


class ErpHangarSlot(ErpBase):
    __tablename__ = "erp_hangar_slots"
    slot_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    bay: Mapped[str] = mapped_column(String(16))
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)


class HangarReservation(ErpBase):
    __tablename__ = "hangar_reservations"
    hold_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    slot_id: Mapped[str] = mapped_column(ForeignKey("erp_hangar_slots.slot_id"))
    status: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[float] = mapped_column(Float)


class ErpTechnician(ErpBase):
    __tablename__ = "erp_technicians"
    tech_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    certifications: Mapped[Any] = mapped_column(JSON)
    cert_valid_until: Mapped[float] = mapped_column(Float)
    duty_today_h: Mapped[float] = mapped_column(Float, default=0)
    duty_week_h: Mapped[float] = mapped_column(Float, default=0)


class TechAssignmentRow(ErpBase):
    __tablename__ = "tech_assignments"
    hold_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(100), index=True)
    tech_id: Mapped[str] = mapped_column(ForeignKey("erp_technicians.tech_id"))
    start: Mapped[float] = mapped_column(Float)
    end: Mapped[float] = mapped_column(Float)
    hours: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[float] = mapped_column(Float)


class WorkTicketRow(ErpBase):
    __tablename__ = "work_tickets"
    ticket_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(String(100), unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    engineer_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(12), default="OPEN")


Index("ix_telemetry_key", Telemetry.component_id, Telemetry.window_index)
