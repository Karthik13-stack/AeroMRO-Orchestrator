"""Test object factories."""
from __future__ import annotations

from app.core.schemas import (AnomalyEvent, ApplicabilityCheck, Citation, MandatoryTask, RULEstimate,
                              WorkPackageProposal)


def make_event(**kw) -> AnomalyEvent:
    base = dict(event_id="EV-1", aircraft_id="AC-002", component_id="AC-002-WING-SPAR-FIT-L", channel="strain_amp",
                phase="CRUISE", flight_index=70, window_index=352, severity="CAUTION", score=30.0, z=6.0, ewma=5.5,
                observed_mean=270.0, baseline_mean=250.0, detected_at="2026-01-01T00:00:00Z")
    base.update(kw)
    return AnomalyEvent(**base)


def make_proposal(**kw) -> WorkPackageProposal:
    ev = make_event()
    task = MandatoryTask(
        task_id="T1", doc_id="AMM-57-10-01", kind="AMM", title="Eddy current inspection", description="d",
        interval_cycles=None,
        citations=[Citation(doc_id="AMM-57-10-01", revision="C", chunk_id="AMM-57-10-01@C#1", text="SYNTHETIC text")],
        applicability=ApplicabilityCheck(msn_ok=True, part_number_ok=True, mod_status_ok=True, passed=True))
    rul = RULEstimate(component_id=ev.component_id, p50_cycles=9000, p05_cycles=6000, damage_index=0.4,
                      model_version="test", ood_flag=False)
    base = dict(proposal_id=f"WP-{ev.window_key}", window_key=ev.window_key, component_id=ev.component_id,
                aircraft_id="AC-002", severity="CAUTION", created_at="2026-01-01T00:00:00Z", anomaly=ev, rul=rul,
                tasks=[task], rationale="r")
    base.update(kw)
    return WorkPackageProposal(**base)
