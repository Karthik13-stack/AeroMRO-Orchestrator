import time

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.services.story import STAGES
from tests.test_api import enroll, mk_settings, open_proposal, sign, view_all


def run_simulation(c) -> dict:
    started = c.post("/api/sim/inject-fault")
    assert started.status_code == 200 and started.json()["simulation"] is True
    run_id = started.json()["run_id"]
    seen: list[str] = []
    for _ in range(600):
        run = c.get(f"/api/sim/{run_id}").json()
        assert run["simulation"] is True
        stages = [s["stage"] for s in run["stages"]]
        assert stages[: len(seen)] == seen  # stages are only ever appended
        seen = stages
        if run["status"] != "RUNNING":
            return run
        time.sleep(0.05)
    raise AssertionError("simulation did not finish")


def counts(c) -> dict[str, int]:
    rt = c.app.state.rt
    with rt.system.engine.connect() as db:
        rows = {t: db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
                for t in ("work_proposals", "agent_steps", "hitl_reviews", "signatures", "anomaly_events")}
        rows["ticket_audit"] = db.execute(text("SELECT COUNT(*) FROM agent_steps WHERE kind LIKE '%ticket%'")).scalar_one()
    rows["tickets"] = len(c.get("/api/tickets").json())
    return rows


def test_simulation_runs_all_stages_and_changes_no_operational_data(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        before = counts(c)
        run = run_simulation(c)
        assert run["status"] == "DRAFT", run
        assert [s["stage"] for s in run["stages"]] == list(STAGES)
        by = {s["stage"]: s["data"] for s in run["stages"]}
        trace = by["anomaly"]["trace"]
        assert len(trace) > 15 and trace[0]["flagged"] is False and trace[-1]["flagged"] is True
        assert trace[-1]["strain"] > trace[0]["strain"] * 1.02 and trace[-1]["score"] > trace[0]["score"]
        assert by["twin"]["rul_p05"] <= by["twin"]["rul_p50"] and by["twin"]["threshold"] == 1.0
        assert by["tasks"]["tasks"] and all(t["citations"] for t in by["tasks"]["tasks"])
        assert by["draft"]["status"] == "DRAFT"
        assert by["verifier"]["checked"] > 0 and by["verifier"]["score"] == 1.0
        assert counts(c) == before
        assert c.get("/api/faults").json() == [] and not c.get("/api/sim").json()["paused"]


def test_simulation_leaves_an_existing_ticket_count_unchanged(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        priv = enroll(c)
        pid = open_proposal(c)
        view_all(c, pid)
        assert sign(c, pid, priv).status_code == 200  # the console path creates exactly one ticket
        before = counts(c)
        assert before["tickets"] == 1
        assert run_simulation(c)["status"] == "DRAFT"
        assert counts(c) == before


def test_unknown_run_is_404_and_labelled(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        r = c.get("/api/sim/SIM-nope")
        assert r.status_code == 404 and r.json()["simulation"] is True
        assert c.get("/api/sim").json()["flight"] >= 0  # the status route is unaffected


def test_story_telemetry_stream_reports_real_readings_and_flags_a_fault(tmp_path):
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        with c.websocket_connect("/ws/telemetry") as ws:
            m = ws.receive_json()
            assert set(m["sensors"]) >= {"pitot", "eng1_vib", "spar_strain", "tail_acc"}
            assert m["sensors"]["pitot"] is None and 200 < m["sensors"]["spar_strain"] < 320
            assert m["flagged"] is False and 0 <= m["anomaly_score"] <= 1
        c.post("/api/faults", json={"aircraft_id": "AC-003", "kind": "strain_amplitude"})
        c.post("/api/sim/step?n=25&wait=true")
        with c.websocket_connect("/ws/telemetry") as ws:
            m = ws.receive_json()
            assert m["flagged"] is True and m["aircraft_id"] == "AC-003" and m["anomaly_score"] > 0.4


def test_static_bundle_console_deep_links_range_and_traversal(tmp_path):
    dist = tmp_path / "dist"
    (dist / "console").mkdir(parents=True)
    (dist / "media").mkdir()
    (dist / "index.html").write_text("<p>story</p>", encoding="utf-8")
    (dist / "console" / "index.html").write_text("<p>console</p>", encoding="utf-8")
    (dist / "media" / "clip.mp4").write_bytes(bytes(range(256)) * 4)
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    with TestClient(create_app(mk_settings(tmp_path))) as c:
        assert "story" in c.get("/").text
        for path in ("/console", "/console/", "/console/proposals", "/console/proposals/WP-x:1", "/console/audit"):
            r = c.get(path)
            assert r.status_code == 200 and "console" in r.text, path
        r = c.get("/media/clip.mp4", headers={"Range": "bytes=100-199"})
        assert r.status_code == 206 and r.headers["content-range"] == "bytes 100-199/1024" and len(r.content) == 100
        assert r.headers["content-type"] == "video/mp4"
        assert c.head("/").status_code == 200
        assert c.get("/assets/missing.js").status_code == 404
        assert "no" != c.get("/%2e%2e/secret.txt").text
