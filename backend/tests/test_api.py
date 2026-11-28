import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.core.signing import generate_keypair, sign_decision
from app.db import gen_ddl
from app.db.models import Base, ErpBase
from app.main import create_app
from tests.system import WEIGHTS

PANELS = ["anomaly", "twin", "citations", "logistics", "reasoning"]


def mk_settings(tmp_path, **kw) -> Settings:
    base = dict(database_url=f"sqlite:///{tmp_path / 'app.db'}", erp_database_url=f"sqlite:///{tmp_path / 'erp.db'}",
                checkpoint_path=str(tmp_path / "ck.sqlite"), weights_dir=str(WEIGHTS), frontend_dist=str(tmp_path / "dist"),
                sim_autostart=False, sim_warmup_flights=60, refine_steps=40, erp_write_token="api-test-token")
    base.update(kw)
    return Settings(_env_file=None, **base)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        c.tmp = tmp_path
        yield c


def enroll(c, eid="ENG-001"):
    priv, pub = generate_keypair()
    assert c.put(f"/api/engineers/{eid}/key", json={"public_key": pub}).status_code == 200
    return priv


def open_proposal(c, aircraft="AC-002", n=25):
    assert c.post("/api/faults", json={"aircraft_id": aircraft, "kind": "strain_amplitude"}).status_code == 200
    assert c.post(f"/api/sim/step?n={n}&wait=true").status_code == 200
    rows = c.get("/api/proposals", params={"status": "PENDING_REVIEW"}).json()
    assert rows, "fault did not produce a proposal"
    return rows[0]["proposal_id"]


def view_all(c, pid, eid="ENG-001"):
    for p in PANELS:
        assert c.post(f"/api/proposals/{pid}/evidence-views", json={"engineer_id": eid, "panel": p}).status_code == 200


def sign(c, pid, priv, eid="ENG-001", decision="APPROVE", h=None, notes=""):
    h = h or c.get(f"/api/proposals/{pid}").json()["payload_hash"]
    return c.post(f"/api/proposals/{pid}/review", json={"proposal_id": pid, "engineer_id": eid, "decision": decision,
                                                        "payload_hash": h, "signature": sign_decision(priv, decision, h), "notes": notes})


# --------------------------------------------------------------------- flows
def test_health_and_static_hint(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["llm"] == "mock" and "Not flight-certified" in h["disclaimer"]
    assert "not built" in client.get("/").json()["detail"].lower()
    assert client.get("/api/nope").status_code == 404


def test_full_demo_flow_fault_to_ticket_and_kpis(client):
    priv = enroll(client)
    pid = open_proposal(client)
    d = client.get(f"/api/proposals/{pid}", params={"engineer_id": "ENG-001"}).json()
    assert d["proposal"]["status"] == "DRAFT" and d["status"] == "PENDING_REVIEW" and not d["evidence_ok"]
    sim = client.get("/api/sim").json()
    assert sim["paused"] and "awaiting review" in sim["paused_reason"]  # simulator paused itself while a human reviews
    early = sign(client, pid, priv)
    assert early.status_code == 422 and early.json()["code"] == "EVIDENCE_NOT_VIEWED"
    view_all(client, pid)
    ok = sign(client, pid, priv)
    assert ok.status_code == 200 and ok.json()["status"] == "TICKETED"
    assert len(client.get("/api/tickets").json()) == 1
    assert client.get("/api/audit/verify").json()["ok"]
    k = client.get("/api/kpis").json()
    assert k["tickets"] == 1 and k["cost_saved"] > 0
    before = k["cost_saved"]
    assert client.put("/api/cost-params", json={"aog_cost_per_hour": 30000}).status_code == 200
    assert client.get("/api/kpis").json()["cost_saved"] > before


@pytest.mark.parametrize("who,code", [("ENG-002", "LICENSE_EXPIRED"), ("REV-001", "ROLE_NOT_PERMITTED")])
def test_gate_refusals_over_http(client, who, code):
    priv = enroll(client, who)
    pid = open_proposal(client)
    view_all(client, pid, who)
    r = sign(client, pid, priv, eid=who)
    assert r.status_code == 422 and r.json()["code"] == code
    assert client.get("/api/tickets").json() == []


def test_hash_mismatch_bad_signature_and_unenrolled_key(client):
    priv = enroll(client)
    pid = open_proposal(client)
    view_all(client, pid)
    assert sign(client, pid, priv, h="a" * 64).json()["code"] == "HASH_MISMATCH"
    other, _ = generate_keypair()
    assert sign(client, pid, other).json()["code"] == "BAD_SIGNATURE"
    view_all(client, pid, "ENG-002")
    assert sign(client, pid, other, eid="ENG-002").json()["code"] == "LICENSE_EXPIRED"  # licence is checked before key validity
    # REV-001 has no enrolled key but is also not a certifying engineer -> role refused first
    assert sign(client, pid, other, eid="REV-001").json()["code"] == "ROLE_NOT_PERMITTED"
    assert client.get("/api/tickets").json() == []


def test_unenrolled_certifying_engineer_gets_key_invalid(client):
    pid = open_proposal(client)
    # make ENG-002 licensed but without a key
    with client.app.state.rt.system.engine.begin() as c:
        c.execute(text("UPDATE engineers SET license_expires='2099-01-01' WHERE engineer_id='ENG-002'"))
    other, _ = generate_keypair()
    view_all(client, pid, "ENG-002")
    assert sign(client, pid, other, eid="ENG-002").json()["code"] == "KEY_INVALID"


def test_persistent_fault_leaves_one_open_proposal_per_component(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path, sim_pause_on_proposal=False))) as c:
        c.post("/api/faults", json={"aircraft_id": "AC-002", "kind": "strain_amplitude"})
        c.post("/api/sim/step?n=45&wait=true")
        rows = c.get("/api/proposals").json()
        open_ = [r for r in rows if r["status"] == "PENDING_REVIEW"]
        assert len(open_) == 1 and open_[0]["component_id"] == "AC-002-WING-SPAR-FIT-L"
        assert any(r["status"] == "SUPERSEDED" for r in rows)  # CAUTION proposal superseded by WARNING
        assert not c.get("/api/sim").json()["paused"]


def test_hot_path_keeps_processing_while_warm_path_is_stuck(client):
    rt = client.app.state.rt
    gate = threading.Event()
    rt.system.orchestrator.start = lambda ev: (gate.wait(30), {"status": "DUPLICATE", "proposal_id": "x"})[1]
    client.post("/api/faults", json={"aircraft_id": "AC-002", "kind": "strain_amplitude"})
    n0 = rt.detector.processed_windows
    t0 = time.perf_counter()
    r = client.post("/api/sim/step?n=30")  # wait=false: must not wait for the stuck warm path
    assert r.status_code == 200 and rt.detector.processed_windows - n0 == 30 * 60
    assert time.perf_counter() - t0 < 15
    gate.set()


def test_sim_pause_resume_and_step_validation(client):
    assert client.post("/api/sim/resume").json()["paused"] is False
    assert client.post("/api/sim/pause").json()["paused"] is True
    assert client.post("/api/sim/step?n=0").status_code == 422
    assert client.post("/api/faults", json={"aircraft_id": "AC-099", "kind": "strain_amplitude"}).status_code == 422
    assert client.post("/api/faults", json={"aircraft_id": "AC-001", "kind": "strain_amplitude", "rate": -1}).status_code == 422


def test_pause_on_proposal_can_be_disabled(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path, sim_pause_on_proposal=False))) as c:
        c.post("/api/faults", json={"aircraft_id": "AC-002", "kind": "strain_amplitude"})
        c.post("/api/sim/step?n=15&wait=true")
        assert c.get("/api/proposals").json()
        assert c.get("/api/sim").json()["paused"] is False


# ----------------------------------------------------------------- websocket
def test_websocket_streams_downsampled_telemetry_and_events(client):
    with client.websocket_connect("/ws?topics=telemetry.windowed,anomaly.events,proposal.updates") as ws:
        assert ws.receive_json()["topic"] == "hello"
        client.post("/api/sim/step?n=1")
        msg = ws.receive_json()
        assert msg["topic"] == "telemetry.windowed" and len(msg["data"]["points"]) == 12  # not 60 windows
        client.post("/api/faults", json={"aircraft_id": "AC-002", "kind": "strain_amplitude"})
        client.post("/api/sim/step?n=20&wait=true")
        topics = set()
        deadline = time.time() + 20
        while time.time() < deadline and not {"anomaly.events", "proposal.updates"} <= topics:
            topics.add(ws.receive_json()["topic"])
        assert {"anomaly.events", "proposal.updates"} <= topics


def test_websocket_unknown_topic_closes_with_1008(client):
    with pytest.raises(Exception) as ei:
        with client.websocket_connect("/ws?topics=bogus") as ws:
            ws.receive_json()
    assert "1008" in repr(ei.value) or getattr(ei.value, "code", None) == 1008


# --------------------------------------------------------- endpoint validation
def test_evidence_view_and_review_error_codes(client):
    priv = enroll(client)
    assert client.post("/api/proposals/WP-NOPE/evidence-views", json={"engineer_id": "ENG-001", "panel": "anomaly"}).status_code == 404
    assert client.post("/api/proposals/WP-NOPE/review", json={}).status_code == 404
    pid = open_proposal(client)
    assert client.post(f"/api/proposals/{pid}/evidence-views", json={"engineer_id": "GHOST", "panel": "anomaly"}).status_code == 404
    assert client.post(f"/api/proposals/{pid}/evidence-views", json={"engineer_id": "ENG-001", "panel": "bogus"}).status_code == 422
    view_all(client, pid)
    assert sign(client, pid, priv).status_code == 200
    assert client.post(f"/api/proposals/{pid}/evidence-views", json={"engineer_id": "ENG-001", "panel": "anomaly"}).status_code == 409
    assert sign(client, pid, priv).status_code == 409


def test_cost_params_validation(client):
    for bad in ({"aog_cost_per_hour": -5}, {"p_aog_warning": 1.5}, {"nope": 1}, {"labour_rate": "x"}):
        assert client.put("/api/cost-params", json=bad).status_code == 422
    assert client.put("/api/cost-params", json={"labour_rate": 100}).status_code == 200


def test_key_enrollment_validation_and_disabled_mode(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        assert c.put("/api/engineers/ENG-001/key", json={"public_key": "bm90LWEta2V5"}).status_code == 422
        assert c.put("/api/engineers/GHOST/key", json={"public_key": generate_keypair()[1]}).status_code == 404
        engs = {e["engineer_id"]: e for e in c.get("/api/engineers").json()}
        assert not engs["ENG-001"]["has_key"] and engs["ENG-001"]["key_fingerprint"] == ""
        _, pub = generate_keypair()
        c.put("/api/engineers/ENG-001/key", json={"public_key": pub})
        assert len(c.get("/api/engineers").json()[0]["key_fingerprint"]) == 16
    sub = tmp_path / "disabled"
    sub.mkdir()
    with TestClient(create_app(mk_settings(sub, demo_key_enrollment=False))) as c:
        assert c.put("/api/engineers/ENG-001/key", json={"public_key": generate_keypair()[1]}).status_code == 403


# ------------------------------------------------------------ audit / tamper
def test_audit_tamper_flips_health_to_degraded(client):
    open_proposal(client)
    assert client.get("/api/health").json()["status"] == "ok"
    with client.app.state.rt.system.engine.begin() as c:
        c.execute(text("UPDATE agent_steps SET data='{\"x\": 1}' WHERE seq=2"))
    assert client.get("/api/health").json()["status"] == "degraded"
    v = client.get("/api/audit/verify").json()
    assert not v["ok"] and v["broken_at"] == 2


def test_audit_listing_paginates(client):
    open_proposal(client)
    a = client.get("/api/audit?limit=5").json()
    assert len(a["steps"]) == 5 and a["total"] > 5 and a["steps"][0]["seq"] > a["steps"][-1]["seq"]


# ---------------------------------------------------------------- static/SPA
def test_static_serving_and_path_traversal_guard(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>APP</html>", encoding="utf-8")
    (dist / "a.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        assert "APP" in c.get("/").text and "console.log" in c.get("/a.js").text
        assert "APP" in c.get("/console").text  # SPA fallback
        for evil in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt", "/../secret.txt"):
            assert "TOP-SECRET" not in c.get(evil).text
        assert c.get("/api/missing").status_code == 404


# ---------------------------------------------------------------- seed / ddl
def test_seeding_is_idempotent_and_keeps_enrolled_keys(tmp_path):
    from app.db.seed import seed_app
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        enroll(c)
        eng = c.app.state.rt.system.engine
        again = seed_app(eng, 4)
        assert again == {"aircraft": 0, "components": 0, "engineers": 0, "params": 0, "documents": 0, "chunks": 0}
        assert next(e for e in c.get("/api/engineers").json() if e["engineer_id"] == "ENG-001")["has_key"]
        assert len(c.get("/api/aircraft").json()) == 4


def test_table_count_and_checked_in_ddl_in_sync():
    names = set(Base.metadata.tables) | set(ErpBase.metadata.tables)
    assert len(names) == 27
    required = {"telemetry", "anomaly_events", "aircraft", "components", "twin_runs", "reg_documents", "doc_chunks",
                "mandatory_tasks", "task_citations", "work_proposals", "part_reservations", "tooling_reservations",
                "tech_assignments", "hitl_reviews", "signatures", "work_tickets", "agent_runs", "agent_steps",
                "kpi_snapshots", "fleet_cost_params", "engineers", "evidence_views"}
    assert required <= names
    assert gen_ddl.OUT.read_text(encoding="utf-8") == gen_ddl.generate()


def test_cli_init_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'a.db'}")
    monkeypatch.setenv("ERP_DATABASE_URL", f"sqlite:///{tmp_path / 'e.db'}")
    monkeypatch.setenv("WEIGHTS_DIR", str(WEIGHTS))
    from app import cli
    assert cli.init() == 0
    t = time.time()
    assert cli.init() == 0
    assert time.time() - t < 20  # no retraining
