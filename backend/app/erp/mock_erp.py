"""Mock ERP on SQLite.

``ErpBackend`` is the full system (including the credentialed confirm-and-create-ticket path).
``MockErp`` is the AGENT-FACING facade: it exposes only tentative reservations and cannot confirm
holds or create tickets (structurally tested).
"""
from __future__ import annotations

import hmac
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from sqlalchemy import Engine, and_, func, insert, select, update

from ..db.models import (ErpHangarSlot, ErpInventory, ErpTechnician, ErpTooling, HangarReservation, PartReservation,
                         TechAssignmentRow, ToolingReservation, WorkTicketRow)
from .errors import ErpPermissionError, HoldsLost
from .models import PartHold, Slot, SlotHold, StockLine, TechHold, Technician, ToolHold

ACTIVE = ("HELD", "CONFIRMED")
DAILY_LIMIT_H, WEEKLY_LIMIT_H = 12.0, 48.0

_PART, _TOOL, _SLOT, _TECH = (PartReservation.__table__, ToolingReservation.__table__,
                              HangarReservation.__table__, TechAssignmentRow.__table__)
_INV, _TOOLS, _SLOTS, _TECHS, _TICKETS = (ErpInventory.__table__, ErpTooling.__table__, ErpHangarSlot.__table__,
                                         ErpTechnician.__table__, WorkTicketRow.__table__)


def _hid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def _week(ts: float) -> tuple[int, int]:
    iso = datetime.fromtimestamp(ts, tz=timezone.utc).isocalendar()
    return iso[0], iso[1]


class ErpBackend:
    def __init__(self, engine: Engine, clock: Callable[[], float] = time.time, write_token: str = ""):
        self.engine, self.clock, self._write_token = engine, clock, write_token
        self._lock = threading.RLock()

    # ------------------------------------------------------------- internals
    def _expire(self, c) -> None:  # noqa: ANN001
        now = self.clock()
        for t in (_PART, _TOOL, _SLOT, _TECH):
            c.execute(update(t).where(t.c.status == "HELD", t.c.expires_at <= now).values(status="EXPIRED"))

    def _available(self, c, part_number: str, location: str, exclude_hold: Optional[str] = None) -> int:
        on_hand = c.execute(select(func.coalesce(func.sum(_INV.c.on_hand), 0)).where(
            _INV.c.part_number == part_number, _INV.c.location == location)).scalar_one()
        q = select(func.coalesce(func.sum(_PART.c.qty), 0)).where(
            _PART.c.part_number == part_number, _PART.c.location == location, _PART.c.status.in_(ACTIVE))
        if exclude_hold:
            q = q.where(_PART.c.hold_id != exclude_hold)
        return int(on_hand - c.execute(q).scalar_one())

    def _tool_free(self, c, tool_id: str, start: float, end: float, exclude_hold: Optional[str] = None) -> bool:
        q = select(func.count()).select_from(_TOOL).where(
            _TOOL.c.tool_id == tool_id, _TOOL.c.status.in_(ACTIVE), _TOOL.c.start < end, _TOOL.c.end > start)
        if exclude_hold:
            q = q.where(_TOOL.c.hold_id != exclude_hold)
        return c.execute(q).scalar_one() == 0

    def _slot_free(self, c, slot_id: str, exclude_hold: Optional[str] = None) -> bool:
        q = select(func.count()).select_from(_SLOT).where(_SLOT.c.slot_id == slot_id, _SLOT.c.status.in_(ACTIVE))
        if exclude_hold:
            q = q.where(_SLOT.c.hold_id != exclude_hold)
        return c.execute(q).scalar_one() == 0

    def _tech_ok(self, c, tech_id: str, start: float, end: float, hours: float,
                 exclude_hold: Optional[str] = None) -> bool:
        t = c.execute(select(_TECHS).where(_TECHS.c.tech_id == tech_id)).mappings().first()
        if t is None or t["cert_valid_until"] < end:
            return False
        q = select(_TECH).where(_TECH.c.tech_id == tech_id, _TECH.c.status.in_(ACTIVE))
        if exclude_hold:
            q = q.where(_TECH.c.hold_id != exclude_hold)
        rows = c.execute(q).mappings().all()
        if any(r["start"] < end and r["end"] > start for r in rows):
            return False
        day_h = sum(r["hours"] for r in rows if _day(r["start"]) == _day(start))
        week_h = sum(r["hours"] for r in rows if _week(r["start"]) == _week(start))
        # duty_today_h is the technician's already-rostered duty on the planning day (demo simplification)
        return (t["duty_today_h"] + day_h + hours <= DAILY_LIMIT_H + 1e-9 and
                t["duty_week_h"] + week_h + hours <= WEEKLY_LIMIT_H + 1e-9)

    # ---------------------------------------------------------- agent-facing
    def search_inventory(self, part_number: str) -> list[StockLine]:
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            rows = c.execute(select(_INV).where(_INV.c.part_number == part_number)).mappings().all()
            out = [StockLine(r["part_number"], r["description"], r["location"], r["on_hand"],
                             self._available(c, r["part_number"], r["location"])) for r in rows]
        return sorted(out, key=lambda s: (-s.available, s.location))

    def reserve_part(self, proposal_id: str, part_number: str, qty: int, ttl_s: float,
                     location: Optional[str] = None) -> Optional[PartHold]:
        if qty < 1:
            raise ValueError("qty must be >= 1")
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            q = select(_INV.c.location).where(_INV.c.part_number == part_number)
            if location:
                q = q.where(_INV.c.location == location)
            for (loc,) in c.execute(q.order_by(_INV.c.location)).all():
                if self._available(c, part_number, loc) >= qty:
                    now = self.clock()
                    hid = _hid("HP")
                    c.execute(insert(_PART).values(hold_id=hid, proposal_id=proposal_id, part_number=part_number,
                                                   location=loc, qty=qty, status="HELD", expires_at=now + ttl_s,
                                                   created_at=now))
                    return PartHold(hid, part_number, loc, qty, now + ttl_s)
        return None

    def reserve_tooling(self, proposal_id: str, tool_id: str, start: float, end: float, ttl_s: float) -> Optional[ToolHold]:
        if end <= start:
            raise ValueError("tool window end must be after start")
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            if c.execute(select(func.count()).select_from(_TOOLS).where(_TOOLS.c.tool_id == tool_id)).scalar_one() == 0:
                return None
            if not self._tool_free(c, tool_id, start, end):
                return None
            hid, exp = _hid("HT"), self.clock() + ttl_s
            c.execute(insert(_TOOL).values(hold_id=hid, proposal_id=proposal_id, tool_id=tool_id, start=start, end=end,
                                           status="HELD", expires_at=exp))
            return ToolHold(hid, tool_id, start, end, exp)

    def check_hangar_slot(self, earliest_start: float, duration_h: float) -> list[Slot]:
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            rows = c.execute(select(_SLOTS).where(_SLOTS.c.start >= earliest_start).order_by(_SLOTS.c.start, _SLOTS.c.bay)).mappings().all()
            return [Slot(r["slot_id"], r["bay"], r["start"], r["end"]) for r in rows
                    if (r["end"] - r["start"]) / 3600.0 >= duration_h and self._slot_free(c, r["slot_id"])]

    def reserve_slot(self, proposal_id: str, slot_id: str, ttl_s: float) -> Optional[SlotHold]:
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            r = c.execute(select(_SLOTS).where(_SLOTS.c.slot_id == slot_id)).mappings().first()
            if r is None or not self._slot_free(c, slot_id):
                return None
            hid, exp = _hid("HS"), self.clock() + ttl_s
            c.execute(insert(_SLOT).values(hold_id=hid, proposal_id=proposal_id, slot_id=slot_id, status="HELD", expires_at=exp))
            return SlotHold(hid, Slot(r["slot_id"], r["bay"], r["start"], r["end"]), exp)

    def roster_technicians(self, certs: list[str], start: float, end: float, hours: float) -> list[Technician]:
        want = set(certs)
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            out = []
            for r in c.execute(select(_TECHS).order_by(_TECHS.c.tech_id)).mappings().all():
                if (not want or want & set(r["certifications"])) and self._tech_ok(c, r["tech_id"], start, end, hours):
                    out.append(Technician(r["tech_id"], r["name"], tuple(r["certifications"])))
            return out

    def reserve_technician(self, proposal_id: str, tech_id: str, start: float, end: float, hours: float,
                           ttl_s: float) -> Optional[TechHold]:
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            if not self._tech_ok(c, tech_id, start, end, hours):
                return None
            r = c.execute(select(_TECHS).where(_TECHS.c.tech_id == tech_id)).mappings().one()
            hid, exp = _hid("HU"), self.clock() + ttl_s
            c.execute(insert(_TECH).values(hold_id=hid, proposal_id=proposal_id, tech_id=tech_id, start=start, end=end,
                                           hours=hours, status="HELD", expires_at=exp))
            return TechHold(hid, Technician(r["tech_id"], r["name"], tuple(r["certifications"])), start, end, hours, exp)

    def release_all(self, proposal_id: str) -> int:
        """Retire HELD and EXPIRED holds (never CONFIRMED)."""
        n = 0
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            for t in (_PART, _TOOL, _SLOT, _TECH):
                n += c.execute(update(t).where(t.c.proposal_id == proposal_id, t.c.status.in_(("HELD", "EXPIRED")))
                               .values(status="RELEASED")).rowcount
        return n

    # --------------------------------------------------------------- read-only
    def holds_for(self, proposal_id: str) -> dict[str, list[dict[str, Any]]]:
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            return {name: [dict(r) for r in c.execute(select(t).where(t.c.proposal_id == proposal_id)).mappings().all()]
                    for name, t in (("parts", _PART), ("tools", _TOOL), ("slots", _SLOT), ("techs", _TECH))}

    def stock(self, part_number: str) -> int:
        return sum(s.available for s in self.search_inventory(part_number))

    def get_ticket(self, proposal_id: str) -> Optional[dict[str, Any]]:
        with self.engine.begin() as c:
            r = c.execute(select(_TICKETS).where(_TICKETS.c.proposal_id == proposal_id)).mappings().first()
            return dict(r) if r else None

    def list_tickets(self) -> list[dict[str, Any]]:
        with self.engine.begin() as c:
            return [dict(r) for r in c.execute(select(_TICKETS).order_by(_TICKETS.c.created_at)).mappings().all()]

    def force_set_stock(self, part_number: str, location: str, on_hand: int) -> None:
        """Test/ops helper (simulates an unrelated stock withdrawal)."""
        with self._lock, self.engine.begin() as c:
            c.execute(update(_INV).where(_INV.c.part_number == part_number, _INV.c.location == location).values(on_hand=on_hand))

    # ----------------------------------------------------------- credentialed
    def confirm_holds_and_create_ticket(self, token: str, proposal_id: str, payload_hash: str, engineer_id: str,
                                        ticket_id: str, created_at: str) -> dict[str, Any]:
        """The ONLY path that creates a work ticket. All-or-nothing: HELD -> CONFIRMED; EXPIRED holds are
        re-acquired only if still free, otherwise HoldsLost is raised and nothing is written."""
        if not self._write_token or not hmac.compare_digest(token or "", self._write_token):
            raise ErpPermissionError("ERP write credential missing or invalid")
        with self._lock, self.engine.begin() as c:
            self._expire(c)
            for r in c.execute(select(_PART).where(_PART.c.proposal_id == proposal_id, _PART.c.status.in_(("HELD", "EXPIRED")))).mappings().all():
                if r["status"] == "EXPIRED" and self._available(c, r["part_number"], r["location"]) < r["qty"]:
                    raise HoldsLost(f"part {r['part_number']} hold lapsed and stock is no longer available")
                c.execute(update(_PART).where(_PART.c.hold_id == r["hold_id"]).values(status="CONFIRMED"))
            for r in c.execute(select(_TOOL).where(_TOOL.c.proposal_id == proposal_id, _TOOL.c.status.in_(("HELD", "EXPIRED")))).mappings().all():
                if r["status"] == "EXPIRED" and not self._tool_free(c, r["tool_id"], r["start"], r["end"]):
                    raise HoldsLost(f"tool {r['tool_id']} hold lapsed and the tool is booked")
                c.execute(update(_TOOL).where(_TOOL.c.hold_id == r["hold_id"]).values(status="CONFIRMED"))
            for r in c.execute(select(_SLOT).where(_SLOT.c.proposal_id == proposal_id, _SLOT.c.status.in_(("HELD", "EXPIRED")))).mappings().all():
                if r["status"] == "EXPIRED" and not self._slot_free(c, r["slot_id"]):
                    raise HoldsLost(f"hangar slot {r['slot_id']} hold lapsed and the slot is taken")
                c.execute(update(_SLOT).where(_SLOT.c.hold_id == r["hold_id"]).values(status="CONFIRMED"))
            for r in c.execute(select(_TECH).where(_TECH.c.proposal_id == proposal_id, _TECH.c.status.in_(("HELD", "EXPIRED")))).mappings().all():
                if r["status"] == "EXPIRED" and not self._tech_ok(c, r["tech_id"], r["start"], r["end"], r["hours"], exclude_hold=r["hold_id"]):
                    raise HoldsLost(f"technician {r['tech_id']} hold lapsed and is no longer available")
                c.execute(update(_TECH).where(_TECH.c.hold_id == r["hold_id"]).values(status="CONFIRMED"))
            existing = c.execute(select(_TICKETS).where(_TICKETS.c.proposal_id == proposal_id)).mappings().first()
            if existing:
                return dict(existing)
            row = dict(ticket_id=ticket_id, proposal_id=proposal_id, payload_hash=payload_hash, engineer_id=engineer_id,
                       created_at=created_at, status="OPEN")
            c.execute(insert(_TICKETS).values(**row))
            return row


class MockErp:
    """Agent-facing facade: tentative reservations only."""

    def __init__(self, backend: ErpBackend):
        self._b = backend

    def search_inventory(self, part_number: str) -> list[StockLine]:
        return self._b.search_inventory(part_number)

    def reserve_part(self, proposal_id: str, part_number: str, qty: int, ttl_s: float, location: Optional[str] = None):
        return self._b.reserve_part(proposal_id, part_number, qty, ttl_s, location)

    def reserve_tooling(self, proposal_id: str, tool_id: str, start: float, end: float, ttl_s: float):
        return self._b.reserve_tooling(proposal_id, tool_id, start, end, ttl_s)

    def check_hangar_slot(self, earliest_start: float, duration_h: float) -> list[Slot]:
        return self._b.check_hangar_slot(earliest_start, duration_h)

    def reserve_slot(self, proposal_id: str, slot_id: str, ttl_s: float):
        return self._b.reserve_slot(proposal_id, slot_id, ttl_s)

    def roster_technicians(self, certs: list[str], start: float, end: float, hours: float) -> list[Technician]:
        return self._b.roster_technicians(certs, start, end, hours)

    def reserve_technician(self, proposal_id: str, tech_id: str, start: float, end: float, hours: float, ttl_s: float):
        return self._b.reserve_technician(proposal_id, tech_id, start, end, hours, ttl_s)

    def release_all(self, proposal_id: str) -> int:
        return self._b.release_all(proposal_id)

    def holds_for(self, proposal_id: str) -> dict[str, list[dict[str, Any]]]:
        return self._b.holds_for(proposal_id)
