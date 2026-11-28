"""LangGraph orchestration: ingest -> twin -> compliance -> logistics -> compile -> gate(interrupt) -> decision.

One thread per proposal (thread_id = proposal id), SqliteSaver checkpointer, native interrupt() for HITL.
The decision step is deterministic code, NOT an agent. The graph receives a TicketPort by injection and never
imports the ticket service or ERP write path.
"""
from __future__ import annotations

import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import ValidationError

from ..core.audit import AuditLog
from ..core.errors import EscalationRequired, SignatureRejected, TicketRefusedError
from ..core.runctx import record_step, run_context
from ..core.schemas import (SEVERITY_RANK, AnomalyEvent, HangarSlot, MandatoryTask, PartLine, RULEstimate, SignedDecision,
                            TechAssignment, ToolLine, WorkPackageProposal)
from ..core.signing import verify_signed_decision
from ..erp.logistics_agent import LogisticsAgent
from ..rag.agent import ComplianceAgent, ComponentContext
from ..services import fleet
from ..services.stores import Stores
from ..twin.ensemble import TwinModel, policy_rul
from .evidence import PANELS, build_panels, evidence_digest
from .ports import Notify, TicketPort, no_notify
from .state import GraphState

OPEN = "PENDING_REVIEW"


@dataclass
class Deps:
    audit: AuditLog
    stores: Stores
    twin: TwinModel
    compliance: ComplianceAgent
    logistics: LogisticsAgent
    release_holds: Callable[[str], int]
    ticket_port: TicketPort
    clock: Callable[[], float]
    notify: Notify = no_notify
    max_revisions: int = 3
    refine: bool = True
    hold_ttl_s: float = 4 * 3600
    extra: dict[str, Any] = field(default_factory=dict)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_code(msg: str, code: str) -> str:
    """'CODE: detail' without repeating the code when detail already starts with it."""
    return msg if msg.startswith(code + ":") else f"{code}: {msg}"


class Orchestrator:
    def __init__(self, deps: Deps, checkpoint_path: str | Path):
        self.d = deps
        Path(checkpoint_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(checkpoint_path), check_same_thread=False)
        self._saver = SqliteSaver(self._conn)
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._guard = threading.Lock()
        self.graph = self._build()

    # ------------------------------------------------------------------ build
    def _build(self):
        g = StateGraph(GraphState)
        for name, fn in (("ingest", self._ingest), ("twin", self._twin), ("compliance", self._compliance),
                         ("logistics", self._logistics), ("compile", self._compile), ("gate", self._gate),
                         ("process_decision", self._process_decision), ("issue_ticket", self._issue_ticket),
                         ("reject", self._reject), ("redraft", self._redraft)):
            g.add_node(name, fn)
        go_or_end = lambda s: "go" if s.get("route") == "go" else "end"  # noqa: E731
        g.add_edge(START, "ingest")
        g.add_conditional_edges("ingest", go_or_end, {"go": "twin", "end": END})
        g.add_edge("twin", "compliance")
        g.add_conditional_edges("compliance", go_or_end, {"go": "logistics", "end": END})
        g.add_conditional_edges("logistics", go_or_end, {"go": "compile", "end": END})
        g.add_edge("compile", "gate")
        g.add_edge("gate", "process_decision")
        g.add_conditional_edges("process_decision", lambda s: s["route"], {
            "issue_ticket": "issue_ticket", "reject": "reject", "redraft": "redraft", "gate": "gate", "end": END})
        g.add_conditional_edges("issue_ticket", lambda s: s["route"], {"gate": "gate", "end": END})
        g.add_edge("reject", END)
        g.add_conditional_edges("redraft", go_or_end, {"go": "logistics", "end": END})
        return g.compile(checkpointer=self._saver)

    # ------------------------------------------------------------------ nodes
    def _ctx(self, state: GraphState):
        return run_context(state["run_id"], self.d.audit)

    def _ingest(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            ev = AnomalyEvent.model_validate(state["event"])
            record_step("ingest", "anomaly_received", {"event_id": ev.event_id, "severity": ev.severity, "window_key": ev.window_key})
            old = self.d.stores.open_for_component(ev.component_id)
            if old is not None:
                if SEVERITY_RANK[ev.severity] <= SEVERITY_RANK[old["severity"]]:
                    record_step("ingest", "suppressed", {"open_proposal": old["proposal_id"], "reason": "open proposal at same or higher severity"})
                    return {"route": "end", "status": "SUPPRESSED"}
                self.d.release_holds(old["proposal_id"])
                self.d.stores.set_status(old["proposal_id"], "SUPERSEDED")
                record_step("ingest", "superseded", {"old": old["proposal_id"], "new_severity": ev.severity})
                self.d.notify("proposal.updates", {"proposal_id": old["proposal_id"], "status": "SUPERSEDED",
                                                   "component_id": ev.component_id})
            return {"route": "go", "revision": 1, "notes": [], "refusal": None}

    def _twin(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            ev = AnomalyEvent.model_validate(state["event"])
            info = fleet.component_info(ev.component_id)
            if info.component_type not in fleet.MODELLED:
                rul, curve = policy_rul(ev.component_id), None
                record_step("twin", "policy_rul", {"component": ev.component_id, "reason": "no physics model", "cycles": rul.p05_cycles})
            else:
                ratio = ev.observed_mean / ev.baseline_mean if ev.baseline_mean else 1.0
                res = self.d.twin.estimate(ev.component_id, a_init_mm=fleet.A_INIT_MM, cycles_now=float(info.cycles_base),
                                           strain_ratio=ratio, seed=ev.window_index, refine=self.d.refine)
                rul, curve = res.rul, res.curve
                record_step("twin", "rul_estimate", {"p50": round(rul.p50_cycles), "p05": round(rul.p05_cycles), "ood": rul.ood_flag,
                                                     "model": rul.model_version, "strain_ratio": round(ratio, 4),
                                                     "reasons": rul.ood_reasons})
            return {"rul": rul.model_dump(mode="json"), "curve": curve.model_dump(mode="json") if curve else None}

    def _compliance(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            ev = AnomalyEvent.model_validate(state["event"])
            info = fleet.component_info(ev.component_id)
            ctx = ComponentContext(ev.component_id, info.component_type, info.label, info.part_number, info.msn, list(info.mods))
            try:
                res = self.d.compliance.run(ctx)
            except EscalationRequired as exc:
                return self._escalate(state, f"compliance: {exc}")
            if res.status != "OK":
                return self._escalate(state, "no applicable mandatory task for this component and aircraft")
            return {"rag": {"tasks": [t.model_dump(mode="json") for t in res.tasks], "set_aside": res.set_aside, "queries": res.queries},
                    "route": "go"}

    def _logistics(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            ev = AnomalyEvent.model_validate(state["event"])
            info = fleet.component_info(ev.component_id)
            tasks = [MandatoryTask.model_validate(t) for t in state["rag"]["tasks"]]
            rul = RULEstimate.model_validate(state["rul"])
            try:
                r = self.d.logistics.run(state["proposal_id"], tasks, rul, info.part_number)
            except EscalationRequired as exc:
                return self._escalate(state, f"logistics: {exc}")
            lg = {"parts": [p.model_dump(mode="json") for p in r.parts], "tools": [t.model_dump(mode="json") for t in r.tools],
                  "technicians": [t.model_dump(mode="json") for t in r.technicians],
                  "slot": r.slot.model_dump(mode="json") if r.slot else None, "safety": r.safety,
                  "open_issues": r.open_issues, "rationale": r.rationale, "duration_h": r.duration_h,
                  "hold_ttl_s": self.d.hold_ttl_s}
            return {"logistics": lg, "route": "go"}

    def _escalate(self, state: GraphState, reason: str) -> dict[str, Any]:
        self.d.release_holds(state["proposal_id"])
        record_step("orchestrator", "escalated", {"reason": reason})
        return {"route": "end", "status": "ESCALATED", "refusal": reason}

    def _compile(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            ev = AnomalyEvent.model_validate(state["event"])
            lg = state["logistics"]
            steps = self.d.audit.steps(run_id=state["run_id"])
            panels, head = build_panels(ev.model_dump(mode="json"), state["rul"], state.get("curve"), state["rag"], lg,
                                        [{"seq": s["seq"], "ts": s["ts"], "agent": s["agent"], "kind": s["kind"],
                                          "data": s["data"], "step_hash": s["step_hash"]} for s in steps])
            digest = evidence_digest(panels, head)
            notes = state.get("notes") or []
            prop = WorkPackageProposal(
                proposal_id=state["proposal_id"], window_key=ev.window_key, component_id=ev.component_id,
                aircraft_id=ev.aircraft_id, severity=ev.severity, revision=state.get("revision", 1),
                created_at=_iso(self.d.clock()), anomaly=ev, rul=RULEstimate.model_validate(state["rul"]),
                tasks=[MandatoryTask.model_validate(t) for t in state["rag"]["tasks"]],
                parts=[PartLine.model_validate(p) for p in lg["parts"]], tools=[ToolLine.model_validate(t) for t in lg["tools"]],
                technicians=[TechAssignment.model_validate(t) for t in lg["technicians"]],
                slot=HangarSlot.model_validate(lg["slot"]) if lg["slot"] else None, safety_clearances=lg["safety"],
                open_issues=list(lg["open_issues"]) + list(notes), rationale=lg["rationale"], evidence_digest=digest)
            h = self.d.stores.save_proposal(prop, panels, OPEN)
            if state.get("revision", 1) == 1:
                self.d.stores.save_twin_run(prop.proposal_id, ev.component_id, state["rul"], state.get("curve"))
            record_step("compiler", "proposal_compiled", {"proposal_hash": h, "revision": prop.revision, "evidence_digest": digest})
            self.d.notify("proposal.updates", {"proposal_id": prop.proposal_id, "status": OPEN, "severity": prop.severity,
                                               "component_id": prop.component_id, "aircraft_id": prop.aircraft_id,
                                               "revision": prop.revision, "payload_hash": h})
            return {"proposal_hash": h, "status": OPEN, "route": "go"}

    def _gate(self, state: GraphState) -> dict[str, Any]:
        value = interrupt({"proposal_id": state["proposal_id"], "payload_hash": state.get("proposal_hash"),
                           "revision": state.get("revision", 1), "refusal": state.get("refusal")})
        # the orchestrator wraps every payload in {"decision": ...}: LangGraph treats resume=None as "no resume"
        return {"resume_payload": value.get("decision") if isinstance(value, dict) else value}

    def _refuse(self, state: GraphState, code: str, detail: str) -> dict[str, Any]:
        msg = _clean_code(detail, code) if detail else code
        record_step("gate", "gate_refused", {"code": code, "detail": detail})
        return {"route": "gate", "refusal": msg}

    def _process_decision(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            pid = state["proposal_id"]
            row = self.d.stores.get_proposal_row(pid)
            if row is None or row["status"] != OPEN:
                record_step("gate", "gate_closed", {"status": row["status"] if row else None})
                return {"route": "end", "status": row["status"] if row else "UNKNOWN", "refusal": None}
            stored = WorkPackageProposal.model_validate(row["payload"])  # the STORED proposal is authoritative
            payload = state.get("resume_payload")
            try:
                dec = SignedDecision.model_validate(payload)
            except (ValidationError, TypeError, ValueError) as exc:
                return self._refuse(state, "MALFORMED_DECISION", str(exc).replace("\n", " ")[:200])
            try:
                verify_signed_decision(self.d.stores.get_engineer(dec.engineer_id), dec, stored)
            except SignatureRejected as exc:
                return self._refuse(state, exc.code, exc.detail)
            viewed = self.d.stores.viewed_panels(pid, dec.engineer_id, stored.compute_hash())
            missing = [p for p in PANELS if p not in viewed]
            if missing:
                return self._refuse(state, "EVIDENCE_NOT_VIEWED", f"evidence panels not yet viewed by {dec.engineer_id}: {', '.join(missing)}")
            self.d.stores.record_review(pid, dec.engineer_id, dec.decision, dec.payload_hash, dec.notes, dec.signature)
            record_step("gate", "decision_accepted", {"decision": dec.decision, "engineer": dec.engineer_id, "payload_hash": dec.payload_hash})
            route = {"APPROVE": "issue_ticket", "REJECT": "reject", "REQUEST_CHANGES": "redraft"}[dec.decision]
            return {"route": route, "decision": dec.model_dump(mode="json"), "refusal": None}

    def _issue_ticket(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            pid = state["proposal_id"]
            row = self.d.stores.get_proposal_row(pid)
            assert row is not None
            try:
                ticket = self.d.ticket_port.create_ticket(row["payload"], state.get("decision"))
            except TicketRefusedError as exc:
                return self._refuse(state, exc.code, exc.detail)
            self.d.stores.set_status(pid, "TICKETED")
            record_step("gate", "ticket_issued", {"ticket_id": ticket["ticket_id"]})
            self.d.notify("proposal.updates", {"proposal_id": pid, "status": "TICKETED", "ticket_id": ticket["ticket_id"],
                                               "component_id": row["component_id"], "aircraft_id": row["aircraft_id"]})
            return {"route": "end", "status": "TICKETED", "ticket": ticket, "refusal": None}

    def _reject(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            pid = state["proposal_id"]
            n = self.d.release_holds(pid)
            self.d.stores.set_status(pid, "REJECTED")
            record_step("gate", "rejected", {"released_holds": n})
            row = self.d.stores.get_proposal_row(pid)
            self.d.notify("proposal.updates", {"proposal_id": pid, "status": "REJECTED",
                                               "component_id": row["component_id"] if row else "", "aircraft_id": row["aircraft_id"] if row else ""})
            return {"status": "REJECTED", "refusal": None}

    def _redraft(self, state: GraphState) -> dict[str, Any]:
        with self._ctx(state):
            pid = state["proposal_id"]
            rev = state.get("revision", 1) + 1
            dec = state.get("decision") or {}
            if rev > self.d.max_revisions:
                self.d.stores.set_status(pid, "ESCALATED")
                self.d.release_holds(pid)
                record_step("orchestrator", "escalated", {"reason": f"revision limit ({self.d.max_revisions}) reached"})
                return {"route": "end", "status": "ESCALATED", "refusal": None}
            notes = list(state.get("notes") or [])
            notes.append(f"Reviewer {dec.get('engineer_id', '?')} requested changes (revision {rev - 1}): {dec.get('notes', '').strip() or 'no note'}")
            record_step("orchestrator", "redraft", {"revision": rev})
            return {"route": "go", "revision": rev, "notes": notes, "refusal": None}

    # ----------------------------------------------------------------- public
    def _cfg(self, pid: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": pid}}

    def _lock(self, pid: str) -> threading.Lock:
        with self._guard:
            return self._locks[pid]

    def start(self, event: AnomalyEvent) -> dict[str, Any]:
        pid = f"WP-{event.window_key}"
        with self._lock(pid):
            if self.d.stores.window_seen(event.window_key) or not self.d.stores.start_run(pid, pid):
                with run_context(pid, self.d.audit):
                    record_step("orchestrator", "duplicate_event", {"event_id": event.event_id})
                return {"status": "DUPLICATE", "proposal_id": pid}
            try:
                out = self.graph.invoke({"event": event.model_dump(mode="json"), "proposal_id": pid, "run_id": pid}, self._cfg(pid))
            except BaseException:
                self.d.stores.finish_run(pid, "FAILED")
                self.d.release_holds(pid)
                raise
            status = out.get("status") or OPEN
            self.d.stores.finish_run(pid, status if status != OPEN else "WAITING_HUMAN")
            return {"status": status, "proposal_id": pid, "reason": out.get("refusal") if status == "ESCALATED" else None}

    def resume(self, proposal_id: str, payload: Any) -> dict[str, Any]:
        row = self.d.stores.get_proposal_row(proposal_id)
        if row is None:
            raise KeyError(proposal_id)
        with self._lock(proposal_id):
            out = self.graph.invoke(Command(resume={"decision": payload}), self._cfg(proposal_id))
            row = self.d.stores.get_proposal_row(proposal_id)
            refusal = out.get("refusal")
            code, _, msg = (refusal or "").partition(": ")
            return {"status": row["status"] if row else "UNKNOWN", "refusal": refusal,
                    "code": code if refusal else None, "message": msg or refusal, "ticket": out.get("ticket")}

    def close(self) -> None:
        self._conn.close()
