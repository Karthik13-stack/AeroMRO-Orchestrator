"""Value objects returned by the ERP adapter."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class StockLine:
    part_number: str
    description: str
    location: str
    on_hand: int
    available: int


@dataclass(frozen=True)
class PartHold:
    hold_id: str
    part_number: str
    location: str
    qty: int
    expires_at: float


@dataclass(frozen=True)
class ToolHold:
    hold_id: str
    tool_id: str
    start: float
    end: float
    expires_at: float


@dataclass(frozen=True)
class Slot:
    slot_id: str
    bay: str
    start: float
    end: float


@dataclass(frozen=True)
class SlotHold:
    hold_id: str
    slot: Slot
    expires_at: float


@dataclass(frozen=True)
class Technician:
    tech_id: str
    name: str
    certifications: tuple[str, ...]


@dataclass(frozen=True)
class TechHold:
    hold_id: str
    tech: Technician
    start: float
    end: float
    hours: float
    expires_at: float


@dataclass
class Holds:
    parts: list[dict] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    slots: list[dict] = field(default_factory=list)
    techs: list[dict] = field(default_factory=list)
