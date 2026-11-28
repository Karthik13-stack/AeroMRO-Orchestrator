import threading

import pytest
from sqlalchemy import text

from app.core.llm import MockLLM
from app.core.schemas import WorkPackageProposal
from app.graph.evidence import PANELS, evidence_digest
from app.twin.train import ensure_weights
from tests.erpkit import Clock
from tests.system import WEIGHTS, Harness

PID = "WP-AC-002-WING-SPAR-FIT-L:352"


@pytest.fixture(scope="session")
def twin():
    return ensure_weights(WEIGHTS)


@pytest.fixture
def h(tmp_path, twin):
    hh = Harness(tmp_path, twin)
    hh.enroll("ENG-001")
    return hh


def started(h, **kw):
    r = h.start(**kw)
    assert r["status"] == "PENDING_REVIEW", r
    return r["proposal_id"]


# ------------------------------------------------------------------ happy paths
def test_e2e_approve_creates_ticket_and_confirms_holds(h):
    pid = started(h)
    row = h.row(pid)
    assert row["status"] == "PENDING_REVIEW" and row["payload"]["status"] == "DRAFT"
    assert h.s.erp_backend.list_tickets() == []  # nothing in the ERP before a signature
    out = h.decide(pid, "ENG-001", "APPROVE")
    assert out["status"] == "TICKETED" and out["ticket"]["payload_hash"] == row["payload_hash"]
    assert len(h.s.erp_backend.list_tickets()) == 1
    assert h.all_hold_statuses(pid) == {"CONFIRMED"}
    assert h.s.audit.verify().ok


def test_e2e_reject_releases_all_holds_and_stock(h):
    pid = started(h)
    assert h.s.erp_backend.stock("SPAR-FIT-7001") == 0  # contingent spare held tentatively
    out = h.decide(pid, "ENG-001", "REJECT")
    assert out["status"] == "REJECTED"
    assert h.all_hold_statuses(pid) == {"RELEASED"}
    assert h.s.erp_backend.stock("SPAR-FIT-7001") == 1 and h.s.erp_backend.list_tickets() == []


# --------------------------------------------------------------- evidence gate
def test_evidence_gate_requires_all_five_panels(h):
    pid = started(h)
    h.view(pid, "ENG-001", PANELS[:4])
    out = h.decide(pid, "ENG-001", "APPROVE", view=False)
    assert out["code"] == "EVIDENCE_NOT_VIEWED" and PANELS[4] in out["message"] and out["status"] == "PENDING_REVIEW"
    assert h.s.erp_backend.list_tickets() == []


def test_other_engineers_or_other_hash_views_do_not_count(h):
    h.enroll("ENG-002")
    pid = started(h)
    h.view(pid, "ENG-002")  # a different engineer viewed everything
    assert h.decide(pid, "ENG-001", "APPROVE", view=False)["code"] == "EVIDENCE_NOT_VIEWED"
    h.view(pid, "ENG-001", hash_="f" * 64)  # views bound to a different payload hash
    assert h.decide(pid, "ENG-001", "APPROVE", view=False)["code"] == "EVIDENCE_NOT_VIEWED"
    assert h.decide(pid, "ENG-001", "APPROVE")["status"] == "TICKETED"


# ---------------------------------------------------------------- bad signers
@pytest.mark.parametrize("who,code", [("ENG-002", "LICENSE_EXPIRED"), ("REV-001", "ROLE_NOT_PERMITTED")])
def test_invalid_signers_refused_workflow_stays_open(h, who, code):
    h.enroll(who)
    pid = started(h)
    before = h.holds(pid)
    out = h.decide(pid, who, "APPROVE")
    assert out["code"] == code and out["status"] == "PENDING_REVIEW"
    assert h.s.erp_backend.list_tickets() == [] and h.holds(pid) == before
    assert h.decide(pid, "ENG-001", "APPROVE")["status"] == "TICKETED"  # still recoverable


def test_wrong_key_and_unknown_engineer(h):
    from app.core.signing import generate_keypair
    pid = started(h)
    other, _ = generate_keypair()
    h.view(pid, "ENG-001")
    out = h.s.orchestrator.resume(pid, h.payload(pid, "ENG-001", "APPROVE", priv=other))
    assert out["code"] == "BAD_SIGNATURE"
    h.keys["GHOST"] = other
    assert h.s.orchestrator.resume(pid, h.payload(pid, "GHOST", "APPROVE"))["code"] == "UNKNOWN_ENGINEER"


def test_unenrolled_key_is_key_invalid(h):
    from app.core.signing import generate_keypair
    pid = started(h)
    priv, _ = generate_keypair()
    h.keys["REV-001"] = priv
    out = h.s.orchestrator.resume(pid, h.payload(pid, "REV-001", "APPROVE"))
    assert out["code"] in ("ROLE_NOT_PERMITTED", "KEY_INVALID")


def test_wrong_hash_and_malformed_payload_do_not_poison_workflow(h):
    pid = started(h)
    h.view(pid, "ENG-001")
    out = h.s.orchestrator.resume(pid, h.payload(pid, "ENG-001", "APPROVE", hash_="a" * 64))
    assert out["code"] == "HASH_MISMATCH"
    for junk in ({"nonsense": True}, "string", None, 42):
        assert h.s.orchestrator.resume(pid, junk)["code"] == "MALFORMED_DECISION"
    assert h.row(pid)["status"] == "PENDING_REVIEW"
    assert h.decide(pid, "ENG-001", "APPROVE")["status"] == "TICKETED"


def test_reject_and_changes_by_invalid_signer_are_refused(h):
    h.enroll("ENG-002")
    pid = started(h)
    for d in ("REJECT", "REQUEST_CHANGES"):
        out = h.decide(pid, "ENG-002", d)
        assert out["code"] == "LICENSE_EXPIRED" and out["status"] == "PENDING_REVIEW"
    assert h.all_hold_statuses(pid) == {"HELD"}


def test_refusal_text_does_not_repeat_the_code(h):
    h.enroll("ENG-002")
    pid = started(h)
    out = h.decide(pid, "ENG-002", "APPROVE")
    assert out["refusal"].count("LICENSE_EXPIRED") == 1 and ": :" not in out["refusal"]


# ------------------------------------------------------------------ request changes
def test_request_changes_new_revision_hash_old_approval_fails(h):
    pid = started(h)
    old_hash = h.row(pid)["payload_hash"]
    old_approval = h.payload(pid, "ENG-001", "APPROVE")
    out = h.decide(pid, "ENG-001", "REQUEST_CHANGES", notes="Add a second technician")
    assert out["status"] == "PENDING_REVIEW"
    row = h.row(pid)
    assert row["revision"] == 2 and row["payload_hash"] != old_hash
    assert any("Add a second technician" in i for i in row["payload"]["open_issues"])
    h.view(pid, "ENG-001", hash_=old_hash)
    assert h.s.orchestrator.resume(pid, old_approval)["code"] == "HASH_MISMATCH"
    # views of the OLD hash do not carry over: evidence must be re-viewed
    assert h.decide(pid, "ENG-001", "APPROVE", view=False)["code"] == "EVIDENCE_NOT_VIEWED"
    assert h.decide(pid, "ENG-001", "APPROVE")["status"] == "TICKETED"


def test_revision_limit_escalates_and_releases(h):
    pid = started(h)
    for i in range(2):
        assert h.decide(pid, "ENG-001", "REQUEST_CHANGES", notes=f"n{i}")["status"] == "PENDING_REVIEW"
    assert h.row(pid)["revision"] == 3
    out = h.decide(pid, "ENG-001", "REQUEST_CHANGES", notes="again")
    assert out["status"] == "ESCALATED"
    assert h.all_hold_statuses(pid) <= {"RELEASED"}


# ---------------------------------------------------------- idempotency / dedupe
def test_same_event_twice_is_one_proposal(h):
    pid = started(h)
    assert h.start()["status"] == "DUPLICATE"
    assert len(h.s.stores.list_proposals()) == 1


def test_concurrent_duplicate_events_exactly_one_proposal(h):
    res = []
    ts = [threading.Thread(target=lambda: res.append(h.start()["status"])) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(res) == ["DUPLICATE", "DUPLICATE", "PENDING_REVIEW"]
    assert len(h.s.stores.list_proposals()) == 1


def test_lower_or_equal_severity_is_suppressed(h):
    started(h, severity="CAUTION", window=352)
    assert h.start(severity="CAUTION", window=357)["status"] == "SUPPRESSED"
    assert h.start(severity="ADVISORY", window=362)["status"] == "SUPPRESSED"
    assert len(h.s.stores.list_proposals()) == 1


def test_higher_severity_supersedes_and_stale_thread_cannot_ticket(h):
    pid1 = started(h, severity="CAUTION", window=352)
    stale = h.payload(pid1, "ENG-001", "APPROVE")
    pid2 = started(h, severity="WARNING", window=362)
    assert h.row(pid1)["status"] == "SUPERSEDED" and h.row(pid2)["status"] == "PENDING_REVIEW"
    assert h.all_hold_statuses(pid1) <= {"RELEASED"}
    h.view(pid1, "ENG-001")
    out = h.s.orchestrator.resume(pid1, stale)
    assert out["status"] == "SUPERSEDED" and h.s.erp_backend.list_tickets() == []


# ----------------------------------------------------------- policy / escalation
def test_unmodelled_component_gets_conservative_policy_rul(h):
    r = h.start(component="AC-002-HYD-PUMP-1", window=400, channel="hyd_press", observed_mean=2900.0, baseline_mean=3000.0)
    row = h.row(r["proposal_id"])
    rul = row["payload"]["rul"]
    assert rul["model_version"] == "none" and rul["p50_cycles"] == rul["p05_cycles"] == 500 and rul["ood_flag"]
    assert row["evidence"]["twin"]["curve"] is None


def test_no_applicable_task_escalates_without_proposal_or_holds(h):
    r = h.start(component="AC-200-WING-SPAR-FIT-L", window=10)
    assert r["status"] == "ESCALATED"
    assert h.s.stores.list_proposals() == [] and h.s.erp_backend.stock("SPAR-FIT-7001") == 1


def test_invalid_llm_output_escalates(tmp_path, twin):
    hh = Harness(tmp_path, twin, llm=MockLLM(flaky_failures=99))
    r = hh.start()
    assert r["status"] == "ESCALATED" and hh.s.stores.list_proposals() == []
    assert hh.all_hold_statuses(r["proposal_id"]) == set()


def test_logistics_failure_releases_holds(tmp_path, twin):
    llm = MockLLM({"logistics_narrative": lambda p: {"bad": 1}})
    hh = Harness(tmp_path, twin, llm=llm)
    r = hh.start()
    assert r["status"] == "ESCALATED" and hh.s.stores.list_proposals() == []
    assert hh.s.erp_backend.stock("SPAR-FIT-7001") == 1
    assert "HELD" not in hh.all_hold_statuses(r["proposal_id"])


# ------------------------------------------------- TTL expiry / lost holds recovery
def test_slow_signature_after_expiry_and_stock_loss_then_recover_via_changes(tmp_path, twin):
    clock = Clock()
    hh = Harness(tmp_path, twin, clock=clock)
    hh.enroll("ENG-001")
    pid = started(hh)
    clock.advance(5 * 3600)  # holds lapse (TTL 4 h)
    assert hh.s.erp.reserve_part("OTHER", "SPAR-FIT-7001", 1, 10 ** 6)  # someone takes the last spare
    out = hh.decide(pid, "ENG-001", "APPROVE")
    assert out["code"] == "HOLDS_LOST" and out["status"] == "PENDING_REVIEW" and hh.s.erp_backend.list_tickets() == []
    assert hh.decide(pid, "ENG-001", "REQUEST_CHANGES", notes="re-plan after hold loss")["status"] == "PENDING_REVIEW"
    row = hh.row(pid)
    assert any("SPAR-FIT-7001" in i for i in row["payload"]["open_issues"])
    assert hh.decide(pid, "ENG-001", "APPROVE")["status"] == "TICKETED"


def test_pending_proposal_survives_process_restart(h):
    pid = started(h)
    h.reopen()
    assert h.decide(pid, "ENG-001", "APPROVE")["status"] == "TICKETED"


# --------------------------------------------------------------- audit / evidence
def test_reasoning_trace_covers_all_agents(h):
    pid = started(h)
    agents = {s["agent"] for s in h.s.audit.steps(run_id=pid)}
    assert {"ingest", "twin", "compliance", "logistics", "compiler"} <= agents
    panel_steps = h.row(pid)["evidence"]["reasoning"]["steps"]
    assert any(s["kind"] == "rag_retrieve" for s in panel_steps) and any(s["kind"] == "tool_call" for s in panel_steps)


def test_evidence_digest_binds_evidence_and_detects_edits(h):
    pid = started(h)
    row = h.row(pid)
    ev = row["evidence"]
    prop = WorkPackageProposal.model_validate(row["payload"])
    assert prop.evidence_digest == evidence_digest(ev, ev["reasoning"]["head_hash"])
    ev["logistics"]["rationale"] = "edited after the fact"
    assert evidence_digest(ev, ev["reasoning"]["head_hash"]) != prop.evidence_digest


def test_stored_payload_tampering_is_caught(h):
    pid = started(h)
    good = h.payload(pid, "ENG-001", "APPROVE")  # signed over the original hash
    row = h.row(pid)
    tampered = dict(row["payload"], rationale="swapped after review")
    import json
    with h.s.engine.begin() as c:
        c.execute(text("UPDATE work_proposals SET payload=:p WHERE proposal_id=:i"), {"p": json.dumps(tampered), "i": pid})
    h.view(pid, "ENG-001")
    assert h.s.orchestrator.resume(pid, good)["code"] == "HASH_MISMATCH"
    assert h.s.erp_backend.list_tickets() == []
