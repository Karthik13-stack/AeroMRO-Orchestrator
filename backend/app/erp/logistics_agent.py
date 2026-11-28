"""MRO Operations & Logistics agent: drafts parts / tooling / technicians / slot as TENTATIVE holds.

Nothing here confirms anything: holds expire (TTL) or are released on rejection. Unmet needs become
``open_issues`` and are never hidden. The narrative is a validated LLM call; all quantities come from
the ERP.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..core.llm import LLM
from ..core.runctx import record_step
from ..core.schemas import (HangarSlot, LogisticsNarrative, MandatoryTask, PartLine, RULEstimate, TechAssignment,
                            ToolLine)
from ..core.validation import validate_with_retry
from .adapter import ErpAdapter

AGENT = "logistics"
RESOURCES = json.loads((Path(__file__).parent / "task_resources.json").read_text(encoding="utf-8"))
MIN_LEAD_S = 24 * 3600
CYCLES_PER_DAY = 4.0
DEFAULT_HOURS = 4.0
GENERAL_SAFETY = ["Aircraft positioned in hangar and chocked", "Work package signed off by a certifying engineer before release"]


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class LogisticsResult:
    parts: list[PartLine] = field(default_factory=list)
    tools: list[ToolLine] = field(default_factory=list)
    technicians: list[TechAssignment] = field(default_factory=list)
    slot: HangarSlot | None = None
    safety: list[str] = field(default_factory=list)
    open_issues: list[str] = field(default_factory=list)
    rationale: str = ""
    duration_h: float = 0.0


class LogisticsAgent:
    def __init__(self, erp: ErpAdapter, llm: LLM, clock: Callable[[], float], ttl_s: float = 4 * 3600,
                 cycles_per_day: float = CYCLES_PER_DAY, max_attempts: int = 3):
        self.erp, self.llm, self.clock = erp, llm, clock
        self.ttl_s, self.cpd, self.max_attempts = ttl_s, cycles_per_day, max_attempts

    def run(self, proposal_id: str, tasks: list[MandatoryTask], rul: RULEstimate, component_pn: str) -> LogisticsResult:
        self.erp.release_all(proposal_id)  # a re-draft starts clean
        try:
            return self._run(proposal_id, tasks, rul, component_pn)
        except BaseException:
            released = self.erp.release_all(proposal_id)
            record_step(AGENT, "holds_released_on_failure", {"released": released})
            raise

    def _run(self, pid: str, tasks: list[MandatoryTask], rul: RULEstimate, pn: str) -> LogisticsResult:
        res = LogisticsResult()
        now = self.clock()
        entries = [(t, RESOURCES[t.doc_id]) for t in tasks if t.doc_id in RESOURCES]
        for t in tasks:
            if t.doc_id not in RESOURCES:
                record_step(AGENT, "resource_catalogue", {"task": t.doc_id, "result": "no resource entry (performed under AMM tasks)"})
        hours = sum(e["hours"] for _, e in entries)
        if hours <= 0:
            hours = DEFAULT_HOURS
            res.open_issues.append("No resource catalogue entry for the applicable tasks; a default duration of "
                                   f"{DEFAULT_HOURS:.0f} h was assumed - planner must confirm.")
        res.duration_h = hours

        # ---- hangar slot: earliest >= now + 24h
        slots = self.erp.check_hangar_slot(now + MIN_LEAD_S, hours)
        record_step(AGENT, "tool_call", {"tool": "check_hangar_slot", "earliest": iso(now + MIN_LEAD_S), "hours": hours, "found": len(slots)})
        start = now + MIN_LEAD_S
        if slots:
            sh = self.erp.reserve_slot(pid, slots[0].slot_id, self.ttl_s)
            record_step(AGENT, "tool_call", {"tool": "reserve_slot", "slot": slots[0].slot_id, "ok": sh is not None})
            if sh:
                start = sh.slot.start
                res.slot = HangarSlot(bay=sh.slot.bay, start=iso(sh.slot.start), end=iso(sh.slot.end), hold_id=sh.hold_id)
                deadline = now + (rul.p05_cycles / self.cpd) * 86400.0
                if sh.slot.start > deadline:
                    res.open_issues.append(f"Earliest hangar slot ({iso(sh.slot.start)}) is later than the conservative "
                                           f"deadline ({iso(deadline)}, p05 = {rul.p05_cycles:.0f} cycles).")
        if res.slot is None:
            res.open_issues.append("No hangar slot available for the required duration in the planning horizon.")
        end = start + hours * 3600.0

        # ---- parts
        for _, e in entries:
            for p in e["parts"]:
                part_no = pn if p["part_number"] == "{component_pn}" else p["part_number"]
                stock = self.erp.search_inventory(part_no)
                record_step(AGENT, "tool_call", {"tool": "search_inventory", "part": part_no, "available": sum(s.available for s in stock)})
                hold = self.erp.reserve_part(pid, part_no, p["qty"], self.ttl_s)
                record_step(AGENT, "tool_call", {"tool": "reserve_part", "part": part_no, "ok": hold is not None})
                if hold:
                    res.parts.append(PartLine(part_number=part_no, description=p["description"], qty=p["qty"],
                                              location=hold.location, hold_id=hold.hold_id, contingent=p["contingent"]))
                else:
                    kind = "Contingency spare" if p["contingent"] else "Part"
                    res.open_issues.append(f"{kind} {part_no} is not available in stock (no hold placed).")

        # ---- tooling
        seen: set[str] = set()
        for _, e in entries:
            for tool in e["tools"]:
                if tool in seen:
                    continue
                seen.add(tool)
                th = self.erp.reserve_tooling(pid, tool, start, end, self.ttl_s)
                record_step(AGENT, "tool_call", {"tool": "reserve_tooling", "tool_id": tool, "ok": th is not None})
                if th:
                    res.tools.append(ToolLine(tool_id=tool, name=tool, start=iso(start), end=iso(end), hold_id=th.hold_id))
                else:
                    res.open_issues.append(f"Tooling {tool} is not available for the slot window.")

        # ---- technicians: greedy minimum cover of required certifications
        needed: set[str] = {c for _, e in entries for c in e["certifications"]}
        candidates = self.erp.roster_technicians(sorted(needed), start, end, hours)
        record_step(AGENT, "tool_call", {"tool": "roster_technicians", "needs": sorted(needed), "candidates": [t.tech_id for t in candidates]})
        uncovered = set(needed)
        while uncovered:
            best = min(candidates, key=lambda t: (-len(uncovered & set(t.certifications)), len(t.certifications), t.tech_id),
                       default=None)
            if best is None or not (uncovered & set(best.certifications)):
                break
            hold = self.erp.reserve_technician(pid, best.tech_id, start, end, hours, self.ttl_s)
            record_step(AGENT, "tool_call", {"tool": "reserve_technician", "tech": best.tech_id, "ok": hold is not None})
            candidates = [t for t in candidates if t.tech_id != best.tech_id]
            if hold is None:
                continue
            res.technicians.append(TechAssignment(tech_id=best.tech_id, name=best.name, certifications=list(best.certifications),
                                                  start=iso(start), end=iso(end), hours=hours, hold_id=hold.hold_id))
            uncovered -= set(best.certifications)
        if uncovered:
            res.open_issues.append(f"No available technician holds certification(s): {', '.join(sorted(uncovered))}.")

        # ---- safety clearances
        safety: list[str] = []
        for _, e in entries:
            for s in e["safety"]:
                if s not in safety:
                    safety.append(s)
        res.safety = safety + [s for s in GENERAL_SAFETY if s not in safety]

        payload: dict[str, Any] = {"slot": res.slot.start if res.slot else "none", "n_tech": len(res.technicians),
                                   "n_parts": len(res.parts), "n_tools": len(res.tools)}
        res.rationale = validate_with_retry(
            LogisticsNarrative, lambda a, err: self.llm.complete_json("logistics_narrative", payload, LogisticsNarrative.model_json_schema()),
            task="logistics_narrative", agent=AGENT, max_attempts=self.max_attempts).rationale
        record_step(AGENT, "logistics_summary", {"open_issues": len(res.open_issues), "holds_ttl_s": self.ttl_s})
        return res
