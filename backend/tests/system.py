"""Full-system test harness (real twin, real RAG, real ERP, real LangGraph, real signatures)."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from app.config import Settings
from app.core.llm import MockLLM
from app.core.schemas import AnomalyEvent
from app.core.signing import generate_keypair, sign_decision
from app.graph.evidence import PANELS
from app.services.system import System, build_system
from app.twin.ensemble import TwinModel
from tests.erpkit import Clock
from tests.factories import make_event

WEIGHTS = Path(__file__).resolve().parents[2] / "data" / "weights"


class Harness:
    def __init__(self, tmp_path: Path, twin: TwinModel, llm=None, clock: Optional[Clock] = None, **settings_kw: Any):
        self.tmp = tmp_path
        self.twin = twin
        self.clock = clock or Clock(time.time())
        self.llm = llm or MockLLM()
        self.settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path / 'app.db'}",
                                 erp_database_url=f"sqlite:///{tmp_path / 'erp.db'}",
                                 checkpoint_path=str(tmp_path / "ckpt.sqlite"), weights_dir=str(WEIGHTS),
                                 erp_write_token="harness-token", sim_aircraft=4, refine_steps=40, **settings_kw)
        self.s: System = build_system(self.settings, clock=self.clock, llm=self.llm, twin=twin)
        self.keys: dict[str, Any] = {}

    # ---- plumbing
    def reopen(self) -> "Harness":
        """Simulate a process restart: new System on the same files."""
        self.s.orchestrator.close()
        self.s = build_system(self.settings, clock=self.clock, llm=self.llm, twin=self.twin)
        return self

    def enroll(self, eid: str):
        priv, pub = generate_keypair()
        self.s.stores.set_engineer_key(eid, pub)
        self.keys[eid] = priv
        return priv

    @staticmethod
    def event(severity: str = "CAUTION", component: str = "AC-002-WING-SPAR-FIT-L", window: int = 352, **kw) -> AnomalyEvent:
        ac = component.split("-WING")[0].split("-HYD")[0].split("-ENG")[0]
        return make_event(event_id=f"EV-{component}-{window}-{severity}", aircraft_id=ac, component_id=component,
                          window_index=window, severity=severity, **kw)

    def start(self, **kw) -> dict:
        return self.s.orchestrator.start(self.event(**kw))

    def row(self, pid: str) -> dict:
        return self.s.stores.get_proposal_row(pid)

    def view(self, pid: str, eid: str, panels=PANELS, hash_: Optional[str] = None) -> None:
        h = hash_ or self.row(pid)["payload_hash"]
        for p in panels:
            self.s.stores.record_view(pid, eid, p, h)

    def payload(self, pid: str, eid: str, decision: str, *, priv=None, hash_: Optional[str] = None, notes: str = "") -> dict:
        h = hash_ or self.row(pid)["payload_hash"]
        priv = priv or self.keys[eid]
        return {"proposal_id": pid, "engineer_id": eid, "decision": decision, "payload_hash": h,
                "signature": sign_decision(priv, decision, h), "notes": notes}

    def decide(self, pid: str, eid: str, decision: str, *, view: bool = True, notes: str = "", **kw) -> dict:
        if view:
            self.view(pid, eid)
        return self.s.orchestrator.resume(pid, self.payload(pid, eid, decision, notes=notes, **kw))

    def holds(self, pid: str, kind: str = "parts") -> list[str]:
        return sorted(r["status"] for r in self.s.erp_backend.holds_for(pid)[kind])

    def all_hold_statuses(self, pid: str) -> set[str]:
        return {r["status"] for rows in self.s.erp_backend.holds_for(pid).values() for r in rows}
