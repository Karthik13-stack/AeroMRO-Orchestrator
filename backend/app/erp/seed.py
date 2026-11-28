"""Deterministic mock-ERP seed data (idempotent)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy import Engine, func, insert, select

from ..db.models import ErpHangarSlot, ErpInventory, ErpTechnician, ErpTooling

INVENTORY = [
    ("SPAR-FIT-7001", "Wing spar fitting (standard)", "CENTRAL-STORES", 1),  # the scarce contingency spare
    ("SPAR-FIT-7002", "Wing spar fitting (revised)", "CENTRAL-STORES", 2),
    ("HYD-PMP-3100", "Hydraulic pump", "CENTRAL-STORES", 2),
    ("HYD-FLT-210", "Hydraulic pressure filter", "CENTRAL-STORES", 10),
    ("HYD-FLT-210", "Hydraulic pressure filter", "LINE-STATION", 4),
    ("SEALANT-PR1422", "Structural sealant kit", "CENTRAL-STORES", 20),
    ("FAST-KIT-57", "Fastener kit ATA 57", "CENTRAL-STORES", 5),
    ("CHIP-KIT-72", "Chip detector kit", "CENTRAL-STORES", 6),
    ("GBX-ACC-900", "Accessory gearbox", "CENTRAL-STORES", 1),
]
TOOLING = [("EC-PROBE-57", "Eddy current probe ATA 57"), ("RS-57-04", "Eddy current reference standard"),
           ("JACK-WING-SET", "Wing jacking set"), ("TORQ-WRENCH-50", "Torque wrench 50 Nm"),
           ("HYD-TEST-RIG", "Hydraulic test rig"), ("BORESCOPE-A", "Borescope kit A")]
# (id, name, certs, today_h, week_h, cert expired?)
TECHS = [("T-001", "Asha Rao", ["B1.1", "NDT-EC-L2"], 0.0, 8.0, False),
         ("T-002", "Marcus Webb", ["B1.1", "B2"], 4.0, 12.0, False),
         ("T-003", "Ines Duarte", ["B1.1", "B2"], 11.0, 30.0, False),
         ("T-004", "Pavel Novak", ["B1.1"], 0.0, 4.0, True),
         ("T-005", "Grace Okoye", ["B1.1", "NDT-EC-L2"], 6.0, 50.0, False),
         ("T-006", "Lena Fischer", ["B1.1", "B2", "NDT-EC-L2"], 0.0, 16.0, False)]
SLOT_DAYS, BAYS = 15, ("BAY-1", "BAY-2")


def _ts(d: date, hour: int) -> float:
    return datetime.combine(d, time(hour), tzinfo=timezone.utc).timestamp()


def ensure_slots(engine: Engine, today: Optional[date] = None, days: int = SLOT_DAYS) -> int:
    """Insert any missing hangar slots for the next ``days`` days (06:00-22:00, 2 bays)."""
    today = today or datetime.now(timezone.utc).date()
    added = 0
    with engine.begin() as c:
        have = set(c.execute(select(ErpHangarSlot.slot_id)).scalars())
        for i in range(days):
            d = today + timedelta(days=i)
            for bay in BAYS:
                sid = f"SLOT-{d.isoformat()}-{bay}"
                if sid not in have:
                    c.execute(insert(ErpHangarSlot).values(slot_id=sid, bay=bay, start=_ts(d, 6), end=_ts(d, 22)))
                    added += 1
    return added


def seed_erp(engine: Engine, today: Optional[date] = None, now: Optional[float] = None) -> dict[str, int]:
    today = today or datetime.now(timezone.utc).date()
    now = now if now is not None else datetime.now(timezone.utc).timestamp()
    counts = {"inventory": 0, "tooling": 0, "technicians": 0, "slots": 0}
    with engine.begin() as c:
        if c.execute(select(func.count()).select_from(ErpInventory)).scalar_one() == 0:
            for pn, desc, loc, qty in INVENTORY:
                c.execute(insert(ErpInventory).values(part_number=pn, description=desc, location=loc, on_hand=qty))
                counts["inventory"] += 1
        if c.execute(select(func.count()).select_from(ErpTooling)).scalar_one() == 0:
            for tid, name in TOOLING:
                c.execute(insert(ErpTooling).values(tool_id=tid, name=name))
                counts["tooling"] += 1
        if c.execute(select(func.count()).select_from(ErpTechnician)).scalar_one() == 0:
            for tid, name, certs, today_h, week_h, expired in TECHS:
                valid = now - 86400 * 30 if expired else now + 86400 * 365
                c.execute(insert(ErpTechnician).values(tech_id=tid, name=name, certifications=certs, cert_valid_until=valid,
                                                       duty_today_h=today_h, duty_week_h=week_h))
                counts["technicians"] += 1
    counts["slots"] = ensure_slots(engine, today)
    return counts
